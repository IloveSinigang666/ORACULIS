"""Public camera catalog tests: adapters, dedupe, probing, merged globe.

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
from app.models.worldcam import Worldcam
from app.modules.publiccams import base as pc_base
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

# A windy cam parked next to the CARS camera for the cross-catalog alias test.
WINDY_TWIN = dict(webcam_id=999001, title="Aurora pole", city="Aurora", country="United States",
                  lat=39.74221, lon=-104.8258, status="active", view_count=5, tracked=False)

PNG_BYTES = b"\xff\xd8\xff" + b"x" * 512  # JPEG magic + padding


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
        if "flv.png" in str(request.url):
            return httpx.Response(200, content=PNG_BYTES, headers={"content-type": "image/png"})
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
            await session.execute(delete(Worldcam).where(Worldcam.webcam_id == WINDY_TWIN["webcam_id"]))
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


DIGITRAFFIC_STATION = {
    "type": "Feature",
    "id": "C01503",
    "geometry": {"type": "Point", "coordinates": [23.99616, 60.05374, 0.0]},
    "properties": {
        "id": "C01503",
        "name": "kt51_Inkoo",
        "collectionStatus": "GATHERING",
        "presets": [
            {"id": "C0150301", "inCollection": True},
            {"id": "C0150302", "inCollection": True},
            {"id": "C0150309", "inCollection": False},
        ],
    },
}


def test_digitraffic_normalization() -> None:
    from app.modules.publiccams.digitraffic import _normalize_station

    rows = _normalize_station(DIGITRAFFIC_STATION)
    assert len(rows) == 2  # the out-of-collection preset is skipped
    first = rows[0]
    assert first["native_id"] == "C0150301"
    assert first["still_url"] == "https://weathercam.digitraffic.fi/C0150301.jpg"
    assert first["media_kind"] == "snapshot"
    assert first["attribution"].startswith("Fintraffic")
    assert first["lat"] == pytest.approx(60.05374)


def test_keyed_sources_disabled_without_credentials(monkeypatch) -> None:
    from app.core.config import settings
    from app.modules.publiccams import get_source

    monkeypatch.setattr(settings, "tfl_app_key", "")
    monkeypatch.setattr(settings, "wsdot_access_code", "")
    monkeypatch.setattr(settings, "tdx_client_id", "")
    monkeypatch.setattr(settings, "tdx_client_secret", "")
    # Registry enabled-flags are set from settings at import time — reload specs.
    for spec_key in ("tfl", "wsdot", "tdx"):
        assert get_source(spec_key).enabled is False

    result = asyncio.run(run_source_sync("tfl"))
    assert result["ok"] is False
    assert "disabled" in result["error"]


@pytest.mark.usefixtures("_clean_publiccams")
def test_sync_dedupe_and_alias() -> None:
    async def seed_windy():
        async with SessionLocal() as session:
            session.add(Worldcam(**WINDY_TWIN))
            await session.commit()

    asyncio.run(seed_windy())

    caltrans_result = asyncio.run(run_source_sync("caltrans", transport=_caltrans_transport()))
    assert caltrans_result["ok"] and caltrans_result["stored"] == 1
    cars_result = asyncio.run(run_source_sync("cars511", transport=_cars_transport()))
    assert cars_result["ok"] and cars_result["stored"] == 1

    async def verify():
        async with SessionLocal() as session:
            rows = (await session.execute(select(PublicCamera))).scalars().all()
            # Caltrans (LA) and CARS (Denver) are distinct poles; the CARS cam
            # sits next to the Windy twin -> alias recorded, nothing hidden.
            assert len(rows) == 2
            by_source = {row.source: row for row in rows}
            cars_row = by_source["cars511"]
            assert any(a["source"] == "windy" for a in (cars_row.aliases or []))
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
        if "x.jpg" in str(request.url):
            return httpx.Response(200, content=PNG_BYTES, headers={"content-type": "image/jpeg"})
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
def test_publiccam_api_and_merged_globe() -> None:
    async def seed_windy():
        async with SessionLocal() as session:
            session.add(Worldcam(**WINDY_TWIN))
            await session.commit()

    asyncio.run(seed_windy())

    def transport(request: httpx.Request) -> httpx.Response:
        if "cctvStatusD03" in str(request.url):
            return httpx.Response(200, json={"data": [CALTRANS_RECORD]})
        return httpx.Response(404)

    asyncio.run(run_source_sync("caltrans", transport=httpx.MockTransport(transport)))

    with TestClient(app) as client:
        sources = client.get("/api/v1/publiccams/sources").json()
        assert any(s["key"] == "caltrans" and s["camera_count"] == 1 for s in sources)

        detail = client.get("/api/v1/publiccams/caltrans:d3-1069").json()
        props = detail["properties"]
        assert props["src"] == "caltrans" and props["mk"] == "hls"
        assert props["at"] == "Caltrans CCTV"

        # Merged globe: /worldcams serves the view (windy + public)
        globe = client.get("/api/v1/worldcams", params={"live_only": "false"}).json()
        srcs = {f["properties"]["src"] for f in globe["features"]}
        assert "windy" in srcs and "caltrans" in srcs
        public_feature = next(
            f for f in globe["features"] if f["properties"]["src"] == "caltrans"
        )
        assert public_feature["properties"]["cid"] == "caltrans:d3-1069"

        clusters = client.get("/api/v1/worldcams/clusters", params={"live_only": "false"}).json()
        assert "features" in clusters

        # Track the snapshot-reachable cam (hls cam -> rejected: stills only)
        blocked = client.post("/api/v1/publiccams/caltrans:d3-1069/track")
        assert blocked.status_code == 409
