"""World camera catalog API (Windy Webcams).

- `GET  /worldcams`            — GeoJSON points for the clustered globe layer
- `GET  /worldcams/stats`      — catalog/sync status
- `POST /worldcams/sync`       — kick a background sweep cycle
- `GET  /worldcams/{id}`       — one cam (panel refresh)
- `POST /worldcams/{id}/track` — register as a `world` camera -> vision pipeline
- `DELETE /worldcams/{id}/track`
"""

import logging
import uuid as uuid_module
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.config import settings
from app.models import Camera, Source
from app.models.worldcam import Worldcam, WorldcamCell
from app.modules.vision import mediamtx
from app.modules.vision.manager import camera_manager
from app.modules.vision.persist import ensure_camera_source
from app.modules.worldcams.sync import catalog_sync, run_sync_job

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/worldcams", tags=["worldcams"])

# Tracked world cams are stills refreshed upstream every few minutes: running
# motion detection on them would be noise, so they ship with detection only.
WORLD_TRACK_DEFAULTS: dict[str, Any] = {
    "camera_type": "world",
    "motion_enabled": False,
    "detect_enabled": True,
    "target_fps": 1,
    "detection_interval_sec": 900,
    "motion_cooldown_sec": 3600,
}


def _feature(cam: Worldcam, *, detailed: bool = True) -> dict[str, Any]:
    """GeoJSON feature for one cam.

    The list endpoint serves 60k+ features, so it uses ``detailed=False`` —
    thumbnail/player URLs are dropped there (the single-cam detail endpoint
    always includes them, and the UI fetches it when a panel opens).
    """
    properties: dict[str, Any] = {
        "id": cam.webcam_id,
        "n": cam.title,
        "c": ", ".join(x for x in [cam.city, cam.country] if x),
        "s": cam.status,
        "v": cam.view_count,
        "tr": 1 if cam.tracked else 0,
    }
    if detailed:
        properties["t"] = cam.thumbnail_url
        properties["p"] = cam.player_url
    return {
        "type": "Feature",
        "id": cam.webcam_id,
        "properties": properties,
        "geometry": {"type": "Point", "coordinates": [cam.lon, cam.lat]},
    }


