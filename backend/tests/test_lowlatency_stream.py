"""Low-latency world-cam stream bridge: pure-logic coverage.

Covers the MediaMTX source-scheme conversion, safe path naming and the HLS
codec guard used by GET /publiccams/{cid}/stream (Phase 8).
"""

from app.api.v1.publiccams import _CODECS_RE, _MASTER_RE
from app.modules.vision import mediamtx


def test_source_scheme_conversion() -> None:
    assert mediamtx._to_source_url("https://wzmedia.dot.ca.gov/x/playlist.m3u8") == (
        "hlss://wzmedia.dot.ca.gov/x/playlist.m3u8"
    )
    assert mediamtx._to_source_url("http://host/stream.m3u8") == "hls://host/stream.m3u8"
    # rtsp/other schemes pass through untouched
    assert mediamtx._to_source_url("rtsp://cam/stream") == "rtsp://cam/stream"


def test_public_path_sanitized() -> None:
    assert mediamtx.public_path("caltrans:d7-1069") == "wc-caltrans-d7-1069"
    # spaces / slashes / tildes collapse to dashes, capped at 80 chars
    assert mediamtx.public_path("src/a b~c") == "wc-src-a-b-c"
    assert len(mediamtx.public_path("x" * 200)) == 80 + len("wc-")


def test_webrtc_and_hls_urls() -> None:
    assert mediamtx.public_webrtc_url("caltrans:d1-1") is None  # not configured
    assert mediamtx.public_hls_url("caltrans:d1-1") is None


def test_master_playlist_variant_capture() -> None:
    text = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,CODECS=\"avc1.64001f\"\nvar/index.m3u8\n"
    match = _MASTER_RE.search(text)
    assert match is not None and match.group(1).strip() == "var/index.m3u8"
    codecs = _CODECS_RE.search(text)
    assert codecs is not None and "avc1" in codecs.group(1)


def test_on_demand_payload() -> None:
    payload = mediamtx._payload("https://host/x.m3u8")
    assert payload["source"] == "hlss://host/x.m3u8"
    assert payload["sourceOnDemand"] is True
    assert payload["sourceOnDemandCloseAfter"] == "30s"
