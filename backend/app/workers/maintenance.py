"""Maintenance jobs: transient event TTL + retention policy (#133)."""

import logging
from datetime import timedelta

from sqlalchemy import delete

from app.core.config import settings
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models.event import TRANSIENT_EVENT_TYPES, Event

logger = logging.getLogger(__name__)


async def run_maintenance() -> None:
    now = utcnow()

    async with SessionLocal() as session:
        ttl_cutoff = now - timedelta(minutes=settings.transient_event_ttl_minutes)
        result = await session.execute(
            delete(Event).where(
                Event.type.in_(TRANSIENT_EVENT_TYPES),
                Event.occurred_at < ttl_cutoff,
            )
        )
        transient_deleted = result.rowcount or 0

        retained_deleted = 0
        if settings.retention_days > 0:
            retention_cutoff = now - timedelta(days=settings.retention_days)
            result = await session.execute(delete(Event).where(Event.occurred_at < retention_cutoff))
            retained_deleted = result.rowcount or 0

        await session.commit()

    if transient_deleted or retained_deleted:
        logger.info(
            "maintenance: pruned %d transient + %d retained-expired events",
            transient_deleted,
            retained_deleted,
        )