@router.get("")
async def list_worldcams(
    session: SessionDep,
    bbox: str | None = Query(None, description="minLon,minLat,maxLon,maxLat"),
    search: str | None = Query(None, max_length=120),
    live_only: bool = True,
    limit: int = Query(8000, ge=1, le=25000),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """Catalog points for the globe cluster layer (ordered by popularity)."""
    query = select(Worldcam).where(Worldcam.lat.is_not(None), Worldcam.lon.is_not(None))
    if live_only:
        query = query.where(Worldcam.status == "active")
    if bbox:
        try:
            min_lon, min_lat, max_lon, max_lat = (float(p) for p in bbox.split(","))
        except ValueError:
            raise HTTPException(status_code=422, detail="bbox must be minLon,minLat,maxLon,maxLat")
        query = query.where(
            Worldcam.lon >= min_lon, Worldcam.lon <= max_lon,
            Worldcam.lat >= min_lat, Worldcam.lat <= max_lat,
        )
    if search:
        like = f"%{search.strip()}%"
        query = query.where(
            Worldcam.title.ilike(like)
            | Worldcam.city.ilike(like)
            | Worldcam.region.ilike(like)
            | Worldcam.country.ilike(like)
        )

    total = (
        await session.execute(select(func.count()).select_from(query.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            query.order_by(Worldcam.view_count.desc()).offset(offset).limit(limit)
        )
    ).scalars().all()
    return {
        "total": total,
        "type": "FeatureCollection",
        "features": [_feature(cam, detailed=False) for cam in rows],
    }


@router.get("/stats")
async def worldcams_stats(session: SessionDep) -> dict:
    catalog_total = (await session.execute(select(func.count()).select_from(Worldcam))).scalar_one()
    active_total = (
        await session.execute(
            select(func.count()).select_from(Worldcam).where(Worldcam.status == "active")
        )
    ).scalar_one()
    tracked_total = (
        await session.execute(
            select(func.count()).select_from(Worldcam).where(Worldcam.tracked.is_(True))
        )
    ).scalar_one()
    cells_done = (
        await session.execute(
            select(func.count()).select_from(WorldcamCell).where(WorldcamCell.status == "done")
        )
    ).scalar_one()
    cells_pending = (
        await session.execute(
            select(func.count()).select_from(WorldcamCell).where(WorldcamCell.status == "pending")
        )
    ).scalar_one()
    state = catalog_sync.state
    return {
        "enabled": bool(settings.windy_api_key),
        "catalog_total": catalog_total,
        "active_total": active_total,
        "tracked_total": tracked_total,
        "cells_done": cells_done,
        "cells_pending": cells_pending,
        "sync_running": state.running,
        "last_sync_at": state.last_finished_at.isoformat() if state.last_finished_at else None,
        "last_result": {
            "requests_used": state.last_result.requests_used,
            "cams_upserted": state.last_result.cams_upserted,
            "aborted": state.last_result.aborted,
        },
    }


@router.post("/sync")
async def trigger_sync() -> dict:
    """Kick one sweep cycle in the background."""
    if not settings.windy_api_key:
        raise HTTPException(status_code=409, detail="ORACULIS_WINDY_API_KEY is not configured")
    if catalog_sync.state.running:
        return {"started": False, "running": True}
    import asyncio

    asyncio.create_task(run_sync_job())
    return {"started": True, "running": True}


@router.get("/{webcam_id}")
async def get_worldcam(webcam_id: int, session: SessionDep) -> dict[str, Any]:
    cam = await session.get(Worldcam, webcam_id)
    if cam is None:
        raise HTTPException(status_code=404, detail="Webcam not found in catalog")
    feature = _feature(cam, detailed=True)
    feature["properties"]["player_url"] = cam.player_url
    feature["properties"]["camera_id"] = str(cam.camera_id) if cam.camera_id else None
    return feature


@router.post("/{webcam_id}/track")
async def track_worldcam(webcam_id: int, session: SessionDep) -> dict[str, Any]:
    """Register a catalog cam as a `world` camera -> pipeline activates."""
    cam = await session.get(Worldcam, webcam_id)
    if cam is None:
        raise HTTPException(status_code=404, detail="Webcam not found in catalog")
    if cam.tracked and cam.camera_id:
        existing = await session.get(Camera, cam.camera_id)
        if existing is not None:
            raise HTTPException(status_code=409, detail="Camera already tracked")
    if not cam.preview_url:
        raise HTTPException(status_code=409, detail="Webcam has no image source to track")

    key = f"world-{webcam_id}"
    existing_key = (
        await session.execute(select(Camera).where(Camera.key == key))
    ).scalar_one_or_none()
    if existing_key is not None:  # tracked before the tracked flag existed
        cam.tracked, cam.camera_id = True, existing_key.id
        await session.commit()
        raise HTTPException(status_code=409, detail="Camera already tracked")

    camera = Camera(
        key=key,
        name=cam.title[:255],
        source=cam.preview_url,
        location_name=", ".join(x for x in [cam.city, cam.country] if x) or None,
        lat=cam.lat,
        lon=cam.lon,
        **WORLD_TRACK_DEFAULTS,
    )
    session.add(camera)
    await ensure_camera_source(session, camera)
    await session.flush()
    cam.tracked, cam.camera_id = True, camera.id
    await session.commit()
    await session.refresh(camera)

    await camera_manager.start_camera(camera)
    await mediamtx.register_path(camera)
    logger.info("World cam tracked: %s -> camera %s", webcam_id, camera.key)

    from app.schemas.camera import CameraOut

    item = CameraOut.model_validate(camera)
    item.running = camera.id in camera_manager.running_ids()
    return {"tracked": True, "webcam_id": webcam_id, "camera": item.model_dump(mode="json")}


@router.delete("/{webcam_id}/track")
async def untrack_worldcam(webcam_id: int, session: SessionDep) -> dict:
    cam = await session.get(Worldcam, webcam_id)
    if cam is None or not cam.tracked or cam.camera_id is None:
        raise HTTPException(status_code=404, detail="Webcam is not tracked")
    camera = await session.get(Camera, cam.camera_id)
    if camera is not None:
        await camera_manager.stop_camera(camera.id)
        await mediamtx.delete_path(camera)
        source = (
            await session.execute(select(Source).where(Source.key == f"cam:{camera.key}"))
        ).scalar_one_or_none()
        if source is not None:
            await session.delete(source)
        await session.delete(camera)
    cam.tracked, cam.camera_id = False, None
    await session.commit()
    return {"tracked": False, "webcam_id": webcam_id}
