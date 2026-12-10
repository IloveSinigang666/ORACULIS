"""Cyber asset availability monitoring (#88, #89).

TCP connect checks per asset (asyncio sockets — no scanning: only assets the
operator registered). Emits asset_up / asset_down events on transitions and
keeps latency stats. Events flow through the normal bus pipeline.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time
import uuid as uuid_module
from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models.cyber import CyberAsset
from app.models.event import Event

logger = logging.getLogger(__name__)

_CONNECT_TIMEOUT = 3.0
_TRANSIENT_TTL_HOURS = 24


async def _check_port(host: str, port: int) -> tuple[bool, float | None]:
    """TCP connect probe. Returns (reachable, latency_ms)."""
    start = time.monotonic()
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=_CONNECT_TIMEOUT
        )
        writer.close()
        await writer.wait_closed()
        return True, round((time.monotonic() - start) * 1000, 1)
    except Exception:  # noqa: BLE001
        return False, None


async def _check_asset(asset: CyberAsset) -> tuple[bool, float | None, str | None]:
    ports = [int(p) for p in (asset.ports or []) if str(p).strip().lstrip("-").isdigit()]
    if not ports:
        ports = [80]
    # Asset is "up" if any monitored port answers.
    results = await asyncio.gather(*[_check_port(asset.host, p) for p in ports])
    up = any(ok for ok, _ in results)
    latency = next((lat for ok, lat in results if ok), None)
    error = None if up else f"no response on ports {ports}"
    return up, latency, error


async def _persist_asset_check(asset_id, up: bool, latency: float | None, error: str | None) -> None:
    from app.modules.vision.persist import persist_camera_events  # same persist path

    await persist_camera_events(asset_id, [], status="online" if up else "offline", last_error=error)


async def run_monitor_cycle() -> int:
    """One monitoring pass over all enabled assets. Returns transitions emitted."""
    now = utcnow()
    async with SessionLocal() as session:
        assets = (
            await session.execute(select(CyberAsset).where(CyberAsset.enabled.is_(True)))
        ).scalars().all()
        if not assets:
            return 0

        checks = await asyncio.gather(*[_check_asset(a) for a in assets])

        transitions = 0
        for asset, (up, latency, error) in zip(assets, checks):
            previous = asset.status
            asset.status = "online" if up else "offline"
            asset.latency_ms = latency
            asset.last_checked_at = now
            if up:
                asset.last_up_at = now
                asset.last_error = None
            else:
                asset.last_error = (error or "")[:500]

            if previous != asset.status and previous != "unknown":
                transitions += 1
                spec = {
                    "type": "asset_up" if up else "asset_down",
                    "severity": "info" if up else ("critical" if asset.criticality == "critical" else "moderate"),
                    "title": f"{asset.name} is {asset.status.upper()}",
                    "description": error or f"Host {asset.host} reachable (latency {latency} ms).",
                    "raw": {"asset_id": str(asset.id), "host": asset.host, "latency_ms": latency},
                }
                session.add(
                    Event(
                        source_key="cyber-monitor",
                        type=spec["type"],
                        severity=spec["severity"],
                        title=spec["title"],
                        description=spec["description"],
                        occurred_at=now,
                        confidence=0.95,
                        dedup_key=f"cyber:{asset.key}:{spec['type']}:{int(now.timestamp() // 300)}",
                        raw=spec["raw"],
                    )
                )
        await session.commit()
        return transitions
