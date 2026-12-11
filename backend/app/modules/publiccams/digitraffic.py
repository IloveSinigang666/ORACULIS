"""Fintraffic (Digitraffic) weather-cam ingest — open data, CC BY 4.0.

Stations: https://tie.digitraffic.fi/api/weathercam/v1/stations (GeoJSON,
~810 stations × several presets each). Each preset is one camera with a
public still: https://weathercam.digitraffic.fi/{preset_id}.jpg
License: CC BY 4.0 (attribution kept on the row and shown in the UI).
"""

from __future__ import annotations

import httpx

from app.modules.publiccams.base import SourceSpec, _register

STATIONS_URL = "https://tie.digitraffic.fi/api/weathercam/v1/stations"
IMAGE_BASE = "https://weathercam.digitraffic.fi"
ATTRIBUTION = "Fintraffic (CC BY 4.0)"


def _normalize_station(feature: dict) -> list[dict]:
    props = feature.get("properties") or {}
    if props.get("collectionStatus") != "GATHERING":
        return []
    geometry = feature.get("geometry") or {}
    coords = (geometry.get("coordinates") or [None, None])[:2]
    try:
        lat, lon = float(coords[1]), float(coords[0])
    except (TypeError, ValueError):
        return []

    station_id = props.get("id") or ""
    station_name = props.get("name") or station_id
    rows: list[dict] = []
    for index, preset in enumerate(props.get("presets") or [], start=1):
        if not preset.get("inCollection", True):
            continue
        preset_id = preset.get("id")
        if not preset_id:
            continue
        label = preset.get("presentationName") or preset.get("name") or f"view {index}"
        rows.append(
            {
                "native_id": preset_id,
                "title": f"{station_name} · {label}"[:500],
                "place": station_name,
                "lat": lat,
                "lon": lon,
                "media_kind": "snapshot",
                "still_url": f"{IMAGE_BASE}/{preset_id}.jpg",
                "stream_url": None,
                "refresh_s": 120,
                "attribution": ATTRIBUTION,
                "in_service": True,
            }
        )
    return rows


async def fetch_digitraffic(client: httpx.AsyncClient) -> list[dict]:
    response = await client.get(STATIONS_URL, timeout=45)
    response.raise_for_status()
    rows: list[dict] = []
    for feature in response.json().get("features") or []:
        rows.extend(_normalize_station(feature))
    return rows


_register(
    SourceSpec(
        key="digitraffic",
        name="Fintraffic weather cams (Finland)",
        licence_kind="attribution",
        attribution=ATTRIBUTION,
        interval_s=3600,
        fetch=fetch_digitraffic,
    )
)
