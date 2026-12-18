"""MediaMTX integration (ADR-004/007): dynamic path registration.

When ORACULIS_MEDIAMTX_API_URL is configured, rtsp- and world-type cameras are
registered as MediaMTX paths (pull sources, on-demand) at create/update, and
removed at delete. MediaMTX then provides restreaming, WebRTC (WHEP) and
Low-Latency HLS.

World cams (public HLS streams) additionally get viewer-only on-demand paths
(``wc-*``) registered lazily when someone opens a stream — MediaMTX pulls the
agency HLS *only while a reader is connected* and serves it as sub-second
WebRTC / ~1-2s LL-HLS.

Uses the v1.x config API:
  POST /v3/config/paths/add/{name}   POST /v3/config/paths/edit/{name}
  POST /v3/config/paths/remove/{name}  GET /v3/config/paths/get/{name}

All calls are best-effort: MediaMTX being down never blocks camera management.
"""

from __future__ import annotations

import logging
import re

import httpx

from app.core.config import settings
from app.models.camera import Camera

logger = logging.getLogger(__name__)

# MediaMTX path names: no spaces; keep it conservative for URL paths.
_SAFE_PATH = re.compile(r"[^a-zA-Z0-9_-]+")
WC_PATH_PREFIX = "wc-"


def enabled() -> bool:
    return bool(settings.mediamtx_api_url)


def _hls_public_base() -> str:
    """Base URL for MediaMTX HLS egress (:8888), derived when unset."""
    if settings.mediamtx_hls_public_url:
        return settings.mediamtx_hls_public_url.rstrip("/")
    base = settings.mediamtx_public_url.rstrip("/")
    if base.endswith(":8889"):
        return base[: -len(":8889")] + ":8888"
    return base


def _to_source_url(stream_url: str) -> str:
    """MediaMTX source scheme for a stream URL (HLS needs hls://hlss://)."""
    if stream_url.startswith("https://"):
        return "hlss://" + stream_url[len("https://") :]
    if stream_url.startswith("http://"):
        return "hls://" + stream_url[len("http://") :]
    return stream_url


def sanitize_path(raw: str) -> str:
    return _SAFE_PATH.sub("-", raw).strip("-")[:80]


def webrtc_url(camera: Camera) -> str | None:
    if not settings.mediamtx_public_url or camera.camera_type not in ("rtsp", "world"):
        return None
    path = camera.mediamtx_path or camera.key
    if not path:
        return None
    return f"{settings.mediamtx_public_url.rstrip('/')}/{path}/whep"


def hls_url(camera: Camera) -> str | None:
    """Low-Latency HLS egress for a registered camera path."""
    path = camera.mediamtx_path or camera.key
    if not path:
        return None
    return f"{_hls_public_base()}/{path}/index.m3u8"


def public_path(canonical_id: str) -> str:
    return WC_PATH_PREFIX + sanitize_path(canonical_id)


def public_webrtc_url(canonical_id: str) -> str | None:
    if not settings.mediamtx_public_url:
        return None
    return f"{settings.mediamtx_public_url.rstrip('/')}/{public_path(canonical_id)}/whep"


def public_hls_url(canonical_id: str) -> str | None:
    if not _hls_public_base():
        return None
    return f"{_hls_public_base()}/{public_path(canonical_id)}/index.m3u8"


def _payload(source: str) -> dict:
    return {
        "source": _to_source_url(source),
        "sourceOnDemand": True,  # start pulling only when someone watches
        "sourceOnDemandStartTimeout": "10s",
        "sourceOnDemandCloseAfter": "30s",
    }


async def _upsert_path(path: str, source: str) -> bool:
    """Idempotently add/edit a pull path. Returns True when the path is set."""
    base = settings.mediamtx_api_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            probe = await client.get(f"{base}/v3/config/paths/get/{path}")
            route = "edit" if probe.status_code == 200 else "add"
            response = await client.post(
                f"{base}/v3/config/paths/{route}/{path}", json=_payload(source)
            )
            if response.status_code < 300 and response.json().get("status") == "ok":
                logger.info("mediamtx: path '%s' %s", path, route)
                return True
            logger.warning("mediamtx: path '%s' %s failed: %s", path, route, response.text[:200])
    except Exception:  # noqa: BLE001
        logger.exception("mediamtx: could not reach API at %s", settings.mediamtx_api_url)
    return False


async def _drop_path(path: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.delete(
                f"{settings.mediamtx_api_url.rstrip('/')}/v3/config/paths/delete/{path}"
            )
            if response.status_code < 300:
                logger.info("mediamtx: path '%s' removed", path)
    except Exception:  # noqa: BLE001
        logger.exception("mediamtx: could not remove path '%s'", path)


def _payload_source(camera: Camera) -> str | None:
    """Source URL for a camera row (world cams keep their HLS URL)."""
    return camera.source


async def register_path(camera: Camera) -> None:
    """Register/update the MediaMTX path for an rtsp/world camera (idempotent)."""
    if not enabled() or camera.camera_type not in ("rtsp", "world"):
        return
    path = camera.mediamtx_path or camera.key
    source = _payload_source(camera)
    if not path or not source:
        return
    await _upsert_path(path, source)


async def delete_path(camera: Camera) -> None:
    if not enabled() or camera.camera_type not in ("rtsp", "world"):
        return
    path = camera.mediamtx_path or camera.key
    if not path:
        return
    await _drop_path(path)


async def register_public_path(canonical_id: str, stream_url: str) -> bool:
    """Register an on-demand viewer path for a (possibly untracked) public cam."""
    if not enabled() or not stream_url:
        return False
    return await _upsert_path(public_path(canonical_id), stream_url)


async def delete_public_path(canonical_id: str) -> None:
    if not enabled():
        return
    await _drop_path(public_path(canonical_id))
