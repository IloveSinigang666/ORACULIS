"""Anomaly detection (feature #76): statistical baselines over event history.

Compares event counts per type in the recent hour against per-hour counts over
the past 7 days. Emits `anomaly` events when a type's count deviates strongly
(z-score). Pure SQL + math — works without Ollama.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import timedelta
from statistics import mean, pstdev

from sqlalchemy import func, select

from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models.event import Event

logger = logging.getLogger(__name__)

BASELINE_DAYS = 7
Z_THRESHOLD = 2.5
MIN_BASELINE_SAMPLES = 3


async def detect_anomalies() -> list[dict]:
    """Returns anomaly dicts [{type, observed, expected, z}] for the last hour."""
    now = utcnow()
    window_start = now - timedelta(hours=1)
    baseline_start = now - timedelta(days=BASELINE_DAYS)

    async with SessionLocal() as session:
        current_rows = await session.execute(
            select(Event.type, func.count())
            .where(Event.occurred_at >= window_start)
            .group_by(Event.type)
        )
        current = {t: c for t, c in current_rows.all()}

        history_rows = await session.execute(
            select(Event.type, Event.occurred_at).where(
                Event.occurred_at >= baseline_start, Event.occurred_at < window_start
            )
        )
        # Per (type, hour-of-day) counts -> distribution of hourly volumes.
        per_hour: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        for event_type, occurred_at in history_rows.all():
            per_hour[event_type][occurred_at.hour] += 1

        anomalies: list[dict] = []
        for event_type, observed in current.items():
            samples = list(per_hour.get(event_type, {}).values())
            if len(samples) < MIN_BASELINE_SAMPLES:
                continue
            mu = mean(samples)
            sigma = pstdev(samples)
            if sigma == 0:
                if observed > mu + 2:
                    z = 99.0
                else:
                    continue
            else:
                z = (observed - mu) / sigma
            if observed > mu and z >= Z_THRESHOLD:
                anomalies.append(
                    {
                        "type": event_type,
                        "observed": observed,
                        "expected": round(mu, 2),
                        "z": round(min(z, 99.0), 2),
                    }
                )
        return anomalies


async def run_anomaly_scan() -> int:
    """Scan and persist anomaly events. Returns count persisted."""
    anomalies = await detect_anomalies()
    if not anomalies:
        return 0

    now = utcnow()
    hour_bucket = int(now.timestamp() // 3600)
    emitted = 0

    async with SessionLocal() as session:
        for anomaly in anomalies:
            dedup_key = f"anomaly:{anomaly['type']}:{hour_bucket}"
            existing = await session.execute(
                select(Event).where(Event.dedup_key == dedup_key)
            )
            if existing.scalar_one_or_none() is not None:
                continue
            session.add(
                Event(
                    source_key="anomaly-detector",
                    type="anomaly",
                    severity="info" if anomaly["z"] < 4 else "minor",
                    title=f"Anomaly: {anomaly['type']} activity elevated",
                    description=(
                        f"{anomaly['observed']} events in the last hour "
                        f"(expected ~{anomaly['expected']}, z={anomaly['z']})."
                    ),
                    occurred_at=now,
                    confidence=0.75,
                    dedup_key=dedup_key,
                    raw=anomaly,
                )
            )
            emitted += 1
        await session.commit()

    if emitted:
        logger.info("anomaly scan: %d anomaly event(s) persisted", emitted)
    return emitted
