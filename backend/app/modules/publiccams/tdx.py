"""Taiwan MOTC TDX road-CCTV ingest — keyed (free client credentials).

Register at https://tdx.transportdata.tw/ (TDX Basic, free), then set
ORACULIS_TDX_CLIENT_ID / ORACULIS_TDX_CLIENT_SECRET. Auth is OpenID
client-credentials against the TDXConnect realm; the CCTV dataset carries
PositionLat/PositionLon plus VideoStreamURL (HLS) per camera. ~11k cams.

The dataset path has moved between TDX releases, so the adapter probes a small
candidate list once and remembers the one that returns data.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.modules.publiccams.base import REGISTRY, SourceSpec, _register

TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
ATTRIBUTION = "MOTC Transport Data eXchange (TDX)"
CCTV_CANDIDATES = (
    "/api/basic/v2/Road/Traffic/CCTV",
    "/api/basic/v2/Motoring/Traffic/CCTV",
    "/api/basic/v2/Road/Traffic/LiveTraffic/CCTV",
)

_working_path: str | None = None


async def _get_token(client: httpx.AsyncClient) -> str:
    response = await client.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": settings.tdx_client_id,
            "client_secret": settings.tdx_client_secret,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("TDX auth succeeded but no access_token returned")
    return token


def _normalize(cam: dict) -> dict | None:
    try:
        lat, lon = float(cam.get("PositionLat")), float(cam.get("PositionLon"))
    except (TypeError, ValueError):
        return None
    native = cam.get("CCTVId")
    if not native:
        return None
    stream = cam.get("VideoStreamURL") or None
    still = cam.get("SnapshotURL") or None
    if not stream and not still:
        return None
    section = (cam.get("RoadSection") or {}).get("Name") or ""
    location = cam.get("LocationDesc") or ""
    title = cam.get("Name") or location or native
    return {
        "native_id": str(native),
        "title": str(title)[:500],
        "place": " · ".join(p for p in [section, location] if p) or None,
        "lat": lat,
        "lon": lon,
        "media_kind": "hls" if stream else "snapshot",
        "still_url": still,
        "stream_url": stream,
        "refresh_s": 120,
        "attribution": ATTRIBUTION,
        "in_service": True,
    }


async def fetch_tdx(client: httpx.AsyncClient) -> list[dict]:
    global _working_path
    if not (settings.tdx_client_id and settings.tdx_client_secret):
        raise RuntimeError("ORACULIS_TDX_CLIENT_ID / ORACULIS_TDX_CLIENT_SECRET not configured")
    token = await _get_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    candidates = [_working_path] if _working_path else list(CCTV_CANDIDATES)
    last_status = "no candidate path returned data"
    for path in candidates:
        if not path:
            continue
        response = await client.get(
            f"https://tdx.transportdata.tw{path}", headers=headers, timeout=45,
            params={"$top": "10000", "$format": "JSON"},
        )
        if response.status_code != 200:
            last_status = f"HTTP {response.status_code} on {path}"
            continue
        payload = response.json()
        cams = payload.get("CCTVs") if isinstance(payload, dict) else payload
        if not cams:
            last_status = f"empty payload on {path}"
            continue
        _working_path = path
        rows = []
        for cam in cams:
            row = _normalize(cam)
            if row is not None:
                rows.append(row)
        return rows
    raise RuntimeError(f"TDX CCTV discovery failed: {last_status}")


_register(
    SourceSpec(
        key="tdx",
        name="Taiwan MOTC TDX road CCTV",
        licence_kind="attribution",
        attribution=ATTRIBUTION,
        interval_s=7200,
        fetch=fetch_tdx,
        enabled=bool(settings.tdx_client_id and settings.tdx_client_secret),
    )
)

_ = REGISTRY
