"""Windy Webcams catalog sync (world camera catalog).

The Windy Webcams API v3 (https://api.windy.com) exposes ~67k public webcams
with coordinates, live thumbnails and embed players, with two hard limits:

- ``offset`` caps out at ~1000 rows per query (``limit`` max 50),
- ``nearby`` (lat,lon,radius) accepts radii of at most 250 km.

A single paged pull therefore cannot enumerate the catalog. This module builds
full coverage with a **budgeted quadtree sweep**:

1. **Seed** — the globally most-viewed cams (``orderby=viewCount``, first
   ~1050 rows, 21 requests) so the globe is populated within seconds.
2. **Cells** — the globe is a lat/lon rectangle tree (``WorldcamCell``).
   Rectangles with a half-diagonal > 250 km subdivide for free (pure
   geometry); smaller ones are queried via a circumscribing ``nearby`` circle.
   A cell with > 1000 cams subdivides further; only metro-dense cells deeper
   than the minimum span are force-paged (top-1050).

Each cycle spends at most ``ORACULIS_WINDY_SYNC_BUDGET`` HTTP requests, so the
catalog converges to full coverage across cycles and refreshes daily after.
"""

import asyncio
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models.worldcam import Worldcam, WorldcamCell

logger = logging.getLogger(__name__)

API_URL = "https://api.windy.com/webcams/api/v3/webcams"
PAGE_SIZE = 50
OFFSET_CAP = 1000  # Windy rejects offsets above ~1000
RADIUS_CAP_KM = 250.0  # Windy rejects nearby radius > 250
MIN_SPAN_KM = 30.0  # below this a cell is never subdivided further
KM_PER_DEG_LAT = 111.32
SEED_PAGES = OFFSET_CAP // PAGE_SIZE + 1  # offsets 0..1000 step 50

# Population-density priors: cells near these metros are swept first so the
# visible globe fills up quickly instead of starting in the Pacific.
METROS: list[tuple[str, float, float]] = [
    ("London", 51.5, -0.12), ("Paris", 48.85, 2.35), ("Madrid", 40.42, -3.7),
    ("Rome", 41.9, 12.5), ("Berlin", 52.52, 13.4), ("Amsterdam", 52.37, 4.9),
    ("Stockholm", 59.33, 18.07), ("Oslo", 59.91, 10.75), ("Helsinki", 60.17, 24.94),
    ("Warsaw", 52.23, 21.01), ("Vienna", 48.21, 16.37), ("Zurich", 47.37, 8.54),
    ("Lisbon", 38.72, -9.14), ("Athens", 37.98, 23.73), ("Istanbul", 41.01, 28.98),
    ("Moscow", 55.76, 37.62), ("Dubai", 25.2, 55.27), ("Cairo", 30.04, 31.24),
    ("Lagos", 6.52, 3.38), ("Nairobi", -1.29, 36.82), ("Johannesburg", -26.2, 28.05),
    ("Mumbai", 19.08, 72.88), ("Delhi", 28.61, 77.21), ("Bangkok", 13.76, 100.5),
    ("Singapore", 1.35, 103.82), ("Jakarta", -6.21, 106.85), ("Manila", 14.6, 120.98),
    ("Hong Kong", 22.32, 114.17), ("Seoul", 37.57, 126.98), ("Tokyo", 35.68, 139.69),
    ("Beijing", 39.9, 116.41), ("Shanghai", 31.23, 121.47), ("Sydney", -33.87, 151.21),
    ("Auckland", -36.85, 174.76), ("Honolulu", 21.31, -157.86), ("Anchorage", 61.22, -149.9),
    ("Vancouver", 49.28, -123.12), ("San Francisco", 37.77, -122.42), ("Los Angeles", 34.05, -118.24),
    ("Denver", 39.74, -104.99), ("Chicago", 41.88, -87.63), ("Toronto", 43.65, -79.38),
    ("New York", 40.71, -74.01), ("Miami", 25.76, -80.19), ("Mexico City", 19.43, -99.13),
    ("Bogota", 4.71, -74.07), ("Lima", -12.05, -77.04), ("Santiago", -33.45, -70.67),
    ("Sao Paulo", -23.55, -46.63), ("Buenos Aires", -34.6, -58.38),
]


