"""Scenario runner: plays scenario scripts as live simulated events (#151).

One asyncio task per run; steps publish Event rows (simulated=True, source
"sim:<key>") through the normal persist path, so the map, feed, SSE stream,
and rules engine all see them exactly like real intelligence.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid as uuid_module
from datetime import timedelta

from sqlalchemy import select

from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import Source
from app.models.event import Event
from app.models.simulation import Scenario

logger = logging.getLogger(__name__)

_RUNNING: dict[str, asyncio.Task] = {}


def running_scenarios() -> dict[str, dict]:
    """Live status for running scenario keys."""
    status: dict[str, dict] = {}
    for key, task in list(_RUNNING.items()):
        status[key] = {
            "running": not task.done(),
            "elapsed": round(time.time() - _STARTED.get(key, time.time()), 1),
        }
    return status


_STARTED: dict[str, float] = {}


def is_running(key: str) -> bool:
    task = _RUNNING.get(key)
    return task is not None and not task.done()


async def ensure_source(session, scenario: Scenario) -> Source:
    key = f"sim:{scenario.key}"
    source = (
        await session.execute(select(Source).where(Source.key == key))
    ).scalar_one_or_none()
    if source is None:
        source = Source(key=key, name=f"Simulation: {scenario.name}", source_type="simulation")
        session.add(source)
        await session.flush()
    source.last_success_at = utcnow()
    source.consecutive_failures = 0
    return source


async def start(scenario: Scenario) -> None:
    if is_running(scenario.key):
        return
    task = asyncio.create_task(_run(scenario), name=f"sim:{scenario.key}")
    _RUNNING[scenario.key] = task
    _STARTED[scenario.key] = time.time()


async def stop(key: str) -> bool:
    task = _RUNNING.pop(key, None)
    if task is not None and not task.done():
        task.cancel()
        _STARTED.pop(key, None)
        return True
    return False


async def _run(scenario: Scenario) -> None:
    key = scenario.key
    steps = sorted(scenario.steps(), key=lambda s: s["at"])
    duration = scenario.duration_seconds()
    run_token = uuid_module.uuid4().hex[:8]
    event_index = 0
    started = utcnow()

    logger.info("simulation '%s' started (%d steps, %ds)", key, len(steps), duration)
    try:
        for step in steps:
            wait = float(step["at"]) - (utcnow() - started).total_seconds()
            if wait > 0:
                await asyncio.sleep(wait)

            specs = step.get("events") or []
            if not specs:
                continue
            async with SessionLocal() as session:
                scenario_row = (
                    await session.execute(
                        select(Scenario).where(Scenario.key == key)
                    )
                ).scalar_one_or_none()
                source = await ensure_source(session, scenario_row) if scenario_row else None
                if source is None:
                    return
                step_at = float(step["at"])
                for spec in specs:
                    event = Event(
                        source_key=f"sim:{key}",
                        source_id=source.id,
                        type=str(spec.get("type", "sim_event")),
                        severity=str(spec.get("severity", "info")),
                        title=str(spec.get("title", "Simulated event")),
                        description=spec.get("description"),
                        lat=spec.get("lat"),
                        lon=spec.get("lon"),
                        occurred_at=utcnow(),
                        confidence=1.0,
                        simulated=True,  # demo marker — filterable flag
                        # run-wide counter: two steps may share the same "at"
                        dedup_key=f"sim:{key}:{run_token}:{event_index}",
                        raw={"simulated_run": run_token, **(spec.get("raw") or {})},
                    )
                    event_index += 1
                    session.add(event)
                scenario_row.run_count += 1
                scenario_row.last_run_at = utcnow()
                await session.commit()

            logger.info("simulation '%s': step @%ds published %d event(s)", key, step_at, len(specs))

        # hold until duration completes (keeps status honest)
        remaining = duration - (utcnow() - started).total_seconds()
        if remaining > 0:
            await asyncio.sleep(remaining)
        logger.info("simulation '%s' finished", key)
    except asyncio.CancelledError:
        logger.info("simulation '%s' stopped by user", key)
        raise
    finally:
        _RUNNING.pop(key, None)
        _STARTED.pop(key, None)
