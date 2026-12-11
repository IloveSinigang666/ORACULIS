"""World camera globe API (Windy + public agency catalogs, merged).

The globe reads the `camera_catalog` VIEW = Windy catalog ∪ public agency cams
(Caltrans, CARS 511, …), so clustering, pagination and ETag treat every source
as one catalog.

- `GET  /worldcams`            — GeoJSON points (paginated)
- `GET  /worldcams/clusters`   — server-side aggregated clusters (~45 px spacing)
- `GET  /worldcams/stats`      — Windy sync status
- `POST /worldcams/sync`       — kick a Windy sweep cycle
- `GET  /worldcams/{id}`       — one Windy cam (panel detail)
- `POST /worldcams/{id}/track` — register as a `world` camera -> vision pipeline
- `DELETE /worldcams/{id}/track`

Public-cam details/tracking live under /publiccams/*; features carry `src` +
`cid` so the frontend routes to the right detail endpoint.
"""

import logging
import re
import uuid as uuid_module
from typing import Any

import orjson
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import Integer, cast, func, select

from app.api.deps import SessionDep
from app.core.config import settings
from app.models import Camera, Source
from app.models.catalog_view import CameraCatalogRow, camera_catalog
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
    """GeoJSON feature for one Windy cam (detail endpoint)."""
    properties: dict[str, Any] = {
        "id": cam.webcam_id,
        "cid": f"windy:{cam.webcam_id}",
        "src": "windy",
        "mk": "still",
        "n": cam.title,
        "c": ", ".join(x for x in [cam.city, cam.country] if x),
        "s": cam.status,
        "v": cam.view_count,
        "tr": 1 if cam.tracked else 0,
    }
    if detailed:
        properties["t"] = cam.thumbnail_url
        properties["pr"] = cam.preview_url  # higher-res still for the live view
        properties["p"] = cam.player_url
    return {
        "type": "Feature",
        "id": cam.webcam_id,
        "properties": properties,
        "geometry": {"type": "Point", "coordinates": [cam.lon, cam.lat]},
    }


def _view_feature(row: CameraCatalogRow) -> dict[str, Any]:
    """Slim GeoJSON feature from one merged catalog row (no ORM hydration)."""
    is_windy = row.src == "windy"
    properties: dict[str, Any] = {
        "id": row.num_id if is_windy else None,
        "cid": row.canonical,
        "src": row.src,
        "n": row.title,
        "c": row.place or "",
        "s": row.status,
        "v": int(row.views or 0),
        "mk": row.media,
        "tr": int(row.tracked or 0),
    }
    if not is_windy and row.attribution:
        properties["at"] = row.attribution
    return {
        "type": "Feature",
        "id": row.canonical,
        "properties": properties,
        "geometry": {"type": "Point", "coordinates": [row.lon, row.lat]},
    }


def _json_response(payload: dict[str, Any], *, etag: str | None = None) -> Response:
    """orjson-encoded JSON with ETag/Cache-Control revalidation headers."""
    headers = {"Cache-Control": "no-cache"}
    if etag:
        headers["ETag"] = etag
    return Response(content=orjson.dumps(payload), media_type="application/json", headers=headers)


def _catalog_filters(
    *,
    bbox: str | None,
    search: str | None,
    live_only: bool,
    sources: str | None = None,
) -> tuple[list[Any], str]:
    """Shared WHERE conditions over the merged catalog view."""
    conditions: list[Any] = [camera_catalog.c.lat.is_not(None), camera_catalog.c.lon.is_not(None)]
    if live_only:
        conditions.append(camera_catalog.c.status == "active")
    if sources:
        wanted = [s.strip() for s in sources.split(",") if s.strip()]
        if wanted:
            conditions.append(camera_catalog.c.src.in_(wanted))
    if bbox:
        try:
            min_lon, min_lat, max_lon, max_lat = (float(p) for p in bbox.split(","))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="bbox must be minLon,minLat,maxLon,maxLat") from exc
        conditions.extend(
            [
                camera_catalog.c.lon >= min_lon,
                camera_catalog.c.lon <= max_lon,
                camera_catalog.c.lat >= min_lat,
                camera_catalog.c.lat <= max_lat,
            ]
        )
    if search:
        like = f"%{search.strip()}%"
        conditions.append(camera_catalog.c.title.ilike(like) | camera_catalog.c.place.ilike(like))
    return conditions, (bbox or "")


