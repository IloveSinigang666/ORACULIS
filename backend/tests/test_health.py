from fastapi.testclient import TestClient

from app.main import app


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["app"] == "ORACULIS"


def test_sources_seeded() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/sources")
        assert response.status_code == 200
        keys = {s["key"] for s in response.json()}
        assert {"usgs", "open-meteo", "opensky"} <= keys


def test_events_list_empty_ok() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/events")
        assert response.status_code == 200
        assert "items" in response.json()
