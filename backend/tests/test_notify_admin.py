"""Phase 6 tests: notification channels (#111/#112), system health alerts
(#106), request metrics (#159), and admin observability endpoints."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.metrics import normalise_path
from app.db.session import SessionLocal
from app.main import app
from app.models.alert import Alert, AlertRule
from app.models.event import Event
from app.models.notify import NotificationChannel, NotificationDelivery
from app.modules.alerting import health as health_module
from app.modules.notify import dispatch as dispatch_module


@pytest.fixture()
def _app_ctx():
    with TestClient(app):
        yield


@pytest.fixture()
def _clean(_app_ctx):
    async def clear():
        async with SessionLocal() as session:
            await session.execute(
                delete(NotificationDelivery).where(
                    NotificationDelivery.channel_id.in_(
                        select(NotificationChannel.id).where(
                            NotificationChannel.key.like("test-%")
                        )
                    )
                )
            )
            await session.execute(
                delete(NotificationChannel).where(NotificationChannel.key.like("test-%"))
            )
            health_rule_ids = select(AlertRule.id).where(AlertRule.event_type == "system_health")
            await session.execute(delete(Alert).where(Alert.rule_id.in_(health_rule_ids)))
            await session.execute(delete(Event).where(Event.source_key == "system-health"))
            await session.commit()

    asyncio.run(clear())
    yield
    asyncio.run(clear())


def test_signature_and_path_normalisation() -> None:
    signature = dispatch_module.sign_payload("top-secret", b'{"a":1}')
    assert signature.startswith("sha256=")
    assert len(signature) == len("sha256=") + 64

    assert normalise_path("/api/v1/cases/abc") == "/api/v1/cases/abc"
    assert (
        normalise_path("/api/v1/cases/123e4567-e89b-12d3-a456-426614174000")
        == "/api/v1/cases/:id"
    )
    assert normalise_path("/api/v1/worldcams/123/track") == "/api/v1/worldcams/:n/track"


@pytest.mark.usefixtures("_clean")
def test_notification_channel_crud_and_filtering(monkeypatch) -> None:
    delivered: list[tuple[str, str]] = []

    async def fake_deliver(channel, alert):
        delivered.append((channel.key, alert["severity"]))
        return True, "stub 200"

    monkeypatch.setattr(dispatch_module, "_deliver", fake_deliver)

    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/notify/channels",
                json={"name": "test-webhook", "kind": "webhook", "target": "not a url"},
            ).status_code
            == 422
        )

        low = client.post(
            "/api/v1/notify/channels",
            json={
                "name": "test-low",
                "kind": "webhook",
                "target": "https://example.invalid/hook",
                "min_severity": 0,
            },
        )
        assert low.status_code == 201, low.text
        low_id = low.json()["id"]

        high = client.post(
            "/api/v1/notify/channels",
            json={
                "name": "test-high",
                "kind": "ntfy",
                "target": "oraculis-test-topic",
                "min_severity": 4,
                "secret": "ntfy-token",
            },
        )
        assert high.status_code == 201
        high_id = high.json()["id"]
        assert high.json()["has_secret"] is True

        channels = client.get("/api/v1/notify/channels").json()
        assert len([c for c in channels if c["key"].startswith("test-")]) == 2

        # Only the low-severity channel should receive a minor alert.
        sent = asyncio.run(
            dispatch_module.dispatch_alerts(
                [{"id": None, "severity": "minor", "message": "test alert"}]
            )
        )
        assert sent == 1
        assert delivered == [("test-low", "minor")]

        # A critical alert reaches both.
        delivered.clear()
        sent = asyncio.run(
            dispatch_module.dispatch_alerts(
                [{"id": None, "severity": "critical", "message": "critical alert"}]
            )
        )
        assert sent == 2
        assert {key for key, _ in delivered} == {"test-low", "test-high"}

        tested = client.post(f"/api/v1/notify/channels/{low_id}/test")
        assert tested.status_code == 200
        assert tested.json()["delivered"] is True

        deliveries = client.get("/api/v1/notify/deliveries").json()
        assert any(d["channel"] == "test-low" for d in deliveries)

        stats = client.get("/api/v1/notify/stats").json()
        assert stats["channels"] >= 2

        assert client.delete(f"/api/v1/notify/channels/{high_id}").json()["deleted"] is True
        assert client.patch(f"/api/v1/notify/channels/{low_id}", json={"enabled": False}).json()["enabled"] is False


@pytest.mark.usefixtures("_clean")
def test_system_health_alert_pipeline(monkeypatch) -> None:
    # Simulate an overloaded machine.
    monkeypatch.setattr(health_module.psutil, "cpu_percent", lambda interval=0.4: 99.0)
    monkeypatch.setattr(
        health_module.psutil,
        "virtual_memory",
        lambda: type("Mem", (), {"percent": 60.0})(),
    )
    monkeypatch.setattr(
        health_module.psutil,
        "disk_usage",
        lambda path: type("Disk", (), {"percent": 40.0})(),
    )

    result = asyncio.run(health_module.run_health_check(force=True))
    assert result["status"] == "alerted"
    assert result["alerts"] >= 1

    async def verify():
        async with SessionLocal() as session:
            event = (
                await session.execute(
                    select(Event).where(
                        Event.source_key == "system-health", Event.type == "system_health"
                    )
                )
            ).scalars().first()
            assert event is not None
            assert event.severity in {"severe", "critical"}
            assert "CPU 99%" in (event.description or "")

    asyncio.run(verify())


def test_admin_observability_endpoints() -> None:
    with TestClient(app) as client:
        client.get("/api/v1/events?limit=1")  # generate a metric
        snapshot = client.get("/api/v1/admin/metrics").json()
        assert snapshot["total"] >= 1
        assert "top_paths" in snapshot
        assert snapshot["by_method"]

        config = client.get("/api/v1/admin/config").json()
        assert config["values"]["windy_api_key"] in ("***redacted***", "")
        assert config["values"]["secret_key"] == "***redacted***"
        assert "environment" in config

        plugins = client.get("/api/v1/admin/plugins").json()
        assert any(plugin["key"] == "example-enricher" for plugin in plugins)

        modules = client.get("/api/v1/admin/modules").json()
        assert {module["key"] for module in modules} >= {"feeds", "notify", "geoint"}

        logs = client.get("/api/v1/admin/logs?limit=50").json()
        assert "lines" in logs

        # Scheduler is disabled in tests -> empty job list, no crash.
        assert client.get("/api/v1/admin/jobs").json() == []
        assert client.post("/api/v1/admin/jobs/whatever/run").status_code == 409

        connectivity = client.get("/api/v1/admin/connectivity").json()
        assert connectivity["mode"] in {"online", "offline"}
        assert "tile_cache" in connectivity
