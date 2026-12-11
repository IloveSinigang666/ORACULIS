"""WSDOT highway-camera ingest — keyed (free access code).

Endpoint: HighwayCamerasREST.svc/GetCamerasAsJson?AccessCode=...
Free code from WSDOT (email registration). ~1,000+ cameras across Washington
State; ImageURL stills refresh every few minutes, some cams add VideoURL.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.modules.publiccams.base import REGISTRY, SourceSpec, _register

API_URL = "https://www.wsdot.wa.gov/traffic/api/HighwayCameras/HighwayCamerasREST.svc/GetCamerasAsJson"
ATTRIBUTION = "Washington State DOT"


def _normalize(cam: dict) -> dict | None:
    try:
        lat, lon = float(cam.get("Latitude")), float(cam.get("Longitude"))
    except (TypeError, ValueError):
        return None
    native = cam.get("CameraID")
    if native is None:
        return None
    still = cam.get("ImageURL") or None
    stream = cam.get("VideoURL") or None
    if not still and not stream:
        return None
    route = cam.get("StateRouteNumber") or ""
    region = cam.get("Region") or ""
    return {
        "native_id": str(native),
        "title": (cam.get("Title") or cam.get("Description") or f"WSDOT camera {native}")[:500],
        "place": " · ".join(p for p in [route and f"SR {route}", region] if p) or None,
        "lat": lat,
        "lon": lon,
        "media_kind": "hls" if stream else "snapshot",
        "still_url": still,
        "stream_url": stream,
        "refresh_s": 300,  # WSDOT stills refresh ~5 min
        "attribution": ATTRIBUTION,
        "in_service": True,
    }


async def fetch_wsdot(client: httpx.AsyncClient) -> list[dict]:
    if not settings.wsdot_access_code:
        raise RuntimeError("ORACULIS_WSDOT_ACCESS_CODE not configured")
    response = await client.get(
        API_URL, params={"AccessCode": settings.wsdot_access_code}, timeout=45
    )
    response.raise_for_status()
    cameras = response.json()
    if not isinstance(cameras, list):
        raise RuntimeError(f"unexpected WSDOT payload: {str(cameras)[:120]}")
    rows = []
    for cam in cameras:
        row = _normalize(cam)
        if row is not None:
            rows.append(row)
    return rows


_register(
    SourceSpec(
        key="wsdot",
        name="WSDOT highway cams (Washington)",
        licence_kind="attribution",
        attribution=ATTRIBUTION,
        interval_s=3600,
        fetch=fetch_wsdot,
        enabled=bool(settings.wsdot_access_code),
    )
)

_ = REGISTRY  # registry import kept for symmetry with other adapters
