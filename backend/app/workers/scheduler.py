"""APScheduler registration: one interval job per feed collector + maintenance."""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.modules.feeds.base import FeedCollector
from app.modules.feeds.earthquakes import EarthquakeFeed
from app.modules.feeds.flights import FlightFeed
from app.modules.feeds.weather import WeatherFeed
from app.workers.maintenance import run_maintenance

logger = logging.getLogger(__name__)


def build_collectors() -> list[FeedCollector]:
    """Registry of all feed collectors. New feeds are added here."""
    return [
        EarthquakeFeed(),
        WeatherFeed(),
        FlightFeed(),
    ]


_COLLECTORS: dict[str, FeedCollector] | None = None


def get_collectors() -> dict[str, FeedCollector]:
    global _COLLECTORS
    if _COLLECTORS is None:
        _COLLECTORS = {collector.key: collector for collector in build_collectors()}
    return _COLLECTORS


def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")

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

    return scheduler
