"""Cross-source event correlation (feature #78).

Groups recent geo-located events that are close in space AND time but come
from different sources (e.g., a severe weather cell near earthquake activity).
Emits `correlation` events referencing the related events.
"""

from __future__ import annotations

import logging
import math
from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models.event import Event

logger = logging.getLogger(__name__)

LOOKBACK_HOURS = 12
MAX_PAIRS = 20


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


async def find_correlations() -> list[dict]:
    """Returns correlation groups [{event_ids, types, sources, lat, lon}]."""
    now = utcnow()
    window_start = now - timedelta(hours=LOOKBACK_HOURS)
    max_km = settings.correlation_distance_km
    max_dt = timedelta(minutes=settings.correlation_time_minutes)

    async with SessionLocal() as session:
        rows = (
            await session.execute(
                select(Event)
                .where(
                    Event.occurred_at >= window_start,
                    Event.lat.is_not(None),
                    Event.lon.is_not(None),
                )
                .order_by(Event.occurred_at.desc())
                .limit(500)
            )
        ).scalars().all()

    # Union-find grouping over qualifying pairs.
    parent: dict[str, str] = {str(e.id): str(e.id) for e in rows}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_id = {str(e.id): e for e in rows}
    pairs = 0
    for i, a in enumerate(rows):
        for b in rows[i + 1 :]:
            if pairs >= MAX_PAIRS * 50:
                break
            if a.source_key == b.source_key:
                continue
            dt = abs((a.occurred_at - b.occurred_at).total_seconds())
            if dt > max_dt.total_seconds():
                continue
            if _haversine_km(a.lat, a.lon, b.lat, b.lon) > max_km:
                continue
            union(str(a.id), str(b.id))
            pairs += 1

    groups: dict[str, list[str]] = {}
    for event_id in parent:
        groups.setdefault(find(event_id), []).append(event_id)

    results: list[dict] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        events = [by_id[m] for m in members]
        sources = {e.source_key for e in events}
        if len(sources) < 2:
            continue
        lat = sum(e.lat for e in events) / len(events)
        lon = sum(e.lon for e in events) / len(events)
        results.append(
            {
                "event_ids": members[:20],
                "types": sorted({e.type for e in events}),
                "sources": sorted(sources),
                "lat": round(lat, 4),
                "lon": round(lon, 4),
            }
        )
        if len(results) >= MAX_PAIRS:
            break
    return results


async def run_correlation_scan() -> int:
    """Scan and persist correlation events. Returns count persisted."""
    groups = await find_correlations()
    if not groups:
        return 0

    now = utcnow()
    bucket = int(now.timestamp() // settings.correlation_interval)
    emitted = 0

    async with SessionLocal() as session:
        for group in groups:
            dedup_key = f"corr:{bucket}:{hash(tuple(sorted(group['event_ids']))) % 10**10}"
            existing = await session.execute(select(Event).where(Event.dedup_key == dedup_key))
            if existing.scalar_one_or_none() is not None:
                continue
            session.add(
                Event(
                    source_key="correlator",
                    type="correlation",
                    severity="info",
                    title=f"Correlated activity: {' + '.join(group['types'])}",
                    description=(
                        f"{len(group['event_ids'])} events from "
                        f"{len(group['sources'])} sources within "
                        f"{settings.correlation_distance_km:.0f} km / "
                        f"{settings.correlation_time_minutes} min."
                    ),
                    lat=group["lat"],
                    lon=group["lon"],
                    occurred_at=now,
                    confidence=0.7,
                    dedup_key=dedup_key,
                    raw=group,
                )
            )
            emitted += 1
        await session.commit()

    if emitted:
        logger.info("correlation scan: %d correlation event(s) persisted", emitted)
    return emitted
