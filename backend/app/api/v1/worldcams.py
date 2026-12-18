"""World camera globe API — live public HLS catalog (read-only).

The globe reads the `camera_catalog` VIEW = live public agency cameras only.

- `GET  /worldcams`            — GeoJSON points (paginated)
- `GET  /worldcams/clusters`   — server-side aggregated clusters (~45 px spacing)
- `GET  /worldcams/stats`      — live catalog counts

Details/tracking live under /publiccams/*; features carry `src` + `cid` so the
frontend routes to the right detail endpoint.
"""

import math
import re
from typing import Any

import orjson
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import Integer, cast, func, select

from app.api.deps import SessionDep
from app.models.catalog_view import CameraCatalogRow, camera_catalog
from app.models.public_camera import PublicCamera

router = APIRouter(prefix="/worldcams", tags=["worldcams"])


def _view_feature(row: CameraCatalogRow) -> dict[str, Any]:
    """Slim GeoJSON feature from one merged catalog row (no ORM hydration)."""
    properties: dict[str, Any] = {
        "id": None,
        "cid": row.canonical,
        "src": row.src,
        "n": row.title,
        "c": row.place or "",
        "s": row.status,
        "v": int(row.views or 0),
        "mk": "hls",
        "tr": int(row.tracked or 0),
    }
    if row.attribution:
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
    """Shared WHERE conditions over the live catalog view."""
    conditions: list[Any] = [
        camera_catalog.c.lat.is_not(None),
        camera_catalog.c.lon.is_not(None),
        camera_catalog.c.media == "hls",
    ]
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
    tracked_only: bool = False,
    sources: str | None = Query(None, description="comma-separated src filter, e.g. caltrans,cars511"),
    limit: int = Query(8000, ge=1, le=30000),
    offset: int = Query(0, ge=0),
) -> Response:
    """Live catalog points for the globe cluster layer (popularity order)."""
    conditions, _ = _catalog_filters(bbox=bbox, search=search, live_only=live_only, sources=sources)
    if tracked_only:
        conditions.append(camera_catalog.c.tracked == 1)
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
    """Server-side cluster aggregation for the globe (~45 px bubble spacing)."""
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


@router.get("/nearest")
async def nearest_worldcams(
    session: SessionDep,
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    limit: int = Query(6, ge=1, le=24),
    radius_km: float = Query(400, gt=0, le=2000),
) -> Response:
    """Live cams nearest to a point (event↔cam correlation).

    SQL has no haversine; a bbox pre-filter bounds the candidate set and the
    final ranking happens in Python — cheap at every realistic scale.
    """
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * max(0.05, math.cos(math.radians(lat))))
    bbox = f"{lon - dlon:.3f},{lat - dlat:.3f},{lon + dlon:.3f},{lat + dlat:.3f}"
    conditions, _ = _catalog_filters(bbox=bbox, search=None, live_only=True)

    rows = (
        await session.execute(
            select(camera_catalog)
            .where(*conditions)
            .order_by(camera_catalog.c.views.desc())
            .limit(400)
        )
    ).all()

    def _dist(row: CameraCatalogRow) -> float:
        phi1, phi2 = math.radians(lat), math.radians(row.lat)
        dphi = phi2 - phi1
        dlmb = math.radians(row.lon - lon)
        a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
        return 2 * 6_371.0 * math.asin(min(1.0, math.sqrt(a)))

    ranked = sorted(rows, key=_dist)[:limit]
    features = []
    for row in ranked:
        feature = _view_feature(row)
        feature["properties"]["dist_km"] = round(_dist(row), 1)
        features.append(feature)
    return _json_response({"total": len(features), "type": "FeatureCollection", "features": features})


@router.get("/stats")
async def worldcams_stats(session: SessionDep) -> dict:
    base = select(func.count()).select_from(PublicCamera).where(
        PublicCamera.media_kind == "hls", PublicCamera.stream_url.is_not(None)
    )
    catalog_total = (await session.execute(base)).scalar_one()
    active_total = (
        await session.execute(
            base.where(PublicCamera.status == "online")
        )
    ).scalar_one()
    tracked_total = (
        await session.execute(base.where(PublicCamera.tracked.is_(True)))
    ).scalar_one()
    return {
        "catalog_total": catalog_total,
        "active_total": active_total,
        "tracked_total": tracked_total,
    }
