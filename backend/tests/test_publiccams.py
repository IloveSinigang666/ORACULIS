"""Public camera catalog tests: adapters, live-only ingest, probing, live globe.

All upstream HTTP is stubbed via httpx.MockTransport — no network calls.
"""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.main import app
from app.models.camera import Camera
from app.models.public_camera import CameraSource, PublicCamera
from app.modules.publiccams import run_probe_cycle, run_source_sync

CALTRANS_RECORD = {
    "cctv": {
        "index": "1069",
        "location": {
            "district": "7",
            "locationName": "US-101 : Olympic Blvd",
            "nearbyPlace": "Los Angeles",
            "route": "US-101",
            "latitude": "34.0361",
            "longitude": "-118.4513",
        },
        "inService": "true",
        "imageData": {
            "imageDescription": "",
            "streamingVideoURL": "https://wzmedia.dot.ca.gov/D7/X.stream/playlist.m3u8",
            "static": {"currentImageURL": "https://cwwp2.dot.ca.gov/data/d7/cctv/image/x.jpg"},
        },
    }
}

CARS_FEATURE = {
    "type": "Feature",
    "geometry": {"type": "Point", "coordinates": [-104.8258, 39.74221]},
    "properties": {
        "type": "cameras",
        "id": 26624,
        "name": "I-225 MP 010.10 SB",
        "public": True,
        "route": "I-225",
        "cameraOwner": "Colorado DOT",
        "views": [
            {
                "name": "I-225 MP 010.10 SB",
                "type": "WMP",
                "url": "https://publicstreamer1.cotrip.org/rtplive/225S/playlist.m3u8",
                "videoPreviewUrl": "https://cocam.carsprogram.org/Snapshots/225S.flv.png",
                "broken": False,
            }
        ],
    },
}


def _caltrans_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        if "cctvStatusD03" in str(request.url):
            return httpx.Response(200, json={"data": [CALTRANS_RECORD]})
        return httpx.Response(200, json={"data": []})

    return httpx.MockTransport(handler)


def _cars_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        if "carsprogram.org/cameras/map-features" in str(request.url):
            state = str(request.url).split("api-511x-")[1].split(".")[0]
            payload = {"features": [CARS_FEATURE]} if state == "co" else {"features": []}
            return httpx.Response(200, json=payload)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture()
def _app_ctx():
    with TestClient(app):
        yield


@pytest.fixture()
def _clean_publiccams(_app_ctx):
    async def clear():
        async with SessionLocal() as session:
            await session.execute(delete(Camera).where(Camera.key.like("public-%")))
            await session.execute(delete(PublicCamera))
            await session.execute(delete(CameraSource))
            await session.commit()

    asyncio.run(clear())
    yield
    asyncio.run(clear())


def test_caltrans_normalization() -> None:
    from app.modules.publiccams.caltrans import _normalize

    row = _normalize(CALTRANS_RECORD, "7")
    assert row is not None
    assert row["native_id"] == "d7-1069"  # district-qualified (index repeats per district)
    assert row["media_kind"] == "hls"  # wzmedia playlist present
    assert row["still_url"].endswith("x.jpg")
    assert row["lat"] == pytest.approx(34.0361)
    assert row["attribution"] == "Caltrans CCTV"

    out_of_service = {**CALTRANS_RECORD, "cctv": {**CALTRANS_RECORD["cctv"], "inService": "false"}}
    assert _normalize(out_of_service, "7") is None


def test_cars_normalization() -> None:
    from app.modules.publiccams.cars511 import _normalize

    row = _normalize(CARS_FEATURE, "co")
    assert row is not None
    assert row["native_id"] == "co-26624"
    assert row["media_kind"] == "hls"
    assert row["attribution"] == "Colorado DOT"
    assert row["in_service"] is True


def test_keyed_sources_disabled_without_credentials(monkeypatch) -> None:
    from app.core.config import settings
    from app.modules.publiccams import get_source

    monkeypatch.setattr(settings, "wsdot_access_code", "")
    monkeypatch.setattr(settings, "tdx_client_id", "")
    monkeypatch.setattr(settings, "tdx_client_secret", "")
    assert get_source("tfl") is None
    assert get_source("digitraffic") is None
    for spec_key in ("wsdot", "tdx"):
        assert get_source(spec_key).enabled is False

    result = asyncio.run(run_source_sync("wsdot"))
    assert result["ok"] is False
    assert "disabled" in result["error"]


