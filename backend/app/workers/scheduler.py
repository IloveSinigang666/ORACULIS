"""APScheduler registration: feed collectors, maintenance, health, and public cameras."""

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config import settings
from app.modules.alerting.health import run_health_check
from app.modules.feeds.base import FeedCollector
from app.modules.feeds.cve import CVEFeed
from app.modules.feeds.earthquakes import EarthquakeFeed
from app.modules.feeds.flights import FlightFeed
from app.modules.feeds.weather import WeatherFeed
from app.modules.publiccams import REGISTRY, run_probe_cycle, run_source_sync
from app.workers.maintenance import run_maintenance

logger = logging.getLogger(__name__)


def datetime_now_plus(seconds: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)


def build_collectors() -> list[FeedCollector]:
    """Registry of all feed collectors. New feeds are added here."""
    return [
        EarthquakeFeed(),
        WeatherFeed(),
        FlightFeed(),
        CVEFeed(),
    ]


_SCHEDULER: AsyncIOScheduler | None = None
_COLLECTORS: dict[str, FeedCollector] | None = None


def get_scheduler() -> AsyncIOScheduler | None:
    """Expose the running scheduler."""
    return _SCHEDULER


def get_collectors() -> dict[str, FeedCollector]:
    global _COLLECTORS
    if _COLLECTORS is None:
        _COLLECTORS = {collector.key: collector for collector in build_collectors()}
    return _COLLECTORS


def create_scheduler() -> AsyncIOScheduler:
    global _SCHEDULER
    scheduler = AsyncIOScheduler(timezone="UTC")
    _SCHEDULER = scheduler

    for collector in build_collectors():
        scheduler.add_job(
            collector.run,
            trigger="interval",
            seconds=collector.interval,
            id=f"feed:{collector.key}",
            name=collector.name,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )
        logger.info("Scheduled feed '%s' every %ds", collector.key, collector.interval)

    scheduler.add_job(
        run_maintenance,
        trigger="interval",
        seconds=1800,
        id="maintenance",
        name="Transient/retention cleanup",
        max_instances=1,
        coalesce=True,
    )
    logger.info("Scheduled maintenance every 1800s")

    # Phase 6 — system health alerts (#106)
    scheduler.add_job(
        run_health_check,
        trigger="interval",
        seconds=settings.health_check_interval,
        id="system:health",
        name="System health thresholds",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
    )
    logger.info(
        "Scheduled system health check every %ds (thresholds cpu=%d%% mem=%d%% disk=%d%%)",
        settings.health_check_interval,
        settings.health_cpu_percent,
        settings.health_memory_percent,
        settings.health_disk_percent,
    )

    # Phase 7 — public camera sources (per-source adapters + liveness probing).
    if settings.publiccams_enabled:
        for spec in REGISTRY.values():
            if not spec.enabled:
                continue
            scheduler.add_job(
                run_source_sync,
                trigger="interval",
                seconds=spec.interval_s,
                args=[spec.key],
                id=f"publiccams:{spec.key}",
                name=f"Public cams: {spec.name}",
                max_instances=1,
                coalesce=True,
                misfire_grace_time=600,
                next_run_time=datetime_now_plus(seconds=10),
            )
            logger.info("Scheduled public cam source '%s' every %ds", spec.key, spec.interval_s)
        scheduler.add_job(
            run_probe_cycle,
            trigger="interval",
            seconds=settings.publiccam_probe_interval,
            id="publiccams:probe",
            name="Public cam liveness probe",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=120,
            kwargs={"batch": settings.publiccam_probe_batch},
            next_run_time=datetime_now_plus(seconds=90),
        )
        logger.info(
            "Scheduled public cam probe every %ds (batch %d)",
            settings.publiccam_probe_interval, settings.publiccam_probe_batch,
        )

    return scheduler
