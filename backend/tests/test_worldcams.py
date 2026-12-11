"""World camera catalog tests — quadtree sync (stubbed Windy API), track API,
and the image-poll capture adapter. No real network calls."""

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.db.session import SessionLocal
from app.main import app
from app.models.camera import Camera
from app.models.worldcam import Worldcam, WorldcamCell
from app.modules.vision.worker import _ImagePollSource, _is_image_url
from app.modules.worldcams import sync as sync_module
from app.modules.worldcams.sync import CatalogSync, _half_diag_km, _split_cell

TEST_WEBCAM_IDS = [1, 2, 3, 4, 100, 101, 102, 200, 201, 202, 203, 204, 777]


@pytest.fixture()
def _app_ctx():
    with TestClient(app):
        yield


@pytest.fixture()
def _clean_worldcams(_app_ctx):
    async def clear():
        async with SessionLocal() as session:
            await session.execute(delete(Worldcam).where(Worldcam.webcam_id.in_(TEST_WEBCAM_IDS)))
            await session.execute(delete(WorldcamCell))
            await session.execute(delete(Camera).where(Camera.key == "world-777"))
            await session.commit()

    asyncio.run(clear())
    yield
    asyncio.run(clear())


# ----------------------------------------------------------------- geometry


def test_split_cell_divides_larger_dimension() -> None:
    root = WorldcamCell(lat_min=-90, lat_max=90, lon_min=-180, lon_max=180, depth=0)
    lat_span, lon_span = sync_module._span_km(root.lat_min, root.lat_max, root.lon_min, root.lon_max)
    assert lon_span > lat_span  # globe: lon dimension is larger

    children = _split_cell(root)
    assert len(children) == 2
    assert {round(c.lon_min, 6) for c in children} == {-180.0, 0.0}
    assert all(c.depth == 1 for c in children)
    assert all(c.status == "pending" for c in children)


def test_split_cell_converges_under_radius_cap() -> None:
    cell = WorldcamCell(lat_min=-90, lat_max=90, lon_min=-180, lon_max=180, depth=0)
    depth = 0
    while _half_diag_km(cell) > sync_module.RADIUS_CAP_KM and depth < 25:
        cell = _split_cell(cell)[0]
        depth += 1
    assert _half_diag_km(cell) <= sync_module.RADIUS_CAP_KM
    for child in _split_cell(cell):
        assert _half_diag_km(child) < _half_diag_km(cell)


def test_is_image_url() -> None:
    assert _is_image_url("https://imgproxy.windy.com/_/preview/plain/current/1/original.jpg?v=2")
    assert _is_image_url("http://example.com/cam.jpg")
    assert not _is_image_url("rtsp://example.com/stream")
    assert not _is_image_url("https://example.com/live.mjpg")
    assert not _is_image_url("data/video.mp4")


# --------------------------------------------------------------------- sync


def _webcam_payload(webcam_id: int, lat: float, lon: float, view_count: int = 100) -> dict:
    return {
        "webcamId": webcam_id,
        "title": f"Cam {webcam_id}",
        "status": "active",
        "viewCount": view_count,
        "lastUpdatedOn": "2026-12-10T17:49:54.000Z",
        "images": {"current": {"thumbnail": f"https://img/t/{webcam_id}.jpg",
                               "preview": f"https://img/p/{webcam_id}.jpg"}},
        "location": {"city": "Testville", "region": "Testregion", "country": "Testland",
                     "country_code": "TL", "latitude": lat, "longitude": lon},
        "player": {"day": f"https://player/{webcam_id}/day"},
    }


class StubWindy:
    """Deterministic Windy API stub: global seed + a small regional cluster."""

    def __init__(self, global_cams: list[dict], region_cams: list[dict]):
        self.global_cams = global_cams
        self.region_cams = region_cams
        self.requests: list[dict] = []

    async def fetch_page(self, *, offset=0, lat=None, lon=None, radius=None) -> dict:
        self.requests.append({"offset": offset, "lat": lat, "lon": lon, "radius": radius})
        if lat is None:  # global seed (orderby=viewCount)
            if offset > 0:
                return {"total": len(self.global_cams), "webcams": []}
            return {"total": len(self.global_cams), "webcams": self.global_cams[offset:offset + 50]}
        matched = []
        for cam in self.region_cams:
            dlat = (cam["location"]["latitude"] - lat) * 111.32
            dlon = (cam["location"]["longitude"] - lon) * 111.32 * 0.7
            if dlat * dlat + dlon * dlon <= radius * radius:
                matched.append(cam)
        return {"total": len(matched), "webcams": matched[offset:offset + 50]}


def _run_stubbed_cycle(monkeypatch, stub: StubWindy, budget: int = 200) -> sync_module.CycleResult:
    from app.core.config import settings

    monkeypatch.setattr(settings, "windy_api_key", "test-key")
    monkeypatch.setattr(
        sync_module, "WindyClient", lambda api_key=None, transport=None: stub
    )
    sync = CatalogSync()
    return asyncio.run(sync.run_cycle(budget=budget))