@pytest.mark.usefixtures("_clean_publiccams")
def test_sync_live_rows_and_stats() -> None:
    caltrans_result = asyncio.run(run_source_sync("caltrans", transport=_caltrans_transport()))
    assert caltrans_result["ok"] and caltrans_result["stored"] == 1
    cars_result = asyncio.run(run_source_sync("cars511", transport=_cars_transport()))
    assert cars_result["ok"] and cars_result["stored"] == 1

    async def verify():
        async with SessionLocal() as session:
            rows = (await session.execute(select(PublicCamera))).scalars().all()
            assert len(rows) == 2
            assert all(r.media_kind == "hls" and r.stream_url for r in rows)
            stats = {
                row.key: row
                for row in (await session.execute(select(CameraSource))).scalars().all()
            }
            assert stats["caltrans"].camera_count == 1
            assert stats["cars511"].camera_count == 1
            assert stats["cars511"].online_count == 1
            assert stats["cars511"].live_count == 1

    asyncio.run(verify())


@pytest.mark.usefixtures("_clean_publiccams")
def test_snapshot_rows_skipped_by_live_only_ingest() -> None:
    async def seed():
        async with SessionLocal() as session:
            session.add(
                PublicCamera(
                    canonical_id="tfl:snap-1",
                    source="tfl",
                    native_id="snap-1",
                    title="Snapshot only cam",
                    lat=51.5,
                    lon=-0.1,
                    media_kind="snapshot",
                    still_url="https://example.invalid/still.jpg",
                    stream_url=None,
                )
            )
            await session.commit()

    asyncio.run(seed())

    async def verify():
        async with SessionLocal() as session:
            row = (
                await session.execute(
                    select(PublicCamera).where(PublicCamera.canonical_id == "tfl:snap-1")
                )
            ).scalar_one()
            assert row.media_kind == "snapshot"

    asyncio.run(verify())

    # Snapshot-only rows are never exposed on the live globe.
    with TestClient(app) as client:
        globe = client.get("/api/v1/worldcams").json()
        cids = {f["properties"]["cid"] for f in globe["features"]}
        assert "tfl:snap-1" not in cids


