"""Anomaly + correlation analysis tests with synthetic event data (sync via asyncio.run)."""

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.time import utcnow
from app.db.session import SessionLocal
from app.main import app
from app.models.event import Event
from app.modules.ai import anomaly as anomaly_mod
from app.modules.ai import correlation as correlation_mod


@pytest.fixture()
def _app_ctx():
    with TestClient(app):
        yield


async def _clear_test_events(extra_keys: list[str] | None = None) -> None:
    """Idempotent tests: wipe synthetic events from previous runs."""
    async with SessionLocal() as session:
        await session.execute(delete(Event).where(Event.source_key == "test"))
        if extra_keys:
            await session.execute(delete(Event).where(Event.dedup_key.in_(extra_keys)))
        await session.commit()


def _event(**kwargs) -> Event:
    defaults = dict(
        source_key="test",
        type="earthquake",
        severity="info",
        title="t",
        occurred_at=utcnow(),
    )
    defaults.update(kwargs)
    return Event(**defaults)


@pytest.mark.usefixtures("_app_ctx")
def test_detect_anomalies_flags_spike():
    async def scenario():
        await _clear_test_events()
        now = utcnow()
        async with SessionLocal() as session:
            # Baseline: ~1-2 earthquakes in most hours over the past 7 days
            for day in range(7):
                for hour in range(10):
                    session.add(
                        _event(
                            title=f"bg {day}-{hour}",
                            dedup_key=f"bg:{day}:{hour}",
                            occurred_at=now - timedelta(days=day, hours=hour + 2),
                        )
                    )
            # Spike: 30 earthquakes in the last hour
            for i in range(30):
                session.add(
                    _event(
                        title=f"spike {i}",
                        dedup_key=f"spike:{i}",
                        occurred_at=now - timedelta(minutes=i % 60),
                    )
                )
            await session.commit()

        anomalies = await anomaly_mod.detect_anomalies()
        quake = [a for a in anomalies if a["type"] == "earthquake"]
        assert quake, f"expected earthquake anomaly, got {anomalies}"
        assert quake[0]["observed"] >= 30

    asyncio.run(scenario())


@pytest.mark.usefixtures("_app_ctx")
def test_find_correlations_groups_cross_source():
    async def scenario():
        await _clear_test_events(["corr-test-1", "corr-test-2", "corr-test-3"])
        now = utcnow()
        async with SessionLocal() as session:
            session.add(
                _event(
                    source_key="usgs",
                    type="earthquake",
                    title="Quake",
                    lat=48.2,
                    lon=11.0,
                    occurred_at=now - timedelta(minutes=10),
                    dedup_key="corr-test-1",
                )
            )
            session.add(
                _event(
                    source_key="open-meteo",
                    type="weather",
                    title="Storm",
                    lat=48.3,
                    lon=11.1,
                    occurred_at=now - timedelta(minutes=30),
                    dedup_key="corr-test-2",
                )
            )
            # Distant event in time+space -> should NOT join the group.
            session.add(
                _event(
                    source_key="opensky",
                    type="airspace_activity",
                    title="Far away",
                    lat=-33.0,
                    lon=151.0,
                    occurred_at=now - timedelta(hours=11),
                    dedup_key="corr-test-3",
                )
            )
            await session.commit()

        groups = await correlation_mod.find_correlations()
        assert groups, "expected at least one correlation group"
        group = groups[0]
        assert set(group["sources"]) >= {"usgs", "open-meteo"}
        assert len(group["event_ids"]) == 2

    asyncio.run(scenario())
