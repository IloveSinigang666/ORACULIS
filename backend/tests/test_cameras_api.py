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
        "camera_type": "rtsp",
        "source": "rtsp://user:secret@example.invalid/live",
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


def test_camera_source_never_exposed(client) -> None:
    camera = _create_camera(client, name="Hidden Origin Cam")
    assert "source" not in camera
    assert "topsecret" not in str(camera).lower()
    assert "user:secret" not in str(camera).lower()

    fetched = client.get(f"/api/v1/cameras/{camera['id']}").json()
    assert "source" not in fetched

    listed = client.get("/api/v1/cameras").json()
    match = next(c for c in listed if c["id"] == camera["id"])
    assert "source" not in match

    updated = client.patch(
        f"/api/v1/cameras/{camera['id']}",
        json={"source": "rtsp://newuser:topsecret@example.invalid/live"},
    )
    assert updated.status_code == 200
    assert "source" not in updated.json()

    started = client.post(f"/api/v1/cameras/{camera['id']}/start")
    assert started.status_code == 200
    assert "source" not in started.json()
    client.post(f"/api/v1/cameras/{camera['id']}/stop")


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


def test_create_rejects_non_live_type(client) -> None:
    for bad_type in ("file", "webcam", "hologram"):
        response = client.post(
            "/api/v1/cameras",
            json={"name": "Bad", "camera_type": bad_type, "source": "x", "enabled": False},
        )
        assert response.status_code == 422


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


def test_static_snapshot_endpoint_removed(client) -> None:
    camera = _create_camera(client)
    assert client.get(f"/api/v1/cameras/{camera['id']}/snapshot.jpg").status_code == 404


def test_stream_requires_running_camera(client) -> None:
    camera = _create_camera(client)
    assert client.get(f"/api/v1/cameras/{camera['id']}/stream.mjpg").status_code == 409