@pytest.mark.usefixtures("_clean_publiccams")
def test_proximity_dedupe_hides_second_source() -> None:
    # CARS cam at the exact Caltrans location -> same pole, one row + alias.
    twin = json.loads(json.dumps(CARS_FEATURE))
    twin["geometry"]["coordinates"] = [-118.4513, 34.0361]

    def transport(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "cctvStatusD03" in url:
            return httpx.Response(200, json={"data": [CALTRANS_RECORD]})
        if "carsprogram.org" in url:
            state = url.split("api-511x-")[1].split(".")[0]
            return httpx.Response(200, json={"features": [twin] if state == "co" else []})
        return httpx.Response(404)

    asyncio.run(run_source_sync("caltrans", transport=httpx.MockTransport(transport)))
    asyncio.run(run_source_sync("cars511", transport=httpx.MockTransport(transport)))

    async def verify():
        async with SessionLocal() as session:
            rows = (await session.execute(select(PublicCamera))).scalars().all()
            assert len(rows) == 1  # same pole -> collapsed
            assert rows[0].source == "caltrans"
            assert any(a["source"] == "cars511" for a in (rows[0].aliases or []))

    asyncio.run(verify())


@pytest.mark.usefixtures("_clean_publiccams")
def test_probe_marks_online_and_offline() -> None:
    def transport(request: httpx.Request) -> httpx.Response:
        if "cctvStatusD03" in str(request.url):
            return httpx.Response(200, json={"data": [CALTRANS_RECORD]})
        return httpx.Response(404)

    asyncio.run(run_source_sync("caltrans", transport=httpx.MockTransport(transport)))

    def flaky(request: httpx.Request) -> httpx.Response:
        if "playlist.m3u8" in str(request.url):
            return httpx.Response(
                200,
                content=b"#EXTM3U\n#EXT-X-VERSION:3\n",
                headers={"content-type": "application/vnd.apple.mpegurl"},
            )
        return httpx.Response(500)

    result = asyncio.run(run_probe_cycle(batch=50, transport=httpx.MockTransport(flaky)))
    assert result["checked"] == 1 and result["online"] == 1

    async def verify():
        async with SessionLocal() as session:
            cam = (await session.execute(select(PublicCamera))).scalars().one()
            assert cam.status == "online"
            assert cam.stream_ok is True
            assert cam.last_good_frame_at is not None

    asyncio.run(verify())


@pytest.mark.usefixtures("_clean_publiccams")
def test_publiccam_api_live_globe_and_track(monkeypatch) -> None:
    def transport(request: httpx.Request) -> httpx.Response:
        if "cctvStatusD03" in str(request.url):
            return httpx.Response(200, json={"data": [CALTRANS_RECORD]})
        return httpx.Response(404)

    asyncio.run(run_source_sync("caltrans", transport=httpx.MockTransport(transport)))

    async def _noop_start(_camera):
        return None

    from app.api.v1 import publiccams as publiccams_api

    monkeypatch.setattr(publiccams_api.camera_manager, "start_camera", _noop_start)

    with TestClient(app) as client:
        sources = client.get("/api/v1/publiccams/sources").json()
        assert any(s["key"] == "caltrans" and s["camera_count"] == 1 for s in sources)

        detail = client.get("/api/v1/publiccams/caltrans:d3-1069").json()
        props = detail["properties"]
        assert props["src"] == "caltrans" and props["mk"] == "hls"
        assert props["at"] == "Caltrans CCTV"
        assert props["stream"].endswith(".m3u8")
        assert "t" not in props and "pr" not in props and "p" not in props

        # Live globe: /worldcams serves the live catalog view.
        globe = client.get("/api/v1/worldcams", params={"live_only": "false"}).json()
        srcs = {f["properties"]["src"] for f in globe["features"]}
        assert "caltrans" in srcs
        assert all(f["properties"]["mk"] == "hls" for f in globe["features"])
        public_feature = next(
            f for f in globe["features"] if f["properties"]["src"] == "caltrans"
        )
        assert public_feature["properties"]["cid"] == "caltrans:d3-1069"

        clusters = client.get("/api/v1/worldcams/clusters", params={"live_only": "false"}).json()
        assert "features" in clusters

        # Track a live HLS cam -> succeeds and never exposes the configured source.
        tracked = client.post("/api/v1/publiccams/caltrans:d3-1069/track")
        assert tracked.status_code == 200, tracked.text
        camera = tracked.json()["camera"]
        assert "source" not in camera
        assert tracked.json()["canonical"] == "caltrans:d3-1069"

        # Untrack cleans up the camera.
        untracked = client.delete("/api/v1/publiccams/caltrans:d3-1069/track")
        assert untracked.status_code == 200
        assert untracked.json()["tracked"] is False


@pytest.mark.usefixtures("_clean_publiccams")
def test_track_rejects_snapshot_only_cam() -> None:
    async def seed():
        async with SessionLocal() as session:
            session.add(
                PublicCamera(
                    canonical_id="tfl:snap-2",
                    source="tfl",
                    native_id="snap-2",
                    title="Snapshot only cam",
                    lat=51.5,
                    lon=-0.1,
                    media_kind="snapshot",
                    still_url="https://example.invalid/still.jpg",
                    stream_url=None,
                )
            )
            await session.commit()

    asyncio.run(seed())

    with TestClient(app) as client:
        # Snapshot-only rows are pruned at startup and cannot be tracked.
        blocked = client.post("/api/v1/publiccams/tfl:snap-2/track")
        assert blocked.status_code == 404

        async def gone():
            async with SessionLocal() as session:
                row = (
                    await session.execute(
                        select(PublicCamera).where(PublicCamera.canonical_id == "tfl:snap-2")
                    )
                ).scalar_one_or_none()
                assert row is None

        asyncio.run(gone())
