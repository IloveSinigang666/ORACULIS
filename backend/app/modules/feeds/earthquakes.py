"""USGS Earthquake Hazards feed (feature #60).

Public GeoJSON feed, no API key: https://earthquake.usgs.gov/
"""

import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import severity_from_magnitude
from app.models.event import Event
from app.modules.feeds.base import FeedCollector

logger = logging.getLogger(__name__)

FEED_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"


class EarthquakeFeed(FeedCollector):
    key = "usgs"
    name = "USGS Earthquake Hazards Program"
    source_type = "public"
    interval_setting = "feed_earthquake_interval"

    async def collect(self, session: AsyncSession) -> list[Event]:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(FEED_URL)
            response.raise_for_status()
            data = response.json()

        events: list[Event] = []
        for feature in data.get("features", []):
            props = feature.get("properties") or {}
            geometry = feature.get("geometry") or {}
            coords = geometry.get("coordinates") or [None, None, None]
            lon, lat = coords[0], coords[1]
            depth_km = coords[2] if len(coords) > 2 else None

            mag = props.get("mag") or 0.0
            occurred_ms = props.get("time")
            occurred_at = (
                datetime.fromtimestamp(occurred_ms / 1000, tz=timezone.utc).replace(tzinfo=None)
                if occurred_ms
                else datetime.now(timezone.utc).replace(tzinfo=None)
            )

            events.append(
                Event(
                    source_key=self.key,
                    type="earthquake",
                    severity=severity_from_magnitude(float(mag)),
                    title=props.get("title") or "Earthquake",
                    description=f"Magnitude {mag:g} — {props.get('place') or 'unknown location'}"
                    + (f" (depth {depth_km:g} km)" if depth_km is not None else ""),
                    lat=lat,
                    lon=lon,
                    occurred_at=occurred_at,
                    confidence=0.9,
                    dedup_key=f"usgs:{feature.get('id')}",
                    raw={
                        "magnitude": mag,
                        "depth_km": depth_km,
                        "place": props.get("place"),
                        "url": props.get("url"),
                        "tsunami": props.get("tsunami"),
                    },
                )
            )
        return events
