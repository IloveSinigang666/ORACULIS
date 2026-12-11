"""Public camera catalog API (Phase 7).

- `GET  /publiccams/sources`            — ingest registry (per-source stats)
- `POST /publiccams/sources/{key}/sync` — kick one source sync now
- `POST /publiccams/probe`              — run one liveness probe cycle now
- `GET  /publiccams/{canonical}`        — one cam (panel detail, slim shape)
- `POST /publiccams/{canonical}/track`  — register snapshot cam -> YOLO pipeline
- `DELETE /publiccams/{canonical}/track`

The globe itself reads the merged `camera_catalog` view via the /worldcams
endpoints — this router handles source management and public-cam details.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import Camera, Source
from app.models.public_camera import CameraSource, PublicCamera
from app.modules.publiccams import REGISTRY, get_source, run_probe_cycle, run_source_sync
from app.modules.vision import mediamtx
from app.modules.vision.manager import camera_manager
from app.modules.vision.persist import ensure_camera_source

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/publiccams", tags=["publiccams"])

# Public snapshot cams join the pipeline like Windy world cams: stills only,
# detection at a relaxed cadence.
PUBLIC_TRACK_DEFAULTS: dict[str, Any] = {
    "camera_type": "world",
    "motion_enabled": False,
    "detect_enabled": True,
    "target_fps": 1,
    "detection_interval_sec": 900,
    "motion_cooldown_sec": 3600,
}


def _detail_properties(cam: PublicCamera) -> dict[str, Any]:
    return {
        "id": None,
        "cid": cam.canonical_id,
        "src": cam.source,
        "n": cam.title,
        "c": cam.place or "",
        "s": "active" if cam.status == "online" else "inactive",
        "v": 0,
        "mk": cam.media_kind,
        "t": cam.still_url,
        "pr": cam.still_url,
        "p": None,
        "stream": cam.stream_url,
        "tr": 1 if cam.tracked else 0,
        "camera_id": str(cam.camera_id) if cam.camera_id else None,
        "at": cam.attribution,
    }


@router.get("/sources")
async def list_sources(session: SessionDep) -> list[dict]:
    rows = (await session.execute(select(CameraSource).order_by(CameraSource.key))).scalars().all()
    from app.core.time import iso_utc

    result = []
    for row in rows:
        spec = get_source(row.key)
        result.append(
            {
                "key": row.key,
                "name": row.name,
                "licence_kind": row.licence_kind,
                "attribution": row.attribution,
                "enabled": row.enabled,
                "interval_s": spec.interval_s if spec else row.interval_s,
                "run_count": row.run_count,
                "last_run_at": iso_utc(row.last_run_at) if row.last_run_at else None,
                "last_duration_ms": row.last_duration_ms,
                "last_ok_at": iso_utc(row.last_ok_at) if row.last_ok_at else None,
                "last_error": row.last_error,
                "camera_count": row.camera_count,
                "online_count": row.online_count,
                "live_count": row.live_count,
                "duplicates_hidden": row.duplicates_hidden,
            }
        )
    return result


@router.post("/sources/{key}/sync")
async def trigger_source_sync(key: str) -> dict:
    """Kick one sync of this source in the background."""
    if get_source(key) is None:
        raise HTTPException(status_code=404, detail=f"Unknown source '{key}'")

    async def _run() -> None:
        try:
            await run_source_sync(key)
        except Exception:  # noqa: BLE001
            logger.exception("manual publiccam sync failed: %s", key)

    asyncio.create_task(_run())
    return {"started": True, "source": key}


@router.post("/sources/{key}/toggle")
async def toggle_source(key: str, session: SessionDep, enabled: bool | None = None) -> dict:
    spec = get_source(key)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown source '{key}'")
    row = (
        await session.execute(select(CameraSource).where(CameraSource.key == key))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Source not initialized yet")
    row.enabled = (not row.enabled) if enabled is None else enabled
    await session.commit()
    return {"key": key, "enabled": row.enabled}


@router.post("/probe")
async def trigger_probe() -> dict:
    """Run one liveness probe cycle in the background."""
    asyncio.create_task(run_probe_cycle())
    return {"started": True}


@router.get("/{canonical}")
async def get_public_camera(canonical: str, session: SessionDep) -> dict[str, Any]:
    cam = (
        await session.execute(select(PublicCamera).where(PublicCamera.canonical_id == canonical))
    ).scalar_one_or_none()
    if cam is None:
        raise HTTPException(status_code=404, detail="Camera not found in catalog")
    return {"type": "Feature", "properties": _detail_properties(cam)}


@router.post("/{canonical}/track")
async def track_public_camera(canonical: str, session: SessionDep) -> dict[str, Any]:
    cam = (
        await session.execute(select(PublicCamera).where(PublicCamera.canonical_id == canonical))
    ).scalar_one_or_none()
    if cam is None:
        raise HTTPException(status_code=404, detail="Camera not found in catalog")
    if cam.media_kind != "snapshot" or not cam.still_url:
        raise HTTPException(
            status_code=409, detail="Only snapshot cams can be tracked (stream support is coming)"
        )
    if cam.tracked and cam.camera_id:
        raise HTTPException(status_code=409, detail="Camera already tracked")

    key = f"public-{cam.source}-{cam.native_id}"
    existing = (await session.execute(select(Camera).where(Camera.key == key))).scalar_one_or_none()
    if existing is not None:
        cam.tracked, cam.camera_id = True, existing.id
        await session.commit()
        raise HTTPException(status_code=409, detail="Camera already tracked")

    camera = Camera(
        key=key,
        name=cam.title[:255],
        source=cam.still_url,
        location_name=cam.place,
        lat=cam.lat,
        lon=cam.lon,
        **PUBLIC_TRACK_DEFAULTS,
    )
    session.add(camera)
    await ensure_camera_source(session, camera)
    await session.flush()
    cam.tracked, cam.camera_id = True, camera.id
    await session.commit()
    await session.refresh(camera)

    await camera_manager.start_camera(camera)
    await mediamtx.register_path(camera)
    logger.info("Public cam tracked: %s -> camera %s", canonical, camera.key)

    from app.schemas.camera import CameraOut

    item = CameraOut.model_validate(camera)
    item.running = camera.id in camera_manager.running_ids()
    return {"tracked": True, "canonical": canonical, "camera": item.model_dump(mode="json")}


@router.delete("/{canonical}/track")
async def untrack_public_camera(canonical: str, session: SessionDep) -> dict:
    cam = (
        await session.execute(select(PublicCamera).where(PublicCamera.canonical_id == canonical))
    ).scalar_one_or_none()
    if cam is None or not cam.tracked or cam.camera_id is None:
        raise HTTPException(status_code=404, detail="Camera is not tracked")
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
    return {"tracked": False, "canonical": canonical}


_ = REGISTRY  # imported for parity; the registry drives the scheduler instead
