"""Startup seeds: ensure SQLite directory, default sources, default alert rules,
the first superuser, and prune non-live camera artifacts."""

import logging

from fastapi_users.db import SQLAlchemyUserDatabase
from fastapi_users.exceptions import UserAlreadyExists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.manager import UserManager
from app.auth.schemas import UserCreate
from app.core.config import settings
from app.db.session import SessionLocal, ensure_sqlite_dir
from app.models import AlertRule, Camera, PublicCamera, Source
from app.models.public_camera import CameraSource
from app.models.user import User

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

_STILL_URL_HINTS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    "imgproxy",
    "/preview/",
    "/thumbnail/",
)


def _is_still_url(url: str) -> bool:
    lowered = (url or "").lower()
    return any(hint in lowered for hint in _STILL_URL_HINTS)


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
    await _cleanup_non_live_cameras()
    async with SessionLocal() as session:
        await seed_defaults(session)
        await session.commit()
    await create_first_superuser()


async def _cleanup_non_live_cameras() -> None:
    """Remove tracked still/snapshot/file cameras so only live video remains."""
    from app.modules.publiccams import REGISTRY

    active_sources = set(REGISTRY)
    async with SessionLocal() as session:
        deleted_cameras = 0
        # Non-HLS / retired-source catalog rows and any camera they tracked must go.
        for cam in (await session.execute(select(PublicCamera))).scalars().all():
            if cam.media_kind == "hls" and cam.stream_url and cam.source in active_sources:
                continue
            if cam.camera_id:
                camera = await session.get(Camera, cam.camera_id)
                if camera is not None:
                    source = (
                        await session.execute(
                            select(Source).where(Source.key == f"cam:{camera.key}")
                        )
                    ).scalar_one_or_none()
                    if source is not None:
                        await session.delete(source)
                    await session.delete(camera)
                    deleted_cameras += 1
            await session.delete(cam)

        for camera in (await session.execute(select(Camera))).scalars().all():
            legacy = camera.camera_type not in ("rtsp", "world")
            still_world = camera.camera_type == "world" and _is_still_url(camera.source)
            if not legacy and not still_world:
                continue
            source = (
                await session.execute(select(Source).where(Source.key == f"cam:{camera.key}"))
            ).scalar_one_or_none()
            if source is not None:
                await session.delete(source)
            await session.delete(camera)
            deleted_cameras += 1

        # Drop registry rows for adapters that no longer exist (e.g. snapshot-only).
        legacy_sources = 0
        for source_row in (await session.execute(select(CameraSource))).scalars().all():
            if source_row.key not in active_sources:
                await session.delete(source_row)
                legacy_sources += 1
        await session.commit()
        if deleted_cameras:
            logger.info("Pruned non-live cameras: %d removed", deleted_cameras)
        if legacy_sources:
            logger.info("Pruned retired publiccam sources: %d removed", legacy_sources)


async def _ensure_camera_catalog_view() -> None:
    """Live public-camera catalog in one shape for the /worldcams endpoints."""
    from sqlalchemy import text

    async with SessionLocal() as session:
        await session.execute(
            text("CREATE INDEX IF NOT EXISTS idx_publiccam_latlon ON public_cameras(lat, lon)")
        )
        await session.execute(text("DROP VIEW IF EXISTS camera_catalog"))
        await session.execute(
            text(
                """
                CREATE VIEW camera_catalog AS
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
                WHERE media_kind = 'hls'
                  AND stream_url IS NOT NULL
                  AND lat IS NOT NULL
                  AND lon IS NOT NULL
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
