"""Persistence + publication for camera pipeline events.

Runs on the asyncio loop (submitted from capture threads via
run_coroutine_threadsafe). Mirrors the feed path: dedupe -> store -> rules
-> bus publish, plus camera/source health updates.
"""

import logging

from sqlalchemy import select

from app.core.event_bus import bus
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import Alert, Camera, Event, Source
from app.modules.alerting.rules import evaluate_event
from app.modules.notify.dispatch import schedule_alert_dispatch
from app.schemas.alert import AlertOut
from app.schemas.event import EventOut

logger = logging.getLogger(__name__)


def camera_source_key(camera_key: str) -> str:
    return f"cam:{camera_key}"


async def ensure_camera_source(session, camera: Camera) -> Source:
    """Idempotently ensure the sources row backing a camera."""
    key = camera_source_key(camera.key)
    source = (
        await session.execute(select(Source).where(Source.key == key))
    ).scalar_one_or_none()
    if source is None:
        source = Source(key=key, name=f"Camera: {camera.name}", source_type="camera")
        session.add(source)
        await session.flush()
    return source


async def persist_camera_events(
    camera_id,
    event_specs: list[dict],
    *,
    status: str | None = None,
    last_error: str | None = None,
) -> None:
    """Store event specs for a camera, run rules, publish, and update health."""
    if not event_specs and status is None and last_error is None:
        return

    try:
        event_payloads: list[dict] = []
        alert_payloads: list[dict] = []

        async with SessionLocal() as session:
            camera = await session.get(Camera, camera_id)
            if camera is None:
                return
            source = await ensure_camera_source(session, camera)

            now = utcnow()
            if status is not None:
                camera.status = status
            if last_error is not None:
                camera.last_error = last_error[:500]
            else:
                camera.last_error = None
            if status == "online":
                camera.last_frame_at = now
                source.last_success_at = now
                source.consecutive_failures = 0
            if status == "offline":
                source.consecutive_failures = (source.consecutive_failures or 0) + 1
                source.last_error = last_error or "camera offline"
                source.last_error_at = now

            if event_specs:
                # Dedupe against stored dedup_keys
                keys = [e["dedup_key"] for e in event_specs if e.get("dedup_key")]
                existing: set[str] = set()
                if keys:
                    rows = await session.execute(select(Event.dedup_key).where(Event.dedup_key.in_(keys)))
                    existing = {r[0] for r in rows.all()}

                fresh: list[Event] = []
                for spec in event_specs:
                    if spec.get("dedup_key") and spec["dedup_key"] in existing:
                        continue
                    existing.add(spec.get("dedup_key"))
                    fresh.append(
                        Event(
                            source_key=camera_source_key(camera.key),
                            source_id=source.id,
                            **spec,
                        )
                    )
                if fresh:
                    session.add_all(fresh)
                    await session.flush()
                    for event in fresh:
                        alerts = await evaluate_event(session, event)
                        for alert in alerts:
                            alert_payloads.append(AlertOut.model_validate(alert).model_dump(mode="json"))
                        event_payloads.append(EventOut.model_validate(event).model_dump(mode="json"))

            await session.commit()

        for payload in event_payloads:
            await bus.publish({"kind": "event", "data": payload})
        for payload in alert_payloads:
            await bus.publish({"kind": "alert", "data": payload})
        if alert_payloads:
            schedule_alert_dispatch(alert_payloads)

        if event_payloads:
            logger.info(
                "camera %s: +%d events, %d alerts", camera_id, len(event_payloads), len(alert_payloads)
            )

    except Exception:  # noqa: BLE001 - vision must never crash the app
        logger.exception("persist_camera_events failed for camera %s", camera_id)
