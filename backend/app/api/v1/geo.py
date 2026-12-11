"""GEOINT API: GeoJSON import/export (#54, #55) + offline raster tile cache (#56).

Offline maps work by proxying the Esri Canvas basemap through this backend and
caching every tile on disk. Once an area has been viewed it remains available
without internet access; MapLibre's ``grey-offline`` style points at this
endpoint. All cache access is best-effort: a stale cached tile is always
preferred over a network error.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.time import iso_utc, utcnow
from app.models.camera import Camera
from app.models.event import Event
from app.models.geo import GeoLayer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/geo", tags=["geo"])

TILE_ROOT = Path("data") / "tiles"
MAX_IMPORT_FEATURES = 5000
ALLOWED_GEOMETRIES = {
    "Point",
    "MultiPoint",
    "LineString",
    "MultiLineString",
    "Polygon",
    "MultiPolygon",
    "GeometryCollection",
}

# Esri Canvas basemap tile templates (z/y/x order is Esri's REST order).
TILE_STYLES: dict[str, dict[str, str]] = {
    "dark": {
        "base": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        "labels": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    },
    "light": {
        "base": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        "labels": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    },
    "satellite": {
        "base": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "labels": "",
    },
}


# --------------------------------------------------------------- validation


def _validate_feature_collection(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise HTTPException(status_code=422, detail="Expected a GeoJSON FeatureCollection")
    features = data.get("features")
    if not isinstance(features, list):
        raise HTTPException(status_code=422, detail="FeatureCollection.features must be a list")
    if len(features) > MAX_IMPORT_FEATURES:
        raise HTTPException(
            status_code=422,
            detail=f"Too many features ({len(features)} > {MAX_IMPORT_FEATURES})",
        )
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise HTTPException(status_code=422, detail=f"Feature {index} is not a GeoJSON Feature")
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            raise HTTPException(status_code=422, detail=f"Feature {index} has no geometry")
        if geometry.get("type") not in ALLOWED_GEOMETRIES:
            raise HTTPException(
                status_code=422,
                detail=f"Feature {index}: unsupported geometry '{geometry.get('type')}'",
            )
        if "coordinates" not in geometry and geometry.get("type") != "GeometryCollection":
            raise HTTPException(status_code=422, detail=f"Feature {index} has no coordinates")
    return data


class LayerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    color: str = "#d4d4d4"
    data: dict[str, Any]


# ------------------------------------------------------------------- layers


@router.get("/layers")
async def list_layers(
    session: SessionDep, include_data: bool = Query(False)
) -> list[dict]:
    rows = (
        await session.execute(select(GeoLayer).order_by(GeoLayer.created_at.desc()))
    ).scalars().all()
    items = [
        {
            "id": str(layer.id),
            "name": layer.name,
            "description": layer.description,
            "color": layer.color,
            "feature_count": layer.feature_count,
            "created_at": iso_utc(layer.created_at),
        }
        for layer in rows
    ]
    if include_data:
        for item, layer in zip(items, rows):
            item["data"] = layer.data
    return items


@router.post("/layers", status_code=201)
async def create_layer(payload: LayerCreate, session: SessionDep) -> dict:
    data = _validate_feature_collection(payload.data)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Layer name is required")
    existing = (
        await session.execute(select(GeoLayer).where(GeoLayer.name == name))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Layer '{name}' already exists")
    layer = GeoLayer(
        name=name,
        description=payload.description,
        color=payload.color,
        feature_count=len(data["features"]),
        data=data,
    )
    session.add(layer)
    await session.commit()
    await session.refresh(layer)
    return {
        "id": str(layer.id),
        "name": layer.name,
        "feature_count": layer.feature_count,
    }


@router.get("/layers/{layer_id}")
async def get_layer(layer_id: UUID, session: SessionDep) -> dict:
    layer = await session.get(GeoLayer, layer_id)
    if layer is None:
        raise HTTPException(status_code=404, detail="Layer not found")
    return {
        "id": str(layer.id),
        "name": layer.name,
        "description": layer.description,
        "color": layer.color,
        "feature_count": layer.feature_count,
        "created_at": iso_utc(layer.created_at),
        "data": layer.data,
    }


@router.get("/layers/{layer_id}/export")
async def export_layer(layer_id: UUID, session: SessionDep) -> Response:
    layer = await session.get(GeoLayer, layer_id)
    if layer is None:
        raise HTTPException(status_code=404, detail="Layer not found")
    filename = re.sub(r"[^A-Za-z0-9._-]+", "-", layer.name).strip("-") or "layer"
    return Response(
        content=json.dumps(layer.data, separators=(",", ":")),
        media_type="application/geo+json",
        headers={"Content-Disposition": f'attachment; filename="{filename}.geojson"'},
    )


@router.delete("/layers/{layer_id}")
async def delete_layer(layer_id: UUID, session: SessionDep) -> dict:
    layer = await session.get(GeoLayer, layer_id)
    if layer is None:
        raise HTTPException(status_code=404, detail="Layer not found")
    await session.delete(layer)
    await session.commit()
    return {"deleted": True, "id": str(layer_id)}


# ----------------------------------------------------------- live exports


def _event_feature(event: Event) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": str(event.id),
        "properties": {
            "title": event.title,
            "type": event.type,
            "severity": event.severity,
            "source_key": event.source_key,
            "occurred_at": iso_utc(event.occurred_at),
            "simulated": event.simulated,
            "confidence": event.confidence,
        },
        "geometry": {"type": "Point", "coordinates": [event.lon, event.lat]},
    }


def _camera_feature(camera: Camera) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": str(camera.id),
        "properties": {
            "name": camera.name,
            "key": camera.key,
            "status": camera.status,
            "camera_type": camera.camera_type,
            "location_name": camera.location_name,
        },
        "geometry": {"type": "Point", "coordinates": [camera.lon, camera.lat]},
    }


@router.get("/export/events")
async def export_events_geojson(
    session: SessionDep,
    since_hours: int = Query(24, ge=1, le=24 * 365),
    type: str | None = Query(None, description="Comma-separated event types"),
    severity: str | None = Query(None, description="Comma-separated severities"),
    limit: int = Query(5000, ge=1, le=20000),
    download: bool = Query(False),
) -> Response:
    """Events as a GeoJSON FeatureCollection (#54, #55)."""
    stmt = (
        select(Event)
        .where(
            Event.occurred_at >= utcnow() - timedelta(hours=since_hours),
            Event.lat.is_not(None),
            Event.lon.is_not(None),
        )
        .order_by(Event.occurred_at.desc())
        .limit(limit)
    )
    if type:
        stmt = stmt.where(Event.type.in_([t.strip() for t in type.split(",") if t.strip()]))
    if severity:
        stmt = stmt.where(Event.severity.in_([s.strip() for s in severity.split(",") if s.strip()]))
    rows = (await session.execute(stmt)).scalars().all()
    payload = {
        "type": "FeatureCollection",
        "exported_at": iso_utc(utcnow()),
        "features": [_event_feature(event) for event in rows],
    }
    headers = (
        {"Content-Disposition": f'attachment; filename="events-{since_hours}h.geojson"'}
        if download
        else None
    )
    return Response(
        content=json.dumps(payload), media_type="application/geo+json", headers=headers
    )


@router.get("/export/cameras")
async def export_cameras_geojson(
    session: SessionDep, download: bool = Query(False)
) -> Response:
    """Located cameras as a GeoJSON FeatureCollection (#55)."""
    rows = (
        await session.execute(
            select(Camera).where(Camera.lat.is_not(None), Camera.lon.is_not(None))
        )
    ).scalars().all()
    payload = {
        "type": "FeatureCollection",
        "exported_at": iso_utc(utcnow()),
        "features": [_camera_feature(camera) for camera in rows],
    }
    headers = (
        {"Content-Disposition": 'attachment; filename="cameras.geojson"'}
        if download
        else None
    )
    return Response(
        content=json.dumps(payload), media_type="application/geo+json", headers=headers
    )


# --------------------------------------------------------------- tile cache


def _tile_path(style: str, layer: str, z: int, x: int, y: int) -> Path:
    return TILE_ROOT / style / layer / str(z) / str(x) / f"{y}.png"


def _upstream_url(style: str, layer: str, z: int, x: int, y: int) -> str | None:
    template = TILE_STYLES.get(style, {}).get(layer)
    if not template:
        return None
    return template.format(z=z, x=x, y=y)


async def _fetch_upstream_tile(url: str) -> bytes | None:
    """Fetch one upstream tile. Split out for tests (monkeypatch this)."""
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            response = await client.get(url, headers={"User-Agent": "ORACULIS/0.1 (+offline tile cache)"})
        if response.status_code == 200 and response.content:
            return response.content
        logger.debug("tile upstream %s -> %s", url, response.status_code)
    except Exception as exc:  # noqa: BLE001 - tiles degrade gracefully
        logger.debug("tile fetch failed %s: %s", url, exc)
    return None


@router.get("/tiles/{style}/{layer}/{z}/{x}/{y}.png")
async def get_tile(style: str, layer: str, z: int, x: int, y: int) -> Response:
    """Disk-cached raster tile (#56). Cache-first, network on miss."""
    if style not in TILE_STYLES or layer not in ("base", "labels"):
        raise HTTPException(status_code=404, detail="Unknown tile style/layer")
    if not 0 <= z <= 18:
        raise HTTPException(status_code=404, detail="Invalid zoom")
    limit = 2**z
    if not (0 <= x < limit and 0 <= y < limit):
        raise HTTPException(status_code=404, detail="Tile out of range")

    path = _tile_path(style, layer, z, x, y)
    if path.exists():
        return Response(
            content=path.read_bytes(),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=604800"},
        )

    url = _upstream_url(style, layer, z, x, y)
    if url is None:
        raise HTTPException(status_code=404, detail="Tile layer unavailable")

    content = await _fetch_upstream_tile(url)
    if content is None:
        raise HTTPException(status_code=503, detail="Tile unavailable (offline, not cached)")

    # Atomic-ish write: concurrent requests for the same tile are harmless.
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{asyncio.get_running_loop().time():.0f}.tmp")
        tmp.write_bytes(content)
        tmp.replace(path)
    except OSError:
        logger.warning("Could not cache tile %s", path, exc_info=True)

    return Response(
        content=content,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=604800"},
    )


def _tile_cache_stats() -> dict:
    total = 0
    bytes_total = 0
    styles: dict[str, int] = {}
    if TILE_ROOT.exists():
        for path in TILE_ROOT.rglob("*.png"):
            try:
                bytes_total += path.stat().st_size
                total += 1
                styles[path.relative_to(TILE_ROOT).parts[0]] = (
                    styles.get(path.relative_to(TILE_ROOT).parts[0], 0) + 1
                )
            except OSError:
                continue
    return {
        "tiles": total,
        "size_mb": round(bytes_total / 1e6, 2),
        "styles": styles,
        "root": str(TILE_ROOT),
        "offline_ready": total > 0,
    }


@router.get("/tiles/stats")
async def tile_stats() -> dict:
    return await asyncio.to_thread(_tile_cache_stats)


@router.delete("/tiles")
async def purge_tiles() -> dict:
    def _purge() -> int:
        if not TILE_ROOT.exists():
            return 0
        removed = sum(1 for _ in TILE_ROOT.rglob("*.png"))
        shutil.rmtree(TILE_ROOT, ignore_errors=True)
        return removed

    removed = await asyncio.to_thread(_purge)
    return {"purged_tiles": removed}


@router.get("/stats")
async def geo_stats(session: SessionDep) -> dict:
    """Combined GEOINT layer/export/tile-cache status."""
    layer_count = (
        await session.execute(select(func.count()).select_from(GeoLayer))
    ).scalar_one()
    feature_count = (
        await session.execute(select(func.coalesce(func.sum(GeoLayer.feature_count), 0)))
    ).scalar_one()
    tiles = await asyncio.to_thread(_tile_cache_stats)
    return {
        "layers": layer_count,
        "layer_features": int(feature_count),
        "tile_cache": tiles,
        "max_import_features": MAX_IMPORT_FEATURES,
        "tile_styles": list(TILE_STYLES),
        "tile_url_template": "/api/v1/geo/tiles/{style}/{layer}/{z}/{x}/{y}.png",
    }
