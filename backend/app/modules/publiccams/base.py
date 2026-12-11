"""Shared ingest machinery: source registry, normalization, dedupe, probing.

Every adapter returns normalized rows:

    {
      "native_id": "d7-1069",
      "title": ..., "place": ..., "lat": ..., "lon": ...,
      "media_kind": "snapshot" | "hls",
      "still_url": ..., "stream_url": ...| None,
      "refresh_s": 120, "attribution": "Caltrans CCTV",
      "in_service": True,
    }

Rows are upserted as ``source:native_id``. Before inserting a *new* row we
check for an existing camera within ``PUBLICCAM_DEDUPE_M`` metres — the same
pole published by two sources becomes one row with alias entries, never two
bubbles (WorldCam hides 74k such duplicates).
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx
from sqlalchemy import case, func, select

from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models.public_camera import CameraSource, PublicCamera
from app.models.worldcam import Worldcam

logger = logging.getLogger(__name__)

DEDUPE_METRES = 30.0
KM_PER_DEG_LAT = 111.32
STALE_FACTOR = 3  # stale after > refresh_s * 3 without a good frame
_COMMIT_CHUNK = 250  # rows per write transaction (never hold the lock long)

# Ingest is serialized: parallel source sweeps would stack write transactions
# on SQLite and starve each other past busy_timeout.
_INGEST_LOCK = asyncio.Lock()

_PENDING: set[asyncio.Task] = set()


@dataclass
class SourceSpec:
    key: str
    name: str
    licence_kind: str
    attribution: str
    interval_s: int
    fetch: Callable[[httpx.AsyncClient], list[dict]]
    transport: httpx.AsyncBaseTransport | None = None
    enabled: bool = True


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


def _register(spec: SourceSpec) -> SourceSpec:
    REGISTRY[spec.key] = spec
    return spec


# Import adapters so their @register calls run. Keep last to avoid cycles.
def _load_adapters() -> None:
    from app.modules.publiccams import (  # noqa: F401
        caltrans,
        cars511,
        digitraffic,
        tdx,
        tfl,
        wsdot,
    )


REGISTRY: dict[str, SourceSpec] = {}
_load_adapters()


def get_source(key: str) -> SourceSpec | None:
    return REGISTRY.get(key)


# --------------------------------------------------------------------- upsert


async def _dedupe_and_upsert(spec: SourceSpec, rows: list[dict]) -> tuple[int, int]:
    """Upsert rows in short chunked transactions; returns (stored, hidden)."""
    stored = 0
    hidden = 0
    for chunk_start in range(0, len(rows), _COMMIT_CHUNK):
        chunk = rows[chunk_start : chunk_start + _COMMIT_CHUNK]
        async with SessionLocal() as session:
            for row in chunk:
                lat, lon = row["lat"], row["lon"]
                canonical = f"{spec.key}:{row['native_id']}"
                existing = (
                    await session.execute(
                        select(PublicCamera).where(PublicCamera.canonical_id == canonical)
                    )
                ).scalar_one_or_none()

                # Proximity dedupe against our own table (same pole, other source).
                if existing is None:
                    dlat = DEDUPE_METRES / KM_PER_DEG_LAT
                    dlon = DEDUPE_METRES / (KM_PER_DEG_LAT * max(0.05, math.cos(math.radians(lat))))
                    near = (
                        await session.execute(
                            select(PublicCamera)
                            .where(
                                PublicCamera.lat.between(lat - dlat, lat + dlat),
                                PublicCamera.lon.between(lon - dlon, lon + dlon),
                                PublicCamera.source != spec.key,
                            )
                        )
                    ).scalars().all()
                    twin = next(
                        (n for n in near if _haversine_m(lat, lon, n.lat, n.lon) <= DEDUPE_METRES),
                        None,
                    )
                    if twin is not None:
                        aliases = list(twin.aliases or [])
                        aliases.append({"source": spec.key, "id": row["native_id"], "dist_m": round(
                            _haversine_m(lat, lon, twin.lat, twin.lon), 1)})
                        twin.aliases = aliases
                        hidden += 1
                        continue

                if existing is None:
                    session.add(
                        PublicCamera(
                            canonical_id=canonical,
                            source=spec.key,
                            native_id=row["native_id"],
                            title=row["title"][:500],
                            place=(row.get("place") or None),
                            lat=lat,
                            lon=lon,
                            media_kind=row["media_kind"],
                            still_url=row.get("still_url"),
                            stream_url=row.get("stream_url"),
                            refresh_s=row.get("refresh_s", 120),
                            attribution=row.get("attribution") or spec.attribution,
                            status="online" if row.get("in_service", True) else "offline",
                        )
                    )
                else:
                    existing.title = row["title"][:500]
                    existing.place = row.get("place") or None
                    existing.lat = lat
                    existing.lon = lon
                    existing.media_kind = row["media_kind"]
                    existing.still_url = row.get("still_url")
                    existing.stream_url = row.get("stream_url")
                    existing.refresh_s = row.get("refresh_s", 120)
                    existing.attribution = row.get("attribution") or spec.attribution
                    if row.get("in_service") is False:
                        existing.status = "offline"
                    elif existing.status in ("unknown", "offline"):
                        existing.status = "online"
                stored += 1
            await session.commit()
    return stored, hidden


async def _alias_against_windy(spec: SourceSpec, rows: list[dict]) -> int:
    """Record windy:<id> aliases for public cams that share a pole (no hiding)."""
    if not rows:
        return 0
    matched = 0
    async with SessionLocal() as session:
        for row in rows:
            lat, lon = row["lat"], row["lon"]
            dlat = DEDUPE_METRES / KM_PER_DEG_LAT
            dlon = DEDUPE_METRES / (KM_PER_DEG_LAT * max(0.05, math.cos(math.radians(lat))))
            twin = (
                await session.execute(
                    select(Worldcam)
                    .where(
                        Worldcam.lat.between(lat - dlat, lat + dlat),
                        Worldcam.lon.between(lon - dlon, lon + dlon),
                        Worldcam.tracked.is_(False),
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if twin is None:
                continue
            if _haversine_m(lat, lon, float(twin.lat), float(twin.lon)) > DEDUPE_METRES:
                continue
            canonical = f"{spec.key}:{row['native_id']}"
            cam = (
                await session.execute(
                    select(PublicCamera).where(PublicCamera.canonical_id == canonical)
                )
            ).scalar_one_or_none()
            if cam is None:
                continue
            aliases = list(cam.aliases or [])
            entry = {"source": "windy", "id": twin.webcam_id, "dist_m": round(
                _haversine_m(lat, lon, float(twin.lat), float(twin.lon)), 1)}
            if entry not in aliases:
                aliases.append(entry)
                cam.aliases = aliases
                matched += 1
        await session.commit()
    return matched


# ----------------------------------------------------------------- sync cycle


async def _ensure_source_row(session, spec: SourceSpec) -> CameraSource:
    row = (await session.execute(select(CameraSource).where(CameraSource.key == spec.key))).scalar_one_or_none()
    if row is None:
        row = CameraSource(
            key=spec.key,
            name=spec.name,
            licence_kind=spec.licence_kind,
            attribution=spec.attribution,
            enabled=spec.enabled,
            interval_s=spec.interval_s,
        )
        session.add(row)
        await session.flush()
    return row


async def run_source_sync(key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Fetch one source, normalize, dedupe, upsert, and update its stats row.

    Serialized by ``_INGEST_LOCK`` — parallel sweeps would stack SQLite write
    transactions and starve each other.
    """
    spec = get_source(key)
    if spec is None:
        return {"ok": False, "error": f"unknown source '{key}'"}
    if not spec.enabled:
        return {"ok": False, "error": f"source '{key}' is disabled (credentials not configured)"}
    async with _INGEST_LOCK:
        return await _sync_locked(spec, transport=transport)