@pytest.mark.usefixtures("_clean_worldcams")
def test_sync_cycle_seeds_and_sweeps(monkeypatch) -> None:
    stub = StubWindy(
        global_cams=[_webcam_payload(1, 48.85, 2.35, view_count=9000),
                     _webcam_payload(2, 35.68, 139.69, view_count=800)],
        region_cams=[_webcam_payload(3, 48.9, 2.4, view_count=500),
                     _webcam_payload(4, 48.8, 2.3, view_count=300)],
    )
    result = _run_stubbed_cycle(monkeypatch, stub)

    assert result.aborted is None, result.aborted
    assert result.requests_used >= 3  # 2 seed pages + >=1 cell query
    assert result.cams_upserted >= 4

    def verify():
        async def scenario():
            async with SessionLocal() as session:
                count = (
                    await session.execute(select(func.count()).select_from(Worldcam))
                ).scalar_one()
                assert count >= 4
                top = await session.get(Worldcam, 1)
                assert top is not None
                assert top.view_count == 9000
                assert top.player_url == "https://player/1/day"
                assert top.city == "Testville"
                # the globe has been split beyond the root cell (quadtree works)
                cells = (await session.execute(select(WorldcamCell))).scalars().all()
                assert cells, "cells persisted"
                assert all(cell.lat_min >= -90 and cell.lat_max <= 90 for cell in cells)

        asyncio.run(scenario())

    verify()


@pytest.mark.usefixtures("_clean_worldcams")
def test_sync_cycle_uses_request_budget(monkeypatch) -> None:
    stub = StubWindy(global_cams=[], region_cams=[])
    result = _run_stubbed_cycle(monkeypatch, stub, budget=25)
    assert result.requests_used <= 25
    assert result.aborted is None


# ---------------------------------------------------------------------- api


@pytest.mark.usefixtures("_clean_worldcams")
def test_worldcams_geojson_and_filters() -> None:
    with TestClient(app) as client:

        async def seed():
            async with SessionLocal() as session:
                for i, (lat, lon, status, views) in enumerate(
                    [(48.85, 2.35, "active", 500), (48.9, 2.4, "active", 300),
                     (35.68, 139.69, "inactive", 900)]
                ):
                    session.add(
                        Worldcam(
                            webcam_id=100 + i, title=f"Cam {i}",
                            city="Paris" if lat > 40 else "Tokyo",
                            country="France" if lat > 40 else "Japan",
                            lat=lat, lon=lon, status=status, view_count=views,
                            preview_url=f"https://img/{i}.jpg", player_url=f"https://player/{i}",
                        )
                    )
                await session.commit()

        asyncio.run(seed())

        response = client.get("/api/v1/worldcams", params={"live_only": "false"})
        assert response.status_code == 200
        data = response.json()
        assert data["type"] == "FeatureCollection"
        assert data["total"] == 3
        assert data["features"][0]["properties"]["v"] == 900  # view_count desc
        feature = data["features"][0]
        # List payloads are slimmed (no thumbnail/player URLs) for the 60k globe
        # and carry routing metadata (cid/src/mk) for the merged multi-source globe.
        assert set(feature["properties"]) == {"id", "cid", "src", "n", "c", "s", "v", "mk", "tr"}

        detail = client.get("/api/v1/worldcams/102").json()
        assert detail["properties"]["p"] == "https://player/2"
        assert "t" in detail["properties"]
        assert "pr" in detail["properties"]  # higher-res still for the live view

        live = client.get("/api/v1/worldcams", params={"live_only": "true"}).json()
        assert live["total"] == 2

        bbox = client.get("/api/v1/worldcams", params={"bbox": "2,48,3,49", "live_only": "false"}).json()
        assert bbox["total"] == 2

        searched = client.get("/api/v1/worldcams", params={"search": "tokyo", "live_only": "false"}).json()
        assert searched["total"] == 1

        bad_bbox = client.get("/api/v1/worldcams", params={"bbox": "not,a,bbox"})
        assert bad_bbox.status_code == 422

        stats = client.get("/api/v1/worldcams/stats").json()
        assert stats["catalog_total"] == 3
        assert stats["active_total"] == 2
        assert "sync_running" in stats


