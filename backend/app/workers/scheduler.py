"""APScheduler registration: feed collectors, maintenance, and AI jobs."""

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config import settings
from app.modules.alerting.health import run_health_check
from app.modules.backup import run_backup_job
from app.modules.cyber.monitor import run_monitor_cycle
from app.modules.feeds.base import FeedCollector
from app.modules.feeds.cve import CVEFeed
from app.modules.feeds.earthquakes import EarthquakeFeed
from app.modules.feeds.flights import FlightFeed
from app.modules.feeds.weather import WeatherFeed
from app.modules.publiccams import REGISTRY, run_probe_cycle, run_source_sync
from app.modules.worldcams.sync import run_sync_job
from app.workers.ai_jobs import (
    job_anomaly_scan,
    job_correlation_scan,
    job_embed_backfill,
    job_reliability,
)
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
    """Expose the running scheduler for the admin task-management API (#162)."""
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

    # Phase 3 — AI background jobs
    scheduler.add_job(
        job_embed_backfill,
        trigger="interval",
        seconds=settings.embed_backfill_interval,
        id="ai:embed-backfill",
        name="Semantic embedding backfill",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
    )
    scheduler.add_job(
        job_anomaly_scan,
        trigger="interval",
        seconds=settings.anomaly_interval,
        id="ai:anomaly-scan",
        name="Anomaly detection scan",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        job_correlation_scan,
        trigger="interval",
        seconds=settings.correlation_interval,
        id="ai:correlation-scan",
        name="Cross-source correlation scan",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=600,
    )
    scheduler.add_job(
        job_reliability,
        trigger="interval",
        seconds=settings.reliability_interval,
        id="ai:reliability",
        name="Source reliability recompute",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
    )
    # Phase 6 — local database snapshots (#132)
    if settings.backup_interval > 0:
        scheduler.add_job(
            run_backup_job,
            trigger="interval",
            seconds=settings.backup_interval,
            id="system:backup",
            name="SQLite snapshot backup",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )
        logger.info(
            "Scheduled database snapshot every %ds (retention %d)",
            settings.backup_interval,
            settings.backup_retention,
        )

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
    # Phase 5 — cyber asset monitoring (#88)
    scheduler.add_job(
        run_monitor_cycle,
        trigger="interval",
        seconds=settings.cyber_monitor_interval,
        id="cyber:monitor",
        name="Cyber asset availability monitor",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    # World camera catalog sweep (Windy Webcams) — budgeted, converges to the
    # full catalog across cycles. First run kicks in shortly after startup.
    if settings.windy_sync_enabled and settings.windy_api_key:
        scheduler.add_job(
            run_sync_job,
            trigger="interval",
            seconds=settings.windy_sync_interval,
            id="worldcams:sync",
            name="Windy world-camera catalog sweep",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
            next_run_time=datetime_now_plus(seconds=5),
        )
        logger.info(
            "Scheduled worldcam catalog sweep every %ds (budget %d requests/cycle)",
            settings.windy_sync_interval, settings.windy_sync_budget,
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
    logger.info(
        "Scheduled system health check every %ds (thresholds cpu=%d%% mem=%d%% disk=%d%%)",
        settings.health_check_interval,
        settings.health_cpu_percent,
        settings.health_memory_percent,
        settings.health_disk_percent,
    )
    logger.info(
        "Scheduled AI jobs: embed-backfill %ds, anomaly %ds, correlation %ds, reliability %ds",
        settings.embed_backfill_interval,
        settings.anomaly_interval,
        settings.correlation_interval,
        settings.reliability_interval,
    )

    return scheduler
