"""Background AI jobs: embeddings backfill, anomaly scan, correlation scan,
reliability recompute."""

import logging

from app.modules.ai import anomaly as anomaly_mod
from app.modules.ai import correlation as correlation_mod
from app.modules.ai import reliability as reliability_mod
from app.modules.ai import semantic

logger = logging.getLogger(__name__)


async def job_embed_backfill() -> None:
    try:
        inserted = await semantic.backfill_embeddings()
        if inserted:
            logger.info("embed backfill: +%d", inserted)
    except Exception:  # noqa: BLE001
        logger.exception("embed backfill failed")


async def job_anomaly_scan() -> None:
    try:
        await anomaly_mod.run_anomaly_scan()
    except Exception:  # noqa: BLE001
        logger.exception("anomaly scan failed")


async def job_correlation_scan() -> None:
    try:
        await correlation_mod.run_correlation_scan()
    except Exception:  # noqa: BLE001
        logger.exception("correlation scan failed")


async def job_reliability() -> None:
    try:
        await reliability_mod.recompute_reliability()
    except Exception:  # noqa: BLE001
        logger.exception("reliability recompute failed")
