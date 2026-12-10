"""Source reliability scoring (feature #84) + event confidence (#79).

Score in [0.05, 0.98], derived from feed health:
- base 0.7,
- -0.12 per consecutive failure (floor at 0.05),
- +0.15 when the last success is within 2 poll intervals,
- +0.05 bonus for steady contribution (events in the last 24h > 0).

Event confidence (#79) combines the collector-provided confidence with the
source's reliability: effective = event.confidence * source.reliability.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select

from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import Source

logger = logging.getLogger(__name__)

BASE = 0.7
FAILURE_PENALTY = 0.12
FRESH_BONUS = 0.15
ACTIVE_BONUS = 0.05
MIN_SCORE, MAX_SCORE = 0.05, 0.98


def compute_score(source: Source, events_24h: int) -> float:
    score = BASE
    failures = min(source.consecutive_failures or 0, 5)
    score -= FAILURE_PENALTY * failures
    if source.last_success_at is not None and source.poll_interval:
        fresh_within = max(2 * source.poll_interval, 300)
        if (utcnow() - source.last_success_at).total_seconds() <= fresh_within:
            score += FRESH_BONUS
    if events_24h > 0:
        score += ACTIVE_BONUS
    return round(min(max(score, MIN_SCORE), MAX_SCORE), 2)


async def recompute_reliability() -> dict[str, dict]:
    """Recompute and persist reliability for all sources. Returns summary map."""
    from datetime import datetime

    from app.models.event import Event

    async with SessionLocal() as session:
        sources = (await session.execute(select(Source))).scalars().all()
        day_ago = utcnow() - timedelta(hours=24)
        counts_rows = await session.execute(
            select(Event.source_key, func.count()).where(Event.occurred_at >= day_ago).group_by(Event.source_key)
        )
        counts = {k: v for k, v in counts_rows.all()}

        summary: dict[str, dict] = {}
        for source in sources:
            events_24h = counts.get(source.key, 0)
            score = compute_score(source, events_24h)
            source.reliability = score
            summary[source.key] = {
                "score": score,
                "consecutive_failures": source.consecutive_failures,
                "events_24h": events_24h,
            }
        await session.commit()
        return summary