async def _catalog_etag(
    session: SessionDep,
    conditions: list[Any],
    request: Request,
) -> str:
    """Weak ETag derived from the filtered row count + newest catalog entry."""
    row = (
        await session.execute(
            select(
                func.count(),
                func.max(camera_catalog.c.refreshed_at),
                func.max(camera_catalog.c.canonical),
            ).where(*conditions)
        )
    ).one()
    stamp = re.sub(r"\W", "", str(row[1]))[:16] if row[1] else "0"
    return f'W/"cc-{row[0]}-{stamp}-{hash(request.url.query) & 0xFFFFFFFF:08x}"'


def _abbrev_count(n: int) -> str:
    """supercluster-style cluster labels: 999 / 1.2k / 3.4M."""
    if n >= 1_000_000:
        text = f"{n / 1e6:.1f}M"
    elif n >= 1_000:
        text = f"{n / 1e3:.1f}k"
    else:
        return str(n)
    return text.replace(".0", "")


@router.get("")
async def list_worldcams(
    request: Request,
    session: SessionDep,
    bbox: str | None = Query(None, description="minLon,minLat,maxLon,maxLat"),
    search: str | None = Query(None, max_length=120),
    live_only: bool = True,
    sources: str | None = Query(None, description="comma-separated src filter, e.g. windy,caltrans"),
    limit: int = Query(8000, ge=1, le=30000),
    offset: int = Query(0, ge=0),
) -> Response:
    """Merged catalog points for the globe cluster layer (popularity order)."""
    conditions, _ = _catalog_filters(bbox=bbox, search=search, live_only=live_only, sources=sources)
    etag = await _catalog_etag(session, conditions, request)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "no-cache"})

    total = (
        await session.execute(
            select(func.count()).select_from(select(camera_catalog.c.canonical).where(*conditions).subquery())
        )
    ).scalar_one()
    rows = (
        await session.execute(
            select(camera_catalog)
            .where(*conditions)
            .order_by(camera_catalog.c.views.desc(), camera_catalog.c.canonical)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return _json_response(
        {"total": total, "type": "FeatureCollection", "features": [_view_feature(row) for row in rows]},
        etag=etag,
    )


@router.get("/clusters")
async def worldcam_clusters(
    request: Request,
    session: SessionDep,
    zoom: int = Query(2, ge=0, le=22),
    bbox: str | None = Query(None, description="minLon,minLat,maxLon,maxLat"),
    search: str | None = Query(None, max_length=120),
    live_only: bool = True,
    sources: str | None = Query(None, description="comma-separated src filter"),
) -> Response:
    """Server-side cluster aggregation for the globe (~45 px bubble spacing).

    Aggregates non-tracked cams into grid cells sized from the zoom level; a
    cell with one cam stays an individual (clickable) point. Tracked cams are
    never aggregated so they always render as their own white markers.
    """
    conditions, _ = _catalog_filters(bbox=bbox, search=search, live_only=live_only, sources=sources)
    etag = await _catalog_etag(session, conditions, request)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "no-cache"})

    total = (
        await session.execute(
            select(func.count()).select_from(select(camera_catalog.c.canonical).where(*conditions).subquery())
        )
    ).scalar_one()

    cell = 63.0 / (2**zoom)  # ≈ 45 px at 256 px tiles
    gx = cast((camera_catalog.c.lon + 180.0) / cell, Integer)
    gy = cast((camera_catalog.c.lat + 90.0) / cell, Integer)
    cluster_rows = (
        await session.execute(
            select(
                func.avg(camera_catalog.c.lon),
                func.avg(camera_catalog.c.lat),
                func.count(),
                func.min(camera_catalog.c.canonical),
            )
            .where(*conditions, camera_catalog.c.tracked == 0)
            .group_by(gx, gy)
        )
    ).all()

    features: list[dict[str, Any]] = []
    single_canonicals: list[str] = []
    for avg_lon, avg_lat, count, min_canonical in cluster_rows:
        if count == 1 and min_canonical is not None:
            single_canonicals.append(min_canonical)  # resolved below in one batched query
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {"cnt": count, "lab": _abbrev_count(count)},
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(avg_lon, 5), round(avg_lat, 5)],
                },
            }
        )

    if single_canonicals:
        single_rows = (
            await session.execute(
                select(camera_catalog).where(
                    *conditions, camera_catalog.c.canonical.in_(single_canonicals)
                )
            )
        ).all()
        by_canonical = {row.canonical: row for row in single_rows}
        for canonical in single_canonicals:
            if canonical in by_canonical:
                features.append(_view_feature(by_canonical[canonical]))

    # Tracked cams always render as their own white markers.
    tracked_rows = (
        await session.execute(select(camera_catalog).where(*conditions, camera_catalog.c.tracked == 1))
    ).all()
    features.extend(_view_feature(row) for row in tracked_rows)

    return _json_response(
        {"total": total, "type": "FeatureCollection", "features": features},
        etag=etag,
    )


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