@dataclass
class CycleResult:
    requests_used: int = 0
    cams_upserted: int = 0
    cells_done: int = 0
    cells_pending: int = 0
    aborted: str | None = None


@dataclass
class SyncState:
    running: bool = False
    last_started_at: datetime | None = None
    last_finished_at: datetime | None = None
    last_result: CycleResult = field(default_factory=CycleResult)


class WindyClient:
    """Thin async client for the Windy Webcams API (transport injectable for tests)."""

    def __init__(self, api_key: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self._api_key = api_key or settings.windy_api_key
        self._transport = transport

    async def fetch_page(
        self,
        *,
        offset: int = 0,
        lat: float | None = None,
        lon: float | None = None,
        radius: float | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "limit": PAGE_SIZE,
            "offset": offset,
            "include": "location,images,player",
        }
        if lat is not None and lon is not None and radius is not None:
            # The API rejects decimal radii ("Invalid nearby string").
            params["nearby"] = f"{lat:.4f},{lon:.4f},{int(round(radius))}"
        headers = {"x-windy-api-key": self._api_key}
        async with httpx.AsyncClient(timeout=30, transport=self._transport) as client:
            response = await client.get(API_URL, params=params, headers=headers)
            if response.status_code == 429:
                raise RateLimited("Windy API rate limit hit")
            response.raise_for_status()
            return response.json()


class RateLimited(Exception):
    pass


def _span_km(lat_min: float, lat_max: float, lon_min: float, lon_max: float) -> tuple[float, float]:
    lat_span = abs(lat_max - lat_min) * KM_PER_DEG_LAT
    mid_lat = (lat_min + lat_max) / 2
    lon_span = abs(lon_max - lon_min) * KM_PER_DEG_LAT * max(0.05, math.cos(math.radians(mid_lat)))
    return lat_span, lon_span


def _half_diag_km(cell: WorldcamCell) -> float:
    lat_span, lon_span = _span_km(cell.lat_min, cell.lat_max, cell.lon_min, cell.lon_max)
    return math.hypot(lat_span / 2, lon_span / 2)


def _split_cell(cell: WorldcamCell) -> list[WorldcamCell]:
    """Quadtree split along the larger dimension (children are disjoint)."""
    lat_mid = (cell.lat_min + cell.lat_max) / 2
    lon_mid = (cell.lon_min + cell.lon_max) / 2
    lat_span, lon_span = _span_km(cell.lat_min, cell.lat_max, cell.lon_min, cell.lon_max)

    def child(la0: float, la1: float, lo0: float, lo1: float) -> WorldcamCell:
        return WorldcamCell(
            lat_min=round(la0, 6), lat_max=round(la1, 6),
            lon_min=round(lo0, 6), lon_max=round(lo1, 6),
            depth=cell.depth + 1, status="pending",
        )

    if lat_span >= lon_span:
        return [child(cell.lat_min, lat_mid, cell.lon_min, cell.lon_max),
                child(lat_mid, cell.lat_max, cell.lon_min, cell.lon_max)]
    return [child(cell.lat_min, cell.lat_max, cell.lon_min, lon_mid),
            child(cell.lat_min, cell.lat_max, lon_mid, cell.lon_max)]


def _terminal_cells(cell: WorldcamCell) -> list[WorldcamCell]:
    """Subdivide in memory until every descendant fits one query window.

    Avoids one DB commit per split level: the globe root decomposes into
    ~2k queryable cells in a single insert.
    """
    frontier = [cell]
    leaves: list[WorldcamCell] = []
    guard = 0
    while frontier:
        guard += 1
        if guard > 200_000:  # paranoia stop — should never trigger
            leaves.extend(frontier)
            break
        current = frontier.pop()
        if _half_diag_km(current) > RADIUS_CAP_KM:
            frontier.extend(_split_cell(current))
        else:
            leaves.append(current)
    return leaves


def _nearest_metro(cell: WorldcamCell) -> tuple[int, float]:
    """(metro index, distance km) of the closest prior to the cell center."""
    lat = (cell.lat_min + cell.lat_max) / 2
    lon = (cell.lon_min + cell.lon_max) / 2
    best_idx, best = 0, 1e18
    for idx, (_, mlat, mlon) in enumerate(METROS):
        dlat = (mlat - lat) * KM_PER_DEG_LAT
        dlon = ((mlon - lon + 180) % 360 - 180) * KM_PER_DEG_LAT * math.cos(math.radians((lat + mlat) / 2))
        d = math.hypot(dlat, dlon)
        if d < best:
            best_idx, best = idx, d
    return best_idx, best


def _metro_distance(cell: WorldcamCell) -> float:
    return _nearest_metro(cell)[1]


def _round_robin_cells(cells: list[WorldcamCell]) -> list[WorldcamCell]:
    """Order cells so each metro region is visited in turn before any region
    is exhausted (cells are sorted by distance *within* their metro bucket,
    then the buckets are interleaved)."""
    from collections import defaultdict

    buckets: dict[int, list[tuple[float, int, WorldcamCell]]] = defaultdict(list)
    for cell in cells:
        idx, dist = _nearest_metro(cell)
        buckets[idx].append((dist, cell.id or 0, cell))
    for bucket in buckets.values():
        bucket.sort(key=lambda item: (item[0], item[1]))
    ordered: list[WorldcamCell] = []
    rank = 0
    while any(rank < len(bucket) for bucket in buckets.values()):
        for idx in sorted(buckets):
            bucket = buckets[idx]
            if rank < len(bucket):
                ordered.append(bucket[rank][2])
        rank += 1
    return ordered


def _parse_webcam(raw: dict[str, Any], now: datetime) -> Worldcam | None:
    """Normalize one Windy webcam payload into a catalog row."""
    webcam_id = raw.get("webcamId")
    location = raw.get("location") or {}
    lat, lon = location.get("latitude"), location.get("longitude")
    if webcam_id is None or lat is None or lon is None:
        return None
    images = (raw.get("images") or {}).get("current") or {}
    player = raw.get("player") or {}
    updated = raw.get("lastUpdatedOn")
    parsed_updated: datetime | None = None
    if updated:
        try:
            parsed_updated = datetime.fromisoformat(str(updated).replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            parsed_updated = None
    return Worldcam(
        webcam_id=int(webcam_id),
        title=(raw.get("title") or "Untitled cam")[:500],
        city=location.get("city"),
        region=location.get("region"),
        country=location.get("country"),
        country_code=location.get("country_code"),
        lat=float(lat),
        lon=float(lon),
        status=raw.get("status"),
        view_count=int(raw.get("viewCount") or 0),
        thumbnail_url=images.get("thumbnail"),
        preview_url=images.get("preview"),
        player_url=player.get("day") or player.get("lifetime"),
        last_updated_on=parsed_updated,
        synced_at=now,
    )


class CatalogSync:
    """Background catalog sweep with a per-cycle request budget."""

    def __init__(self) -> None:
        self.state = SyncState()
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ api

    async def run_cycle(self, budget: int | None = None) -> CycleResult:
        """Run one sweep cycle: refresh the global seed, then sweep cells."""
        if not settings.windy_api_key:
            return CycleResult(aborted="no API key")
        if self.state.running:
            return CycleResult(aborted="already running")

        async with self._lock:
            self.state.running = True
            self.state.last_started_at = utcnow()
            result = CycleResult()
            try:
                async with SessionLocal() as session:
                    await self._ensure_root_cell(session)
                    await session.commit()

                client = WindyClient()
                result = await self._seed(client, result)
                if result.aborted is None:
                    result = await self._sweep_cells(client, result, budget or settings.windy_sync_budget)
            except Exception as exc:  # noqa: BLE001 - sync must never crash the app
                logger.exception("worldcam sync cycle failed")
                result.aborted = f"{type(exc).__name__}: {exc}"
            finally:
                result.cells_pending = await self._pending_count()
                self.state.running = False
                self.state.last_finished_at = utcnow()
                self.state.last_result = result
            if result.aborted:
                logger.warning("worldcam sync cycle aborted: %s", result.aborted)
            logger.info(
                "worldcam sync cycle: %d requests, +%d cams, %d cells done, %d cells pending%s",
                result.requests_used, result.cams_upserted, result.cells_done,
                result.cells_pending, f", aborted={result.aborted}" if result.aborted else "",
            )
            return result

    # --------------------------------------------------------------- stages

    async def _ensure_root_cell(self, session: AsyncSession) -> None:
        count = (await session.execute(select(func.count()).select_from(WorldcamCell))).scalar_one()
        if count == 0:
            session.add(WorldcamCell(lat_min=-90, lat_max=90, lon_min=-180, lon_max=180))
            logger.info("worldcam sync: seeded root cell")

    async def _seed(self, client: WindyClient, result: CycleResult) -> CycleResult:
        """Refresh the globally most-viewed cams (globe is never empty)."""
        now = utcnow()
        batch: list[Worldcam] = []
        for page in range(SEED_PAGES):
            try:
                data = await client.fetch_page(offset=page * PAGE_SIZE)
            except RateLimited:
                result.aborted = "rate limited during seed"
                return result
            except httpx.HTTPError as exc:
                logger.warning("worldcam seed page %d failed: %s", page, exc)
                continue
            result.requests_used += 1
            for raw in data.get("webcams") or []:
                cam = _parse_webcam(raw, now)
                if cam is not None:
                    batch.append(cam)
            if len(batch) >= 200 or page == SEED_PAGES - 1:
                result.cams_upserted += await self._upsert(batch)
                batch = []
        return result

    async def _next_pending_cell(self) -> WorldcamCell | None:
        """Pick the next pending cell (metro round-robin). Short transaction:
        never held across an HTTP fetch (SQLite lock upgrade deadlocks)."""
        async with SessionLocal() as session:
            cells = (
                await session.execute(
                    select(WorldcamCell).where(WorldcamCell.status == "pending")
                )
            ).scalars().all()
            if not cells:
                return None
            cell = _round_robin_cells(cells)[0]
            session.expunge(cell)
            return cell

    async def _replace_with_children(self, cell: WorldcamCell) -> None:
        """Free subdivision: swap a too-large cell for its disjoint children."""
        async with SessionLocal() as session:
            for child in _split_cell(cell):
                session.add(child)
            stored = await session.get(WorldcamCell, cell.id)
            if stored is not None:
                await session.delete(stored)
            await session.commit()

    async def _mark_cell_done(self, cell: WorldcamCell, total: int) -> None:
        async with SessionLocal() as session:
            stored = await session.get(WorldcamCell, cell.id)
            if stored is not None:
                stored.status, stored.synced_at, stored.total = "done", utcnow(), total
                await session.commit()

    async def _sweep_cells(self, client: WindyClient, result: CycleResult, budget: int) -> CycleResult:
        consecutive_failures = 0
        while result.requests_used < budget:
            cell = await self._next_pending_cell()
            if cell is None:
                break

            if _half_diag_km(cell) > RADIUS_CAP_KM:
                # Pure geometry: free subdivision, no API request.
                await self._replace_with_children(cell)
                continue

            lat = (cell.lat_min + cell.lat_max) / 2
            lon = (cell.lon_min + cell.lon_max) / 2
            radius = min(RADIUS_CAP_KM, _half_diag_km(cell))
            try:
                data = await client.fetch_page(lat=lat, lon=lon, radius=radius)
            except RateLimited:
                result.aborted = "rate limited during sweep"
                return result
            except httpx.HTTPError as exc:
                logger.warning("worldcam cell %s query failed: %s", cell.id, exc)
                consecutive_failures += 1
                if consecutive_failures >= 5:
                    result.aborted = "5 consecutive request failures"
                    return result
                continue
            consecutive_failures = 0
            result.requests_used += 1

            total = int(data.get("total") or 0)
            lat_span, lon_span = _span_km(cell.lat_min, cell.lat_max, cell.lon_min, cell.lon_max)

            if total == 0:
                await self._mark_cell_done(cell, total)
                result.cells_done += 1
            elif total <= OFFSET_CAP or (lat_span <= MIN_SPAN_KM and lon_span <= MIN_SPAN_KM):
                upserted = await self._page_cell(
                    client, cell, lat, lon, radius, total, result, budget
                )
                result.cams_upserted += upserted
                await self._mark_cell_done(cell, total)
                result.cells_done += 1
            else:
                # Dense cell: subdivide further (children are disjoint).
                await self._replace_with_children(cell)
        return result

    async def _page_cell(
        self,
        client: WindyClient,
        cell: WorldcamCell,
        lat: float,
        lon: float,
        radius: float,
        total: int,
        result: CycleResult,
        budget: int,
    ) -> int:
        """Page one enumerable cell fully (up to the offset cap).

        Each page is fetched with no transaction open, then upserted in its
        own short session — SQLite write locks are held for milliseconds.
        """
        now = utcnow()
        upserted = 0
        max_offset = min(total - 1, OFFSET_CAP)
        for offset in range(0, max_offset + 1, PAGE_SIZE):
            if result.requests_used >= budget * 1.25:
                break  # keep page bursts bounded even inside one cell
            try:
                data = await client.fetch_page(lat=lat, lon=lon, radius=radius, offset=offset)
            except RateLimited:
                result.aborted = "rate limited while paging cell"
                break
            except httpx.HTTPError as exc:
                logger.warning("worldcam cell %s page %d failed: %s", cell.id, offset, exc)
                continue
            result.requests_used += 1
            batch = [
                cam for raw in (data.get("webcams") or [])
                if (cam := _parse_webcam(raw, now)) is not None
            ]
            upserted += await self._upsert(batch)
        return upserted

    async def _upsert(self, cams: list[Worldcam], session: AsyncSession | None = None) -> int:
        if not cams:
            return 0
        owned = session is None
        if owned:
            session = SessionLocal()
        try:
            values = [
                {
                    "webcam_id": c.webcam_id, "title": c.title, "city": c.city,
                    "region": c.region, "country": c.country, "country_code": c.country_code,
                    "lat": c.lat, "lon": c.lon, "status": c.status,
                    "view_count": c.view_count, "thumbnail_url": c.thumbnail_url,
                    "preview_url": c.preview_url, "player_url": c.player_url,
                    "last_updated_on": c.last_updated_on, "synced_at": c.synced_at,
                }
                for c in cams
            ]
            stmt = sqlite_insert(Worldcam).values(values)
            stmt = stmt.on_conflict_do_update(
                index_elements=[Worldcam.webcam_id],
                set_={
                    "title": stmt.excluded.title, "city": stmt.excluded.city,
                    "region": stmt.excluded.region, "country": stmt.excluded.country,
                    "country_code": stmt.excluded.country_code, "lat": stmt.excluded.lat,
                    "lon": stmt.excluded.lon, "status": stmt.excluded.status,
                    "view_count": stmt.excluded.view_count,
                    "thumbnail_url": stmt.excluded.thumbnail_url,
                    "preview_url": stmt.excluded.preview_url,
                    "player_url": stmt.excluded.player_url,
                    "last_updated_on": stmt.excluded.last_updated_on,
                    "synced_at": stmt.excluded.synced_at,
                },
            )
            await session.execute(stmt)
            if owned:
                await session.commit()
            return len(cams)
        finally:
            if owned:
                await session.close()

    async def _pending_count(self) -> int:
        async with SessionLocal() as session:
            return (
                await session.execute(
                    select(func.count()).select_from(WorldcamCell).where(WorldcamCell.status == "pending")
                )
            ).scalar_one()


# Module-level singleton shared by the scheduler and the API.
catalog_sync = CatalogSync()


async def run_sync_job() -> None:
    """Scheduled entry point (daily) and manual trigger target."""
    if not settings.windy_sync_enabled:
        return
    await catalog_sync.run_cycle()
