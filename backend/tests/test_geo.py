"""GEOINT tests: GeoJSON layer import/export (#54, #55) and the offline
raster tile cache (#56). Upstream tile fetches are stubbed — no network."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.api.v1 import geo as geo_module
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.main import app
from app.models.event import Event
from app.models.geo import GeoLayer

SOURCE = "test-geo"
LAYER_NAMES = ["test-paris", "test-empty", "test-reimport"]


@pytest.fixture()
def _app_ctx():
    with TestClient(app):
        yield


@pytest.fixture()
def _clean(_app_ctx):
    async def clear():
        async with SessionLocal() as session:
            await session.execute(delete(Event).where(Event.source_key == SOURCE))
            await session.execute(delete(GeoLayer).where(GeoLayer.name.in_(LAYER_NAMES)))
            await session.commit()

    asyncio.run(clear())
    yield
    asyncio.run(clear())


def _collection(name: str = "poi") -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": name},
                "geometry": {"type": "Point", "coordinates": [2.35, 48.85]},
            },
            {
                "type": "Feature",
                "properties": {"name": "ring"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[2.3, 48.8], [2.4, 48.8], [2.4, 48.9], [2.3, 48.8]]],
                },
            },
        ],
    }


@pytest.mark.usefixtures("_clean")
def test_layer_import_export_and_validation() -> None:
    with TestClient(app) as client:
        bad = client.post(
            "/api/v1/geo/layers",
            json={"name": "test-paris", "data": {"type": "Feature"}},
        )
        assert bad.status_code == 422

        unsupported = client.post(
            "/api/v1/geo/layers",
            json={
                "name": "test-paris",
                "data": {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {},
                            "geometry": {"type": "Circle", "coordinates": [0, 0]},
                        }
                    ],
                },
            },
        )
        assert unsupported.status_code == 422

        created = client.post(
            "/api/v1/geo/layers",
            json={"name": "test-paris", "data": _collection()},
        )
        assert created.status_code == 201, created.text
        layer_id = created.json()["id"]
        assert created.json()["feature_count"] == 2

        duplicate = client.post(
            "/api/v1/geo/layers",
            json={"name": "test-paris", "data": _collection()},
        )
        assert duplicate.status_code == 409

        listed = client.get("/api/v1/geo/layers").json()
        assert any(layer["name"] == "test-paris" and "data" not in layer for layer in listed)

        with_data = client.get("/api/v1/geo/layers", params={"include_data": "true"}).json()
        match = next(layer for layer in with_data if layer["name"] == "test-paris")
        assert match["data"]["type"] == "FeatureCollection"
        assert len(match["data"]["features"]) == 2

        exported = client.get(f"/api/v1/geo/layers/{layer_id}/export")
        assert exported.status_code == 200
        assert "attachment" in exported.headers["content-disposition"]
        assert exported.json()["features"][0]["geometry"]["coordinates"] == [2.35, 48.85]

        stats = client.get("/api/v1/geo/stats").json()
        assert stats["layers"] >= 1
        assert stats["max_import_features"] == 5000

        assert client.delete(f"/api/v1/geo/layers/{layer_id}").json()["deleted"] is True
        assert client.get(f"/api/v1/geo/layers/{layer_id}").status_code == 404


@pytest.mark.usefixtures("_clean")
def test_event_geojson_export_skips_unlocated() -> None:
    async def seed():
        async with SessionLocal() as session:
            session.add(
                Event(
                    source_key=SOURCE,
                    type="earthquake",
                    severity="moderate",
                    title="Located quake",
                    lat=35.0,
                    lon=139.0,
                    occurred_at=utcnow(),
                    dedup_key="test-geo-located",
                )
            )
            session.add(
                Event(
                    source_key=SOURCE,
                    type="weather_observation",
                    severity="info",
                    title="No coordinates",
                    occurred_at=utcnow(),
                    dedup_key="test-geo-unlocated",
                )
            )
            await session.commit()

    asyncio.run(seed())

    with TestClient(app) as client:
        response = client.get("/api/v1/geo/export/events", params={"since_hours": 24})
        assert response.status_code == 200
        payload = response.json()
        assert payload["type"] == "FeatureCollection"
        features = [f for f in payload["features"] if f["properties"]["source_key"] == SOURCE]
        assert len(features) == 1
        feature = features[0]
        assert feature["geometry"]["coordinates"] == [139.0, 35.0]
        assert feature["properties"]["severity"] == "moderate"

        download = client.get(
            "/api/v1/geo/export/events", params={"since_hours": 24, "download": "true"}
        )
        assert "attachment" in download.headers["content-disposition"]


@pytest.mark.usefixtures("_clean")
def test_offline_tile_cache(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(geo_module, "TILE_ROOT", tmp_path / "tiles")
    calls = {"n": 0}

    async def fake_fetch(url: str) -> bytes | None:
        calls["n"] += 1
        return b"\x89PNG\r\n\x1a\nfake"

    monkeypatch.setattr(geo_module, "_fetch_upstream_tile", fake_fetch)

    with TestClient(app) as client:
        first = client.get("/api/v1/geo/tiles/dark/base/3/4/2.png")
        assert first.status_code == 200
        assert first.headers["content-type"] == "image/png"
        assert (tmp_path / "tiles" / "dark" / "base" / "3" / "4" / "2.png").exists()

        second = client.get("/api/v1/geo/tiles/dark/base/3/4/2.png")
        assert second.status_code == 200
        assert calls["n"] == 1  # served from disk cache

        stats = client.get("/api/v1/geo/tiles/stats").json()
        assert stats["tiles"] == 1
        assert stats["offline_ready"] is True

        assert client.get("/api/v1/geo/tiles/bogus/base/3/4/2.png").status_code == 404
        assert client.get("/api/v1/geo/tiles/dark/base/3/99/2.png").status_code == 404

        # Cache miss + upstream failure -> 503 (frontend keeps last view)
        async def dead_fetch(url: str) -> bytes | None:
            return None

        monkeypatch.setattr(geo_module, "_fetch_upstream_tile", dead_fetch)
        assert client.get("/api/v1/geo/tiles/light/base/3/4/2.png").status_code == 503

        purged = client.delete("/api/v1/geo/tiles").json()
        assert purged["purged_tiles"] == 1
        assert client.get("/api/v1/geo/tiles/stats").json()["tiles"] == 0
