"""Dashboard stats (feature #10)."""

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.time import utcnow
from app.models import Alert, Source
from app.models.event import Event
from app.schemas.dashboard import DashboardStats

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _source_online(source: Source) -> bool:
    if source.last_success_at is None or source.poll_interval is None:
        return False
    return (utcnow() - source.last_success_at).total_seconds() <= max(3 * source.poll_interval, 300)


@router.get("/stats", response_model=DashboardStats)
async def stats(session: SessionDep) -> DashboardStats:
    now = utcnow()

    events_total = (
        await session.execute(select(func.count()).select_from(Event))
    ).scalar_one()

    events_24h = (
        await session.execute(
            select(func.count()).select_from(Event).where(Event.occurred_at >= now - timedelta(hours=24))
        )
    ).scalar_one()

    sources = (await session.execute(select(Source))).scalars().all()
    sources_online = sum(1 for s in sources if _source_online(s))

    alerts_open = (
        await session.execute(select(func.count()).select_from(Alert).where(Alert.acknowledged.is_(False)))
    ).scalar_one()

    last_event_at = (
        await session.execute(select(func.max(Event.occurred_at)))
    ).scalar_one()

    return DashboardStats(
        events_total=events_total,
        events_24h=events_24h,
        sources_total=len(sources),
        sources_online=sources_online,
        alerts_open=alerts_open,
        last_event_at=last_event_at,
    )
