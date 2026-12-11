"""CARS 511 map-features ingest (#Phase 7 public cams).

Endpoint: https://api-511x-{st}.carsprogram.org/cameras/map-features
GeoJSON FeatureCollection, unauthenticated, CORS-open (`*`). Feature
properties carry `name`, `route`, `cameraOwner`, `views[]` with an HLS
`url` + `videoPreviewUrl` snapshot and a `broken` flag. Stills live on
public.carsprogram.org / *.cotrip.org and refresh on the order of minutes.
"""

from __future__ import annotations

import asyncio

import httpx

from app.modules.publiccams.base import SourceSpec, _register

STATES = ("co", "mn", "ne", "ks", "in", "ia", "al", "ky", "ny", "fl", "nv", "ut")
HTTP_TIMEOUT = 45


def _normalize(feature: dict, state: str) -> dict | None:
    props = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    coords = (geometry.get("coordinates") or [None, None])[:2]
    if props.get("type") not in (None, "cameras") or props.get("public") is False:
        return None
    try:
        lat, lon = float(coords[1]), float(coords[0])
    except (TypeError, ValueError):
        return None

    views = props.get("views") or []
    best_view = next((v for v in views if not v.get("broken")), None) if views else None
    if best_view is None:
        return None

    stream_url = best_view.get("url") or ""
    still_url = best_view.get("videoPreviewUrl") or ""
    if not stream_url.startswith(("http://", "https://")) and not still_url.startswith(("http://", "https://")):
        return None

    native = f"{state}-{props.get('id')}"
    owner = props.get("cameraOwner") or "CARS 511"
    location = props.get("location") or {}
    city = location.get("cityReference") or ""
    route = props.get("route") or ""

    # lastUpdated is epoch-ms upstream — a minute resolution is plenty.
    return {
        "native_id": native,
        "title": props.get("name") or native,
        "place": " · ".join(p for p in [route, city] if p) or None,
        "lat": lat,
        "lon": lon,
        "media_kind": "hls" if stream_url.startswith(("http://", "https://")) else "snapshot",
        "still_url": still_url or None,
        "stream_url": stream_url or None,
        "refresh_s": 120,
        "attribution": owner,
        "in_service": not best_view.get("broken", False),
    }


async def fetch_cars(client: httpx.AsyncClient) -> list[dict]:
    async def one(state: str) -> list[dict]:
        response = await client.get(
            f"https://api-511x-{state}.carsprogram.org/cameras/map-features", timeout=HTTP_TIMEOUT
        )
        if response.status_code in (403, 404):
            return []  # state not on the platform or provider-denied; not an error
        response.raise_for_status()
        rows = []
        for feature in response.json().get("features") or []:
            row = _normalize(feature, state)
            if row is not None:
                rows.append(row)
        return rows

    results = await asyncio.gather(*(one(s) for s in STATES), return_exceptions=True)
    rows: list[dict] = []
    seen: set[str] = set()
    for result in results:
        if isinstance(result, Exception):
            continue
        for row in result:
            if row["native_id"] not in seen:
                seen.add(row["native_id"])
                rows.append(row)
    return rows


_register(
    SourceSpec(
        key="cars511",
        name="CARS 511 traffic cams (multi-state)",
        licence_kind="attribution",
        attribution="CARS 511 · state DOT",
        interval_s=3600,
        fetch=fetch_cars,
    )
)