async def _sync_locked(spec: SourceSpec, *, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    key = spec.key
    started = time.perf_counter()
    error: str | None = None
    stored = hidden = windy_aliases = 0
    try:
        async with httpx.AsyncClient(
            timeout=60, headers={"User-Agent": "ORACULIS/0.1"}, transport=transport or spec.transport
        ) as client:
            rows = await spec.fetch(client)
        stored, hidden = await _dedupe_and_upsert(spec, rows)
        windy_aliases = await _alias_against_windy(spec, rows)
    except Exception as exc:  # noqa: BLE001 - one source failing must not break others
        logger.warning("publiccam source %s sync failed: %s", key, exc)
        error = f"{type(exc).__name__}: {exc}"

    duration_ms = int((time.perf_counter() - started) * 1000)
    async with SessionLocal() as session:
        source_row = await _ensure_source_row(session, spec)
        if error is None:
            counts = (
                await session.execute(
                    select(
                        func.count(),
                        func.sum(case((PublicCamera.status == "online", 1), else_=0)),
                        func.sum(case((PublicCamera.media_kind == "hls", 1), else_=0)),
                    ).where(PublicCamera.source == key)
                )
            ).one()
            source_row.camera_count = int(counts[0] or 0)
            source_row.online_count = int(counts[1] or 0)
            source_row.live_count = int(counts[2] or 0)
            source_row.run_count += 1
            source_row.last_ok_at = utcnow()
            source_row.last_error = None
        else:
            source_row.last_error = error[:500]
            source_row.run_count += 1
        source_row.last_run_at = utcnow()
        source_row.last_duration_ms = duration_ms
        source_row.duplicates_hidden = (source_row.duplicates_hidden or 0) + hidden
        await session.commit()

    logger.info(
        "publiccam source %s: +%d rows (%d dupes hidden, %d windy aliases) in %dms%s",
        key, stored, hidden, windy_aliases, duration_ms, f" error={error}" if error else "",
    )
    return {
        "ok": error is None,
        "source": key,
        "stored": stored,
        "duplicates_hidden": hidden,
        "windy_aliases": windy_aliases,
        "duration_ms": duration_ms,
        "error": error,
    }


async def sync_all_due(*, force: bool = False) -> list[dict]:
    """Sync every enabled source whose interval has elapsed (boot-safe)."""
    results = []
    async with SessionLocal() as session:
        states = {
            row.key: row
            for row in (await session.execute(select(CameraSource))).scalars().all()
        }
    for spec in REGISTRY.values():
        if not spec.enabled:
            continue
        row = states.get(spec.key)
        if not force and row is not None and row.last_run_at is not None:
            elapsed = (utcnow() - row.last_run_at).total_seconds()
            if elapsed < spec.interval_s * 0.9:
                continue
        results.append(await run_source_sync(spec.key))
    return results


async def seed_registry_rows() -> None:
    """Create a CameraSource row for every registered spec (panel visibility).

    Keyed sources that are missing credentials show up disabled with a hint
    instead of silently not existing.
    """
    async with SessionLocal() as session:
        for spec in REGISTRY.values():
            row = await _ensure_source_row(session, spec)
            if not spec.enabled:
                row.enabled = False
                if not row.last_error:
                    row.last_error = "waiting for credentials (see .env.example)"
        await session.commit()


def schedule_sync_all() -> None:
    """Fire-and-forget boot sync (never blocks startup)."""

    async def _run() -> None:
        try:
            await sync_all_due()
        except Exception:  # noqa: BLE001
            logger.exception("publiccam boot sync failed")

    try:
        task = asyncio.get_running_loop().create_task(_run())
    except RuntimeError:
        return
    _PENDING.add(task)
    task.add_done_callback(_PENDING.discard)


# ------------------------------------------------------------------- probing


async def run_probe_cycle(batch: int = 150, *, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Re-check the least-recently-probed cameras: HEAD-ish GET on the still.

    A 200 (or an image-shaped response) marks the cam online; connection errors
    mark it offline; success-but-stale-frame checks move cams to `stale`.
    """
    checked = online = offline = 0
    async with SessionLocal() as session:
        targets = (
            await session.execute(
                select(PublicCamera)
                .where(PublicCamera.still_url.is_not(None))
                .order_by(PublicCamera.stream_checked_at.asc().nulls_first())
                .limit(max(1, batch))
            )
        ).scalars().all()
        ids = [cam.uid for cam in targets]

    for cam in targets:
        ok: bool | None = None
        try:
            async with httpx.AsyncClient(
                timeout=12, headers={"User-Agent": "ORACULIS/0.1"}, transport=transport,
                follow_redirects=True,
            ) as client:
                response = await client.get(cam.still_url)
            ok = (
                response.status_code == 200
                and len(response.content) > 256
                and (
                    response.headers.get("content-type", "").startswith("image/")
                    or response.content[:3] == b"\xff\xd8\xff"
                )
            )
        except Exception:  # noqa: BLE001 - unreachable upstream is a normal result
            ok = False

        now = utcnow()
        async with SessionLocal() as session:
            fresh = (
                await session.execute(select(PublicCamera).where(PublicCamera.uid == cam.uid))
            ).scalar_one_or_none()
            if fresh is None:
                continue
            fresh.stream_checked_at = now
            fresh.stream_ok = ok
            if ok:
                fresh.last_good_frame_at = now
                fresh.status = "online"
                online += 1
            else:
                fresh.status = "offline"
                offline += 1
            stale_cutoff = now.timestamp() - STALE_FACTOR * max(fresh.refresh_s, 60)
            if ok and fresh.last_good_frame_at and fresh.last_good_frame_at.timestamp() < stale_cutoff:
                fresh.status = "stale"
            await session.commit()
        checked += 1

    return {"checked": checked, "online": online, "offline": offline}
