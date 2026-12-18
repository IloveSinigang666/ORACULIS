"""Public camera catalog API (live HLS video only).

- `GET  /publiccams/sources`            — ingest registry (per-source stats)
- `POST /publiccams/sources/{key}/sync` — kick one source sync now
- `POST /publiccams/sources/{key}/toggle` — enable/disable one source
- `POST /publiccams/probe`              — run one liveness probe cycle now
- `GET  /publiccams/{canonical}`        — one cam (panel detail, live stream URL)
- `POST /publiccams/{canonical}/track`  — register live stream -> YOLO pipeline
- `DELETE /publiccams/{canonical}/track`

The globe itself reads the live `camera_catalog` view via the /worldcams
endpoints — this router handles source management and public-cam details.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from typing import Any

import httpx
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

# Tracked public cams are continuous live HLS streams, so they run the full
# motion + YOLO pipeline at a modest cadence.
PUBLIC_TRACK_DEFAULTS: dict[str, Any] = {
    "camera_type": "world",
    "motion_enabled": True,
    "detect_enabled": True,
    "target_fps": 2,
    "detection_interval_sec": 15,
    "motion_cooldown_sec": 60,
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
        "mk": "hls",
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


# --- Low-latency stream resolution -----------------------------------------
#
# The viewer calls GET /{canonical}/stream once and receives a playback ladder:
#   mode "webrtc" -> WHEP (sub-second, MediaMTX on-demand pull of the agency HLS)
#   mode "hls"    -> direct agency HLS (or MediaMTX LL-HLS when bridged)
#   mode "still"  -> snapshot-only camera
#
# MediaMTX paths are registered lazily here and only pull while a reader is
# connected (sourceOnDemand + closeAfter), so idle cams cost nothing.

_CODEC_CACHE: OrderedDict[str, tuple[bool, float]] = OrderedDict()
_CODEC_TTL_S = 3600.0
_CODECS_RE = re.compile(r'CODECS="([^"]+)"')
_MASTER_RE = re.compile(r'#EXT-X-STREAM-INF:.*\n(.+)')

# Bounded LRU of viewer-only MediaMTX paths; the oldest entry is dropped when
# the cap is hit so the MediaMTX config cannot grow without limit.
_WC_PATH_LRU: OrderedDict[str, float] = OrderedDict()
_WC_PATH_CAP = 64


async def _h264_playable(stream_url: str) -> bool:
    """Cheap codec guard: WebRTC (WHEP) only carries H.264 video tracks.

    Parses the HLS playlist (master -> first variant, max two hops) for a
    CODECS attribute. No attribute / unreachable stream -> assume playable;
    the frontend ladder steps down on real failures anyway.
    """
    cached = _CODEC_CACHE.get(stream_url)
    now = time.monotonic()
    if cached and now - cached[1] < _CODEC_TTL_S:
        _CODEC_CACHE.move_to_end(stream_url)
        return cached[0]

    ok = True
    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            url = stream_url
            for _ in range(2):
                response = await client.get(url)
                if response.status_code != 200:
                    break
                text = response.text
                match = _CODECS_RE.search(text)
                if match:
                    codecs = match.group(1).lower()
                    # H.265/AV1 cannot ride WebRTC WHEP in MediaMTX.
                    ok = not any(c.startswith(("hvc1", "hev1", "av01")) for c in codecs.split(","))
                    break
                if "#EXT-X-STREAM-INF" not in text:
                    break  # media playlist without CODECS — assume playable
                next_line = _MASTER_RE.search(text)
                if not next_line:
                    break
                url = next_line.group(1).strip()
    except Exception:  # noqa: BLE001 — network trouble must never 500 the viewer
        logger.debug("codec probe failed for %s; assuming playable", stream_url, exc_info=True)

    _CODEC_CACHE[stream_url] = (ok, now)
    _CODEC_CACHE.move_to_end(stream_url)
    while len(_CODEC_CACHE) > 512:
        _CODEC_CACHE.popitem(last=False)
    return ok


async def _prune_wc_paths() -> None:
    while len(_WC_PATH_LRU) > _WC_PATH_CAP:
        oldest, _ = _WC_PATH_LRU.popitem(last=False)
        await mediamtx.delete_public_path(oldest)


@router.get("/{canonical}/stream")
async def get_stream(canonical: str, session: SessionDep) -> dict[str, Any]:
    cam = (
        await session.execute(select(PublicCamera).where(PublicCamera.canonical_id == canonical))
    ).scalar_one_or_none()
    if cam is None:
        raise HTTPException(status_code=404, detail="Camera not found in catalog")

    base = {
        "cid": cam.canonical_id,
        "attribution": cam.attribution,
        "source_url": cam.stream_url,
        "still_url": cam.still_url,
        "whep_url": None,
        "hls_url": None,
        "webrtc": False,
    }

    if cam.media_kind != "hls" or not cam.stream_url:
        return {**base, "mode": "still"}

    # Bridge through MediaMTX when available: tracked cams reuse their
    # pipeline path, untracked cams get an on-demand viewer path (wc-*).
    if mediamtx.enabled():
        if cam.tracked and cam.camera_id:
            camera = await session.get(Camera, cam.camera_id)
            if camera is not None:
                await mediamtx.register_path(camera)
                base["whep_url"] = mediamtx.webrtc_url(camera)
                base["hls_url"] = mediamtx.hls_url(camera)
        else:
            if await mediamtx.register_public_path(cam.canonical_id, cam.stream_url):
                _WC_PATH_LRU[cam.canonical_id] = time.monotonic()
                base["whep_url"] = mediamtx.public_webrtc_url(cam.canonical_id)
                base["hls_url"] = mediamtx.public_hls_url(cam.canonical_id)
                await _prune_wc_paths()
        base["webrtc"] = bool(base["whep_url"]) and await _h264_playable(cam.stream_url)

    mode = "webrtc" if base["webrtc"] else "hls"
    return {**base, "mode": mode}


@router.post("/{canonical}/track")
async def track_public_camera(canonical: str, session: SessionDep) -> dict[str, Any]:
    cam = (
        await session.execute(select(PublicCamera).where(PublicCamera.canonical_id == canonical))
    ).scalar_one_or_none()
    if cam is None:
        raise HTTPException(status_code=404, detail="Camera not found in catalog")
    if cam.media_kind != "hls" or not cam.stream_url:
        raise HTTPException(
            status_code=409, detail="Only live HLS camera streams can be tracked"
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
        source=cam.stream_url,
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
