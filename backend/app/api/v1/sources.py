"""Source registry + manual feed triggering (features #142, #158)."""

import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.config import settings
from app.models.source import Source
from app.schemas.source import SourceOut
from app.workers.scheduler import get_collectors

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("", response_model=list[SourceOut])
async def list_sources(session: SessionDep) -> list[SourceOut]:
    rows = (await session.execute(select(Source).order_by(Source.key))).scalars().all()
    return [SourceOut.model_validate(s) for s in rows]


@router.post("/{key}/run")
async def run_source(key: str, background: BackgroundTasks) -> dict:
    """Trigger an immediate feed poll (dev/demo convenience)."""
    collector = get_collectors().get(key)
    if collector is None:
        raise HTTPException(status_code=404, detail=f"Unknown source '{key}'")
    background.add_task(collector.run)
    logger.info("Manual run triggered for source '%s'", key)
    return {"status": "triggered", "key": key, "scheduler": settings.start_scheduler}


@router.patch("/{key}/toggle", response_model=SourceOut)
async def toggle_source(key: str, session: SessionDep) -> SourceOut:
    source = (
        await session.execute(select(Source).where(Source.key == key))
    ).scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail=f"Unknown source '{key}'")
    source.enabled = not source.enabled
    await session.commit()
    return SourceOut.model_validate(source)
