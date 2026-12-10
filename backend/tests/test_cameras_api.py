"""Camera API tests (no hardware required — cameras are created, not started)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _create_camera(client: TestClient, **overrides) -> dict:
    payload = {
        "name": "Test Cam",
        "camera_type": "file",
        "source": "data/nonexistent.mp4",
        "lat": 47.5,
        "lon": 10.0,
        "enabled": False,  # never start a worker in tests
        "detect_enabled": True,
        "motion_enabled": True,
        "privacy_masks": [{"x": 0.0, "y": 0.0, "w": 0.2, "h": 0.5}],
    }
    payload.update(overrides)
    response = client.post("/api/v1/cameras", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_create_and_list_camera(client) -> None:
    camera = _create_camera(client)
    assert camera["key"].startswith("test-cam")
    assert camera["status"] == "stopped"
    assert camera["running"] is False
    assert camera["privacy_masks"] == [{"x": 0.0, "y": 0.0, "w": 0.2, "h": 0.5}]

    cameras = client.get("/api/v1/cameras").json()
    assert any(c["id"] == camera["id"] for c in cameras)


def test_camera_backing_source_created(client) -> None:
    camera = _create_camera(client, name="Source Check Cam")
    sources = client.get("/api/v1/sources").json()
    assert any(s["key"] == f"cam:{camera['key']}" and s["source_type"] == "camera" for s in sources)


def test_update_privacy_masks(client) -> None:
    camera = _create_camera(client)
    updated = client.patch(
        f"/api/v1/cameras/{camera['id']}",
        json={"privacy_masks": [{"x": 0.5, "y": 0.5, "w": 0.25, "h": 0.25}]},
    )
    assert updated.status_code == 200
    assert updated.json()["privacy_masks"] == [{"x": 0.5, "y": 0.5, "w": 0.25, "h": 0.25}]


def test_update_rejects_bad_type(client) -> None:
    camera = _create_camera(client)
    updated = client.patch(f"/api/v1/cameras/{camera['id']}", json={"camera_type": "hologram"})
    assert updated.status_code == 422


def test_delete_camera_removes_source(client) -> None:
    camera = _create_camera(client, name="Delete Me Cam")
    deleted = client.delete(f"/api/v1/cameras/{camera['id']}")
    assert deleted.status_code == 200

    remaining = client.get(f"/api/v1/cameras/{camera['id']}")
    assert remaining.status_code == 404

    sources = client.get("/api/v1/sources").json()
    assert not any(s["key"] == f"cam:{camera['key']}" for s in sources)


def test_snapshot_requires_running_camera(client) -> None:
    camera = _create_camera(client)
    response = client.get(f"/api/v1/cameras/{camera['id']}/snapshot.jpg")
    assert response.status_code == 409
