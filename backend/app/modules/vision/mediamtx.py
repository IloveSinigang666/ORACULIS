"""MediaMTX integration (ADR-004/007): dynamic RTSP path registration.

When ORACULIS_MEDIAMTX_API_URL is configured, rtsp-type cameras are registered
as MediaMTX paths (pull sources, on-demand) at create/update, and removed at
delete. MediaMTX then provides restreaming, WebRTC (WHEP) and HLS.

Uses the v1.x config API:
  POST /v3/config/paths/add/{name}   POST /v3/config/paths/edit/{name}
  POST /v3/config/paths/remove/{name}  GET /v3/config/paths/get/{name}

All calls are best-effort: MediaMTX being down never blocks camera management.
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.models.camera import Camera

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return bool(settings.mediamtx_api_url)


def webrtc_url(camera: Camera) -> str | None:
    if not settings.mediamtx_public_url or camera.camera_type != "rtsp" or not camera.mediamtx_path:
        return None
    return f"{settings.mediamtx_public_url.rstrip('/')}/{camera.mediamtx_path}/whep"


def _payload(camera: Camera) -> dict:
    return {
        "source": camera.source,
        "sourceOnDemand": True,  # start pulling only when someone watches
        "sourceOnDemandStartTimeout": "10s",
        "sourceOnDemandCloseAfter": "10s",
    }


async def register_path(camera: Camera) -> None:
    """Register/update the MediaMTX path for an rtsp camera (idempotent)."""
    if not enabled() or camera.camera_type != "rtsp":
        return
    path = camera.mediamtx_path or camera.key
    base = settings.mediamtx_api_url.rstrip("/")
    existing = None
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            probe = await client.get(f"{base}/v3/config/paths/get/{path}")
            existing = probe.status_code == 200
            route = "edit" if existing else "add"
            response = await client.post(
                f"{base}/v3/config/paths/{route}/{path}", json=_payload(camera)
            )
            if response.status_code < 300 and response.json().get("status") == "ok":
                logger.info("mediamtx: path '%s' %s", path, route)
            else:
                logger.warning("mediamtx: path '%s' %s failed: %s", path, route, response.text[:200])
    except Exception:  # noqa: BLE001
        logger.exception("mediamtx: could not reach API at %s", settings.mediamtx_api_url)


async def delete_path(camera: Camera) -> None:
    if not enabled() or camera.camera_type != "rtsp":
        return
    path = camera.mediamtx_path or camera.key
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.delete(
                f"{settings.mediamtx_api_url.rstrip('/')}/v3/config/paths/delete/{path}"
            )
            if response.status_code < 300:
                logger.info("mediamtx: path '%s' removed", path)
    except Exception:  # noqa: BLE001
        logger.exception("mediamtx: could not remove path '%s'", path)
