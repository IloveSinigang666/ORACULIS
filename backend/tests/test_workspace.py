"""Phase 6 investigation workspace tests (#113–#126) + backups (#132)."""

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.config import settings
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.main import app
from app.models.cyber import Case
from app.models.event import Event


def _seed_event() -> str:
    async def run() -> str:
        async with SessionLocal() as session:
            event = Event(
                source_key="usgs",
                type="earthquake",
                severity="moderate",
                title="Test seismic event",
                description="Workspace test event",
                lat=35.0,
                lon=139.0,
                occurred_at=utcnow(),
            )
            session.add(event)
            await session.commit()
            await session.refresh(event)
            return str(event.id)

    return asyncio.run(run())


@pytest.fixture()
def _case_ctx():
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/cases",
            json={"title": "Workspace test case", "severity": "moderate", "description": "Test bundle"},
        )
        assert created.status_code in (200, 201), created.text
        case_id = created.json()["id"]
        yield client, case_id

        async def cleanup() -> None:
            async with SessionLocal() as session:
                await session.execute(delete(Case).where(Case.id == uuid.UUID(case_id)))
                await session.commit()

        asyncio.run(cleanup())


def test_case_timeline_graph_and_exports(_case_ctx) -> None:
    client, case_id = _case_ctx
    event_id = _seed_event()
    assert client.post(f"/api/v1/cases/{case_id}/events", json={"event_id": event_id}).status_code == 200
    assert client.post(f"/api/v1/cases/{case_id}/notes", json={"content": "Analyst note", "author": "tester"}).status_code == 200

    timeline = client.get(f"/api/v1/cases/{case_id}/timeline").json()
    kinds = {entry["kind"] for entry in timeline["entries"]}
    assert {"case", "event", "note"} <= kinds

    graph = client.get(f"/api/v1/cases/{case_id}/graph").json()
    assert any(node["kind"] == "case" for node in graph["nodes"])
    assert any(node["kind"] == "event" for node in graph["nodes"])
    assert graph["edges"]

    for format_name, content_type in (
        ("json", "application/json"),
        ("csv", "text/csv"),
        ("md", "text/markdown"),
        ("pdf", "application/pdf"),
    ):
        response = client.get(f"/api/v1/cases/{case_id}/export?format={format_name}")
        assert response.status_code == 200, response.text
        assert content_type in response.headers["content-type"]

    report = client.post(f"/api/v1/cases/{case_id}/report").json()
    assert "Workspace test case" in report["content_md"]
    assert client.get(f"/api/v1/ai/reports/{report['id']}/export?format=pdf").status_code == 200


def test_evidence_integrity(_case_ctx) -> None:
    client, case_id = _case_ctx
    upload = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        files={"file": ("note.txt", b"evidence payload", "text/plain")},
        params={"uploaded_by": "tester"},
    )
    assert upload.status_code == 201, upload.text
    item = upload.json()
    assert item["sha256"]

    verify = client.post(f"/api/v1/cases/{case_id}/evidence/{item['id']}/verify").json()
    assert verify["ok"] is True

    download = client.get(f"/api/v1/cases/{case_id}/evidence/{item['id']}/download")
    assert download.status_code == 200
    assert download.content == b"evidence payload"

    assert client.delete(f"/api/v1/cases/{case_id}/evidence/{item['id']}").json()["deleted"] is True


def test_bookmarks_roundtrip() -> None:
    event_id = _seed_event()
    with TestClient(app) as client:
        created = client.post(f"/api/v1/bookmarks/{event_id}", json={"note": "interesting"})
        assert created.status_code == 200, created.text
        bookmarks = client.get("/api/v1/bookmarks").json()
        assert any(bookmark["event_id"] == event_id for bookmark in bookmarks)
        assert client.delete(f"/api/v1/bookmarks/{event_id}").json()["deleted"] is True


def test_backups_endpoints(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "backup_dir", str(tmp_path / "backups"))
    monkeypatch.setattr(settings, "backup_retention", 2)
    with TestClient(app) as client:
        created = client.post("/api/v1/admin/backups")
        assert created.status_code == 201, created.text
        name = created.json()["name"]
        assert name.endswith(".db")

        listed = client.get("/api/v1/admin/backups").json()
        assert any(item["name"] == name for item in listed)

        download = client.get(f"/api/v1/admin/backups/{name}/download")
        assert download.status_code == 200
        assert download.content[:16] == b"SQLite format 3\x00"

        assert client.delete(f"/api/v1/admin/backups/{name}").json()["deleted"] is True
        assert client.delete(f"/api/v1/admin/backups/{name}").status_code == 404

        blocked = client.post(
            "/api/v1/admin/data/purge", json={"scope": "events", "older_than_days": 0}
        )
        assert blocked.status_code == 422