@pytest.mark.usefixtures("_clean_worldcams")
def test_worldcam_clusters_and_etag() -> None:
    with TestClient(app) as client:

        async def seed():
            async with SessionLocal() as session:
                # Three cams inside one zoom-0 cell (Paris) — two tracked=False,
                # one tracked. One far cam (Tokyo) in a different cell.
                specs = [
                    (200, "Paris A", 48.85, 2.35, "active", False),
                    (201, "Paris B", 48.86, 2.36, "active", False),
                    (202, "Paris C", 48.87, 2.37, "active", True),
                    (203, "Tokyo A", 35.68, 139.69, "active", False),
                    (204, "Offline", 48.88, 2.38, "inactive", False),
                ]
                for webcam_id, title, lat, lon, status, tracked in specs:
                    session.add(
                        Worldcam(
                            webcam_id=webcam_id, title=title, city="x", country="y",
                            lat=lat, lon=lon, status=status, view_count=10, tracked=tracked,
                        )
                    )
                await session.commit()

        asyncio.run(seed())

        data = client.get("/api/v1/worldcams/clusters", params={"zoom": 0, "live_only": "true"}).json()
        assert data["total"] == 4  # active only
        clusters = [f for f in data["features"] if "cnt" in f["properties"]]
        singles = [f for f in data["features"] if "cnt" not in f["properties"]]
        # Paris A+B aggregate (tracked Paris C excluded from aggregation);
        # Paris C and Tokyo A render as their own points.
        assert len(clusters) == 1 and clusters[0]["properties"]["cnt"] == 2
        assert clusters[0]["properties"]["lab"] == "2"
        assert {s["properties"]["n"] for s in singles} == {"Paris C", "Tokyo A"}
        assert {s["properties"]["tr"] for s in singles} == {1, 0}

        # ETag revalidation: identical request returns 304.
        first = client.get("/api/v1/worldcams", params={"live_only": "true"})
        etag = first.headers["ETag"]
        second = client.get(
            "/api/v1/worldcams", params={"live_only": "true"}, headers={"If-None-Match": etag}
        )
        assert second.status_code == 304


@pytest.mark.usefixtures("_clean_worldcams")
def test_track_untrack_worldcam() -> None:
    with TestClient(app) as client:

        async def seed():
            async with SessionLocal() as session:
                session.add(
                    Worldcam(
                        webcam_id=777, title="Trackable Cam", city="Manila", country="Philippines",
                        lat=14.6, lon=120.98, status="active", view_count=42,
                        preview_url="https://imgproxy.windy.com/_/preview/plain/current/777/original.jpg",
                        player_url="https://player/777/day",
                    )
                )
                await session.commit()

        asyncio.run(seed())

        # not tracked yet -> 404 on untrack
        assert client.delete("/api/v1/worldcams/777/track").status_code == 404

        tracked = client.post("/api/v1/worldcams/777/track")
        assert tracked.status_code == 200, tracked.text
        body = tracked.json()
        assert body["tracked"] is True
        camera = body["camera"]
        assert camera["camera_type"] == "world"
        assert camera["key"] == "world-777"
        assert camera["source"].endswith("777/original.jpg")
        assert camera["motion_enabled"] is False
        assert camera["detect_enabled"] is True
        assert camera["lat"] == 14.6

        # double-track -> 409
        assert client.post("/api/v1/worldcams/777/track").status_code == 409

        # camera row + backing source exist
        cameras = client.get("/api/v1/cameras").json()
        assert any(c["key"] == "world-777" for c in cameras)
        sources = client.get("/api/v1/sources").json()
        assert any(s["key"] == "cam:world-777" for s in sources)

        # catalog row marked tracked
        def check_flag(expected: bool):
            async def scenario():
                async with SessionLocal() as session:
                    cam = await session.get(Worldcam, 777)
                    assert cam is not None and cam.tracked is expected

            asyncio.run(scenario())

        check_flag(True)

        # untrack removes the camera + source and flips the flag
        untracked = client.delete("/api/v1/worldcams/777/track")
        assert untracked.status_code == 200
        assert untracked.json() == {"tracked": False, "webcam_id": 777}
        cameras = client.get("/api/v1/cameras").json()
        assert not any(c["key"] == "world-777" for c in cameras)
        sources = client.get("/api/v1/sources").json()
        assert not any(s["key"] == "cam:world-777" for s in sources)
        check_flag(False)


def test_track_unknown_webcam_404() -> None:
    with TestClient(app) as client:
        assert client.post("/api/v1/worldcams/99999999/track").status_code == 404


def test_sync_trigger_disabled_without_key(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "windy_api_key", "")
    with TestClient(app) as client:
        response = client.post("/api/v1/worldcams/sync")
        assert response.status_code == 409


# ---------------------------------------------------- image-poll adapter


def test_image_poll_source_reads_new_and_cached_frames() -> None:
    frame = np.full((60, 80, 3), 40, dtype=np.uint8)
    ok, jpeg = cv2.imencode(".jpg", frame)
    assert ok
    jpeg_bytes = jpeg.tobytes()

    counter = {"serves": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            counter["serves"] += 1
            if counter["serves"] % 3 == 0:  # every third fetch 404s
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg_bytes)))
            self.end_headers()
            self.wfile.write(jpeg_bytes)

        def log_message(self, *args):  # silence
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stop = threading.Event()
    try:
        source = _ImagePollSource(
            f"http://127.0.0.1:{server.server_port}/cam.jpg", poll_seconds=0.2, stop_event=stop
        )
        ok, frame = source.read()
        assert ok and frame is not None and frame.shape == (60, 80, 3)

        # unchanged image inside the liveness window -> cached frame, healthy
        ok2, frame2 = source.read()
        assert ok2 and frame2 is not None

        # sustained failures -> read failure (worker marks the camera offline)
        stop_event = threading.Event()
        dead = _ImagePollSource("http://127.0.0.1:9/cam.jpg", poll_seconds=0.05, stop_event=stop_event)
        ok3, frame3 = dead.read()
        assert not ok3 and frame3 is None
    finally:
        stop.set()
        server.shutdown()
