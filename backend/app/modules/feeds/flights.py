"""OpenSky Network flight feed (feature #57).

Anonymous access: https://opensky-network.org/ — polls aircraft states within
a bounding box and emits an aggregated `airspace_activity` event per cycle
(individual aircraft are not persisted; sample in `raw`).

Anonymous rate limits are modest (see docs), so the default interval is 900s.
"""

import logging

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.time import utcnow
from app.models.event import Event
from app.modules.feeds.base import FeedCollector

logger = logging.getLogger(__name__)

API_URL = "https://opensky-network.org/api/states/all"
SAMPLE_SIZE = 40


class FlightFeed(FeedCollector):
    key = "opensky"
    name = "OpenSky Network (anonymous)"
    source_type = "public"
    interval_setting = "feed_flight_interval"

    async def collect(self, session: AsyncSession) -> list[Event]:
        lamin, lomin, lamax, lomax = settings.opensky_bbox_tuple
        params = {"lamin": lamin, "lomin": lomin, "lamax": lamax, "lomax": lomax}

        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.get(API_URL, params=params)
            if response.status_code in (429, 403):
                # Anonymous quota exhausted — surface as feed error, retry next cycle.
                response.raise_for_status()
            response.raise_for_status()
            data = response.json()

        states = data.get("states") or []
        # state vector indexes: 0 icao24, 1 callsign, 2 origin_country,
        # 5 lon, 6 lat, 7 baro_altitude, 8 on_ground, 9 velocity (m/s)
        airborne = [s for s in states if s and not s[8] and s[5] is not None and s[6] is not None]
        sample = [
            {
                "icao24": s[0],
                "callsign": (s[1] or "").strip(),
                "origin_country": s[2],
                "lon": s[5],
                "lat": s[6],
                "altitude_m": s[7],
                "velocity_ms": s[9],
            }
            for s in airborne[:SAMPLE_SIZE]
        ]

        now = utcnow()
        poll_bucket = int(now.timestamp() // max(self.interval, 1))
        center_lat = (lamin + lamax) / 2
        center_lon = (lomin + lomax) / 2

        return [
            Event(
                source_key=self.key,
                type="airspace_activity",
                severity="info",
                title=f"{len(airborne)} aircraft tracked in monitored airspace",
                description=f"Aggregate snapshot of public flight activity "
                f"(bbox {lamin},{lomin} to {lamax},{lomax}).",
                lat=center_lat,
                lon=center_lon,
                occurred_at=now,
                confidence=0.8,
                dedup_key=f"opensky:{poll_bucket}",
                raw={"count": len(airborne), "total_reported": len(states), "sample": sample},
            )
        ]
