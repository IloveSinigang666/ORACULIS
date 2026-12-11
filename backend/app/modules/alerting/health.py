"""System-health alerts (#106).

Periodically samples CPU/RAM/disk and, when a threshold is exceeded, emits a
`system_health` event through the normal pipeline (rules -> alerts -> SSE ->
notification channels). A time-bucketed dedup key keeps the cooldown simple and
race-free.
"""

from __future__ import annotations

import asyncio
import logging
import math

import psutil
from sqlalchemy import select

from app.core.config import settings
from app.core.event_bus import bus
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import Event, Source
from app.modules.alerting.rules import evaluate_event
from app.modules.notify.dispatch import schedule_alert_dispatch
from app.schemas.alert import AlertOut
from app.schemas.event import EventOut

logger = logging.getLogger(__name__)

SOURCE_KEY = "system-health"


async def _ensure_source(session) -> Source:
    source = (
        await session.execute(select(Source).where(Source.key == SOURCE_KEY))
    ).scalar_one_or_none()
    if source is None:
        source = Source(key=SOURCE_KEY, name="System Health Monitor", source_type="system")
        session.add(source)
        await session.flush()
    return source


def _severity_for(value: float, threshold: int) -> str:
    if value >= min(99, threshold + 5):
        return "critical"
    if value >= threshold + 2:
        return "severe"
    return "moderate"


async def run_health_check(force: bool = False) -> dict:
    """Sample system resources and raise an event on threshold breach."""
    def sample() -> tuple[float, float, float]:
        return (
            psutil.cpu_percent(interval=0.4),
            psutil.virtual_memory().percent,
            psutil.disk_usage(".").percent,
        )

    cpu, memory, disk = await asyncio.to_thread(sample)
    checks = [
        ("CPU", cpu, settings.health_cpu_percent),
        ("Memory", memory, settings.health_memory_percent),
        ("Disk", disk, settings.health_disk_percent),
    ]
    breaches = [
        (label, value, threshold, _severity_for(value, threshold))
        for label, value, threshold in checks
        if threshold > 0 and value >= threshold
    ]
    if not breaches:
        return {"status": "ok", "cpu": cpu, "memory": memory, "disk": disk, "alerts": 0}

    worst = max(breaches, key=lambda item: item[1] - item[2])
    now = utcnow()
    cooldown = max(1, settings.health_cooldown_minutes)
    bucket = int(math.floor(now.timestamp() / (cooldown * 60)))
    dedup_key = f"system-health:{bucket}"
    description = "; ".join(
        f"{label} {value:.0f}% (threshold {threshold}%)" for label, value, threshold, _ in breaches
    )
    title = f"System health: {breaches[0][0]} {breaches[0][1]:.0f}%"

    event_payloads: list[dict] = []
    alert_payloads: list[dict] = []
    async with SessionLocal() as session:
        if not force:
            existing = (
                await session.execute(select(Event).where(Event.dedup_key == dedup_key))
            ).scalar_one_or_none()
            if existing is not None:
                return {
                    "status": "suppressed",
                    "cpu": cpu,
                    "memory": memory,
                    "disk": disk,
                    "alerts": 0,
                }

        source = await _ensure_source(session)
        event = Event(
            source_key=SOURCE_KEY,
            source_id=source.id,
            type="system_health",
            severity=worst[3],
            title=title,
            description=description,
            occurred_at=now,
            dedup_key=dedup_key if not force else f"{dedup_key}:forced:{now.timestamp():.0f}",
        )
        session.add(event)
        await session.flush()
        alerts = await evaluate_event(session, event)
        event_payloads.append(EventOut.model_validate(event).model_dump(mode="json"))
        alert_payloads.extend(
            AlertOut.model_validate(alert).model_dump(mode="json") for alert in alerts
        )
        await session.commit()

    for payload in event_payloads:
        await bus.publish({"kind": "event", "data": payload})
    for payload in alert_payloads:
        await bus.publish({"kind": "alert", "data": payload})
    schedule_alert_dispatch(alert_payloads)
    logger.warning("system health alert: %s", description)
    return {
        "status": "alerted",
        "severity": worst[3],
        "cpu": cpu,
        "memory": memory,
        "disk": disk,
        "alerts": len(alert_payloads),
    }
