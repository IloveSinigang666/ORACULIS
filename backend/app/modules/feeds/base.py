"""FeedCollector base class.

A feed polls a public (or authorized) data source, normalizes results into
`Event` rows, and inherits for free:
- deduplication (via `dedup_key`),
- source health tracking (#158),
- alert rules evaluation,
- SSE publication to all connected dashboards.

Subclasses implement `collect()` and return unsaved Event objects with
`dedup_key` set where possible.
"""

import logging
from abc import ABC, abstractmethod

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.event_bus import bus
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import Alert, Event, Source
from app.modules.alerting.rules import evaluate_event
from app.modules.notify.dispatch import schedule_alert_dispatch
from app.schemas.alert import AlertOut
from app.schemas.event import EventOut

logger = logging.getLogger(__name__)


def event_payload(event: Event) -> dict:
    return EventOut.model_validate(event).model_dump(mode="json")


def alert_payload(alert: Alert) -> dict:
    return AlertOut.model_validate(alert).model_dump(mode="json")


class FeedCollector(ABC):
    key: str
    name: str
    source_type: str = "public"
    # Name of the Settings attribute holding this feed's poll interval.
    interval_setting: str

    @property
    def interval(self) -> int:
        return int(getattr(settings, self.interval_setting))

    @abstractmethod
    async def collect(self, session: AsyncSession) -> list[Event]:
        """Fetch the upstream source and return normalized (unsaved) events."""

    # ------------------------------------------------------------------ run

    async def run(self) -> None:
        """One poll cycle: collect -> dedupe -> store -> rules -> publish."""
        try:
            async with SessionLocal() as session:
                source = await self._get_source(session)
                if not source.enabled:
                    logger.debug("feed %s: disabled, skipping", self.key)
                    return

                events: list[Event] = []
                alerts: list[Alert] = []
                try:
                    events = await self.collect(session)
                    events = await self._filter_new(session, events)
                    if events:
                        session.add_all(events)
                        await session.flush()  # assign IDs for alert linkage
                        for event in events:
                            alerts.extend(await evaluate_event(session, event))
                    await self._mark_success(session, source)
                    await session.commit()
                except IntegrityError:
                    # Lost a dedup race; discard the rolled-back batch entirely
                    # so phantom rows are never published.
                    await session.rollback()
                    events = []
                    alerts = []
                    logger.info("feed %s: duplicate batch, skipped", self.key)

            for event in events:
                await bus.publish({"kind": "event", "data": event_payload(event)})
            for alert in alerts:
                await bus.publish({"kind": "alert", "data": alert_payload(alert)})
            if alerts:
                schedule_alert_dispatch([alert_payload(alert) for alert in alerts])

            if events:
                logger.info("feed %s: +%d events, %d alerts", self.key, len(events), len(alerts))

        except Exception as exc:  # noqa: BLE001 - a feed failing must never crash the app
            logger.exception("feed %s failed: %s", self.key, exc)
            try:
                async with SessionLocal() as session:
                    source = await self._get_source(session)
                    await self._mark_failure(session, source, f"{type(exc).__name__}: {exc}")
                    await session.commit()
            except Exception:  # noqa: BLE001
                logger.exception("feed %s: could not record failure state", self.key)

    # -------------------------------------------------------------- helpers

    async def _get_source(self, session: AsyncSession) -> Source:
        result = await session.execute(select(Source).where(Source.key == self.key))
        source = result.scalar_one_or_none()
        if source is None:
            source = Source(
                key=self.key,
                name=self.name,
                source_type=self.source_type,
                poll_interval=self.interval,
            )
            session.add(source)
            await session.flush()
        return source

    async def _mark_success(self, session: AsyncSession, source: Source) -> None:
        source.last_success_at = utcnow()
        source.consecutive_failures = 0
        source.last_error = None

    async def _mark_failure(self, session: AsyncSession, source: Source, error: str) -> None:
        source.consecutive_failures = (source.consecutive_failures or 0) + 1
        source.last_error = error[:1000]
        source.last_error_at = utcnow()

    async def _filter_new(self, session: AsyncSession, events: list[Event]) -> list[Event]:
        """Drop events whose dedup_key is already stored (or duplicated in-batch)."""
        keys: list[str] = [e.dedup_key for e in events if e.dedup_key]
        if not keys:
            return events

        result = await session.execute(select(Event.dedup_key).where(Event.dedup_key.in_(keys)))
        existing = {row[0] for row in result.all()}

        seen: set[str] = set()
        fresh: list[Event] = []
        for event in events:
            if event.dedup_key and (event.dedup_key in existing or event.dedup_key in seen):
                continue
            if event.dedup_key:
                seen.add(event.dedup_key)
            fresh.append(event)
        return fresh
