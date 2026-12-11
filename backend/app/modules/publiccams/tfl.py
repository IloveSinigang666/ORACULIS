"""TfL JamCams ingest — keyed (free app key).

Endpoint: https://api.tfl.gov.uk/Place/Type/JamCam?app_key=KEY
Anonymous access is now refused (403), so this source stays disabled until
ORACULIS_TFL_APP_KEY is set. ~900 roadside cameras across London; each place
carries `children` (usually one) with imageUrl / movieUrl additional properties.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.modules.publiccams.base import REGISTRY, SourceSpec, _register

JAMCAM_URL = "https://api.tfl.gov.uk/Place/Type/JamCam"
ATTRIBUTION = "TfL JamCams"


def _prop(children_props: list[dict], key: str) -> str | None:
    for prop in children_props or []:
        if prop.get("key") == key:
            return prop.get("value")
    return None


def _normalize_place(place: dict) -> list[dict]:
    try:
        lat, lon = float(place.get("lat")), float(place.get("lon"))
    except (TypeError, ValueError):
        return []
    rows: list[dict] = []
    children = place.get("children") or [place]  # some places are flat
    for child in children:
        child_props = child.get("additionalProperties") or []
        still = _prop(child_props, "imageUrl")
        movie = _prop(child_props, "movieUrl")
        if not still and not movie:
            continue
        native = (child.get("id") or place.get("id") or "").replace("JamCams_", "")
        rows.append(
            {
                "native_id": native,
                "title": (child.get("commonName") or place.get("commonName") or native)[:500],
                "place": place.get("commonName"),
                "lat": lat,
                "lon": lon,
                "media_kind": "snapshot",
                "still_url": still,
                "stream_url": None,  # mp4 movies are not HLS; stills are the live view
                "refresh_s": 180,
                "attribution": ATTRIBUTION,
                "in_service": True,
            }
        )
    return rows


async def fetch_tfl(client: httpx.AsyncClient) -> list[dict]:
    if not settings.tfl_app_key:
        raise RuntimeError("ORACULIS_TFL_APP_KEY not configured")
    response = await client.get(JAMCAM_URL, params={"app_key": settings.tfl_app_key}, timeout=45)
    response.raise_for_status()
    places = response.json()
    if not isinstance(places, list):
        raise RuntimeError(f"unexpected JamCam payload: {str(places)[:120]}")
    rows: list[dict] = []
    for place in places:
        rows.extend(_normalize_place(place))
    return rows


_register(
    SourceSpec(
        key="tfl",
        name="TfL JamCams (London)",
        licence_kind="attribution",
        attribution=ATTRIBUTION,
        interval_s=3600,
        fetch=fetch_tfl,
        # Enabled only once a free app key is configured.
        enabled=bool(settings.tfl_app_key),
    )
)
