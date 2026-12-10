"""Event time-window filters (since/until) powering the historical timeline (#9)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.time import iso_utc, utcnow
from app.db.session import SessionLocal
from app.main import app
from app.models.event import Event

SOURCE = "test-timeline"


@pytest.fixture()
def _app_ctx():
    with TestClient(app):
        yield


@pytest.fixture()
def _clean_events(_app_ctx):
    async def clear():
        async with SessionLocal() as session:
            await session.execute(delete(Event).where(Event.source_key == SOURCE))
            await session.commit()

    asyncio_run(clear())
    yield
    asyncio_run(clear())


def asyncio_run(coro):
    import asyncio

    asyncio.run(coro)


def _seed_event(hours_ago: float, title: str) -> None:
    async def seed():
        from datetime import timedelta

        async with SessionLocal() as session:
            session.add(
                Event(
                    source_key=SOURCE,
                    type="earthquake",
                    severity="info",
                    title=title,
                    occurred_at=utcnow() - timedelta(hours=hours_ago),
                )
            )
            await session.commit()

    asyncio_run(seed())


@pytest.mark.usefixtures("_clean_events")
def test_since_and_until_window():
    _seed_event(0.5, "recent")
    _seed_event(5.0, "middle")
    _seed_event(30.0, "old")

    with TestClient(app) as client:
        now = utcnow()

        # Full window: all three
        data = client.get("/api/v1/events").json()
        titles_all = [e["title"] for e in data["items"] if e["source_key"] == SOURCE]
        assert set(titles_all) == {"recent", "middle", "old"}

        # since=2h ago -> recent only (middle is 5h old)
        from datetime import timedelta

        since = iso_utc(now - timedelta(hours=2))
        data = client.get("/api/v1/events", params={"since": since}).json()
        titles = [e["title"] for e in data["items"] if e["source_key"] == SOURCE]
        assert set(titles) == {"recent"}

        # until=2h ago -> middle + old
        data = client.get("/api/v1/events", params={"until": since}).json()
        titles = [e["title"] for e in data["items"] if e["source_key"] == SOURCE]
        assert set(titles) == {"middle", "old"}

        # bounded window 6h..2h -> middle only (replay window semantics)
        since6 = iso_utc(now - timedelta(hours=6))
        data = client.get("/api/v1/events", params={"since": since6, "until": since}).json()
        titles = [e["title"] for e in data["items"] if e["source_key"] == SOURCE]
        assert titles == ["middle"]

        # empty window 1h..2h -> nothing
        since1 = iso_utc(now - timedelta(hours=1))
        data = client.get("/api/v1/events", params={"since": since1, "until": since}).json()
        titles = [e["title"] for e in data["items"] if e["source_key"] == SOURCE]
        assert titles == []
