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
    # Phase 6 — system health (#106)
    {"name": "System health degradation", "event_type": "system_health", "min_severity": 2},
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
    await _migrate_columns()
    await _ensure_camera_catalog_view()
    async with SessionLocal() as session:
        await seed_defaults(session)
        from app.api.v1.simulation import seed_builtin_scenarios

        await seed_builtin_scenarios(session)
        await session.commit()
    await create_first_superuser()


async def _ensure_camera_catalog_view() -> None:
    """Union of Windy + public cameras in one shape for the globe endpoints."""
    from sqlalchemy import text

    async with SessionLocal() as session:
        # Proximity dedupe/alias lookups need a composite index on the big table.
        await session.execute(
            text("CREATE INDEX IF NOT EXISTS idx_worldcam_latlon ON worldcam_catalog(lat, lon)")
        )
        await session.execute(
            text(
                """
                CREATE VIEW IF NOT EXISTS camera_catalog AS
                SELECT
                    'windy:' || webcam_id AS canonical,
                    'windy' AS src,
                    webcam_id AS num_id,
                    CAST(NULL AS TEXT) AS public_uid,
                    title AS title,
                    CASE
                        WHEN city IS NOT NULL AND country IS NOT NULL THEN city || ', ' || country
                        WHEN city IS NOT NULL THEN city
                        ELSE country
                    END AS place,
                    CASE status WHEN 'active' THEN 'active' ELSE 'inactive' END AS status,
                    CAST(view_count AS INTEGER) AS views,
                    CASE tracked WHEN 1 THEN 1 ELSE 0 END AS tracked,
                    lat AS lat,
                    lon AS lon,
                    'still' AS media,
                    thumbnail_url AS thumb,
                    preview_url AS preview,
                    player_url AS player,
                    NULL AS camera_id,
                    synced_at AS refreshed_at,
                    'Windy Webcams' AS attribution
                FROM worldcam_catalog
                WHERE lat IS NOT NULL AND lon IS NOT NULL
                UNION ALL
                SELECT
                    canonical_id AS canonical,
                    source AS src,
                    CAST(NULL AS INTEGER) AS num_id,
                    CAST(uid AS TEXT) AS public_uid,
                    title AS title,
                    place AS place,
                    CASE status WHEN 'online' THEN 'active' ELSE 'inactive' END AS status,
                    0 AS views,
                    CASE tracked WHEN 1 THEN 1 ELSE 0 END AS tracked,
                    lat AS lat,
                    lon AS lon,
                    media_kind AS media,
                    still_url AS thumb,
                    still_url AS preview,
                    CAST(NULL AS TEXT) AS player,
                    camera_id AS camera_id,
                    updated_at AS refreshed_at,
                    attribution AS attribution
                FROM public_cameras
                WHERE lat IS NOT NULL AND lon IS NOT NULL
                """
            )
        )
        await session.commit()


async def _migrate_columns() -> None:
    """Lightweight column migrations for pre-existing databases.

    create_all() only creates missing *tables*; new columns on existing tables
    need explicit ALTERs. Idempotent via PRAGMA table_info.
    """
    from sqlalchemy import text

    needed = {
        "user": [("role", "VARCHAR(16) NOT NULL DEFAULT 'analyst'")],
        "sources": [("reliability", "REAL NOT NULL DEFAULT 0.7")],
        "cameras": [
            ("record_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
            ("pre_event_seconds", "INTEGER NOT NULL DEFAULT 5"),
            ("post_event_seconds", "INTEGER NOT NULL DEFAULT 10"),
            ("enhance_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
            ("mediamtx_path", "VARCHAR(64)"),
        ],
    }
    async with SessionLocal() as session:
        for table, columns in needed.items():
            rows = (await session.execute(text(f"PRAGMA table_info({table})"))).all()
            existing = {row[1] for row in rows}
            if not existing:
                continue  # table does not exist yet; create_all handles it
            for column_name, ddl in columns:
                if column_name not in existing:
                    await session.execute(text(f"ALTER TABLE {table} ADD COLUMN {column_name} {ddl}"))
                    logger.info("Migrated: added %s.%s", table, column_name)
        await session.commit()
