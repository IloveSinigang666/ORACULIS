"""Caltrans CWWP2 CCTV ingest (#Phase 7 public cams).

District status files: https://cwwp2.dot.ca.gov/data/d{N}/cctv/cctvStatusD{NN}.json
for N = 1..12 — unauthenticated, refreshed continuously. Records carry per-
district `index` values, so canonical IDs are district-qualified (d7-1069).
Most cams ship a `static.currentImageURL` still; some also expose a real HLS
playlist on wzmedia.dot.ca.gov.
"""

from __future__ import annotations

import asyncio

import httpx

from app.modules.publiccams.base import SourceSpec, _register

BASE = "https://cwwp2.dot.ca.gov/data"
DISTRICTS = range(1, 13)
HTTP_TIMEOUT = 45


def _as_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize(record: dict, district: str) -> dict | None:
    """Map one CWWP2 record to the shared row shape (None = skip)."""
    cctv = record.get("cctv") or {}
    location = cctv.get("location") or {}
    image = cctv.get("imageData") or {}
    static = image.get("static") or {}

    lat = _as_float(location.get("latitude"))
    lon = _as_float(location.get("longitude"))
    if lat is None or lon is None or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return None
    if str(cctv.get("inService", "")).lower() != "true":
        return None

    native = f"d{int(district)}-{cctv.get('index')}"
    still_url = static.get("currentImageURL") or None
    stream_url = image.get("streamingVideoURL") or None
    if not still_url and not stream_url:
        return None

    route = location.get("route") or ""
    nearby = location.get("nearbyPlace") or location.get("county") or ""
    place = f"Route {route} · {nearby}".strip(" ·") if (route or nearby) else None

    title = (
        image.get("imageDescription")
        or location.get("locationName")
        or static.get("imageDescription")
        or native
    )

    return {
        "native_id": native,
        "title": title,
        "place": place or None,
        "lat": lat,
        "lon": lon,
        "media_kind": "hls" if stream_url else "snapshot",
        "still_url": still_url,
        "stream_url": stream_url,
        "refresh_s": 120,
        "attribution": "Caltrans CCTV",
        "in_service": True,
    }


async def fetch_caltrans(client: httpx.AsyncClient) -> list[dict]:
    """Fetch all 12 district status files concurrently, normalize, dedupe."""
    async def one(district: int) -> list[dict]:
        path = f"d{district}/cctv/cctvStatusD{district:02d}.json"
        response = await client.get(f"{BASE}/{path}", timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        records = response.json().get("data") or []
        rows = []
        for record in records:
            row = _normalize(record, str(district))
            if row is not None:
                rows.append(row)
        return rows

    results = await asyncio.gather(*(one(d) for d in DISTRICTS), return_exceptions=True)
    rows: list[dict] = []
    seen: set[str] = set()
    for result in results:
        if isinstance(result, Exception):
            continue  # one district being down must not sink the sweep
        for row in result:
            if row["native_id"] not in seen:
                seen.add(row["native_id"])
                rows.append(row)
    return rows


_register(
    SourceSpec(
        key="caltrans",
        name="Caltrans CCTV (California DOT)",
        licence_kind="attribution",
        attribution="Caltrans CCTV",
        interval_s=3600,
        fetch=fetch_caltrans,
    )
)
