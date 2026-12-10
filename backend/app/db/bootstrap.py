"""Startup seeds: ensure SQLite directory, default sources, default alert rules,
and the first superuser."""

import logging

from fastapi_users.exceptions import UserAlreadyExists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.manager import UserManager
from app.auth.schemas import UserCreate
from app.core.config import settings
from app.db.session import SessionLocal, ensure_sqlite_dir
from app.models import AlertRule, Source
from app.models.user import User
from fastapi_users.db import SQLAlchemyUserDatabase

logger = logging.getLogger(__name__)

DEFAULT_SOURCES: list[dict] = [
    {
        "key": "usgs",
        "name": "USGS Earthquake Hazards Program",
        "source_type": "public",
        "poll_interval": settings.feed_earthquake_interval,
    },
    {
        "key": "open-meteo",
        "name": "Open-Meteo Weather",
        "source_type": "public",
        "poll_interval": settings.feed_weather_interval,
    },
    {
        "key": "opensky",
        "name": "OpenSky Network (anonymous)",
        "source_type": "public",
        "poll_interval": settings.feed_flight_interval,
    },
]

DEFAULT_RULES: list[dict] = [
    {"name": "Moderate+ earthquakes", "event_type": "earthquake", "min_severity": 2},
    {"name": "Severe weather conditions", "event_type": "weather", "min_severity": 2},
    {"name": "Critical events (any source)", "event_type": None, "min_severity": 4},
    # Phase 2 — vision
    {"name": "Motion detected", "event_type": "motion", "min_severity": 1},
    {"name": "Camera offline", "event_type": "camera_offline", "min_severity": 2},
]


async def seed_defaults(session: AsyncSession) -> None:
    """Idempotent seed of sources and alert rules."""
    for spec in DEFAULT_SOURCES:
        existing = (
            await session.execute(select(Source).where(Source.key == spec["key"]))
        ).scalar_one_or_none()
        if existing is None:
            session.add(Source(**spec, last_success_at=None))
            logger.info("Seeded source '%s'", spec["key"])
        else:
            existing.name = spec["name"]
            existing.poll_interval = spec["poll_interval"]

    for spec in DEFAULT_RULES:
        existing = (
            await session.execute(select(AlertRule).where(AlertRule.name == spec["name"]))
        ).scalar_one_or_none()
        if existing is None:
            session.add(AlertRule(**spec))
            logger.info("Seeded alert rule '%s'", spec["name"])


async def create_first_superuser() -> None:
    """Create the bootstrap superuser if it does not exist yet."""
    async with SessionLocal() as session:
        user_db = SQLAlchemyUserDatabase(session, User)
        manager = UserManager(user_db)
        try:
            await manager.create(
                UserCreate(
                    email=settings.first_superuser_email,
                    password=settings.first_superuser_password,
                    is_superuser=True,
                    is_verified=True,
                )
            )
            logger.info("Created first superuser %s", settings.first_superuser_email)
        except UserAlreadyExists:
            logger.info("First superuser already exists (%s)", settings.first_superuser_email)


async def run_startup_seeds() -> None:
    ensure_sqlite_dir()
    async with SessionLocal() as session:
        await seed_defaults(session)
        await session.commit()
    await create_first_superuser()
