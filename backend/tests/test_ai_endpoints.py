"""AI endpoint tests — forced to fallback engines (deterministic, no Ollama)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.ai import ollama_client


@pytest.fixture()
def client(monkeypatch):
    # Force the fallback engine regardless of a running Ollama instance.
    async def _false():
        return False

    monkeypatch.setattr(ollama_client.ollama, "is_available", _false)
    with TestClient(app) as c:
        yield c


def test_ai_status_reports_engine(client) -> None:
    status = client.get("/api/v1/ai/status").json()
    assert status["ollama_available"] is False
    assert status["engine"] == "template-fallback"


def test_search_parses_and_returns(client) -> None:
    result = client.post("/api/v1/ai/search", json={"query": "earthquakes past 24 hours", "limit": 5})
    assert result.status_code == 200
    body = result.json()
    assert body["engine"] == "parser"
    assert body["filters"]["types"] == ["earthquake"]
    assert "items" in body


def test_summarize_template_fallback(client) -> None:
    result = client.post("/api/v1/ai/summarize", json={"since_hours": 24})
    assert result.status_code == 200
    body = result.json()
    assert body["engine"] == "template"
    assert "summary" in body


def test_report_generated_and_exportable(client) -> None:
    created = client.post(
        "/api/v1/ai/report", json={"title": "Test Intelligence Report", "since_hours": 24}
    )
    assert created.status_code == 200
    report_id = created.json()["id"]

    fetched = client.get(f"/api/v1/api/reports/{report_id}")
    fetched = client.get(f"/api/v1/ai/reports/{report_id}")
    assert fetched.status_code == 200
    assert "# Test Intelligence Report" in fetched.json()["content_md"]

    export = client.get(f"/api/v1/ai/reports/{report_id}/export.md")
    assert export.status_code == 200
    assert "text/markdown" in export.headers["content-type"]


def test_chat_fallback_answers_with_stats(client) -> None:
    result = client.post(
        "/api/v1/ai/chat", json={"messages": [{"role": "user", "content": "any critical events?"}]}
    )
    assert result.status_code == 200
    body = result.json()
    assert body["engine"] == "fallback"
    assert "Events in the last 24h" in body["message"]


def test_reliability_endpoint(client) -> None:
    result = client.get("/api/v1/ai/reliability")
    assert result.status_code == 200
    assert "sources" in result.json()
