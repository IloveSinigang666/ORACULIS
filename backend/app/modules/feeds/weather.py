"""Open-Meteo weather feed (feature #59).

Free, no API key: https://open-meteo.com/ — polls current conditions for a
fixed set of reference cities and emits:

- `weather` events when conditions are notable (severe codes, strong winds),
- `weather_observation` info events at most once per hour per city
  (transient — garbage-collected by the maintenance worker).
"""

import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.models.event import Event
from app.modules.feeds.base import FeedCollector

logger = logging.getLogger(__name__)

API_URL = "https://api.open-meteo.com/v1/forecast"

CITIES: list[tuple[str, float, float]] = [
    ("Tokyo", 35.68, 139.69),
    ("Delhi", 28.61, 77.21),
    ("Shanghai", 31.23, 121.47),
    ("Sao Paulo", -23.55, -46.63),
    ("Cairo", 30.04, 31.24),
    ("Mexico City", 19.43, -99.13),
    ("New York", 40.71, -74.01),
    ("London", 51.51, -0.13),
    ("Paris", 48.86, 2.35),
    ("Moscow", 55.76, 37.62),
    ("Jakarta", -6.21, 106.85),
    ("Sydney", -33.87, 151.21),
]

WMO_DESCRIPTIONS: dict[int, str] = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
}

SEVERE_CODES = {65, 67, 75, 82, 86, 95, 96, 99}


def _classify(code: int, wind_kmh: float, gust_kmh: float, precipitation_mm: float) -> tuple[str, bool]:
    """Return (severity, notable). Notable conditions become `weather` events."""
    if gust_kmh >= 120 or code == 99:
        return "severe", True
    if code in SEVERE_CODES or wind_kmh >= 60 or gust_kmh >= 90 or precipitation_mm >= 10:
        return "moderate", True
    if wind_kmh >= 40 or precipitation_mm >= 4:
        return "minor", True
    return "info", False


class WeatherFeed(FeedCollector):
    key = "open-meteo"
    name = "Open-Meteo Weather"
    source_type = "public"
    interval_setting = "feed_weather_interval"

    async def collect(self, session: AsyncSession) -> list[Event]:
        lats = ",".join(str(lat) for _, lat, _ in CITIES)
        lons = ",".join(str(lon) for _, _, lon in CITIES)
        params = {
            "latitude": lats,
            "longitude": lons,
            "current": "temperature_2m,precipitation,weather_code,wind_speed_10m,wind_gusts_10m",
            "timezone": "UTC",
        }
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(API_URL, params=params)
            response.raise_for_status()
            data = response.json()

        results = data if isinstance(data, list) else [data]
        now = utcnow()
        hour_bucket = int(now.timestamp() // 3600)
        half_hour_bucket = int(now.timestamp() // 1800)

        events: list[Event] = []
        for city, entry in zip(CITIES, results):
            name, lat, lon = city
            current = (entry or {}).get("current") or {}
            if not current:
                continue

            code = int(current.get("weather_code") or 0)
            wind = float(current.get("wind_speed_10m") or 0.0)
            gusts = float(current.get("wind_gusts_10m") or 0.0)
            precip = float(current.get("precipitation") or 0.0)
            temp = current.get("temperature_2m")
            description = WMO_DESCRIPTIONS.get(code, f"weather code {code}")

            severity, notable = _classify(code, wind, gusts, precip)

            if notable:
                events.append(
                    Event(
                        source_key=self.key,
                        type="weather",
                        severity=severity,
                        title=f"{name}: {description}",
                        description=f"{temp:g} C, wind {wind:g} km/h (gusts {gusts:g}), "
                        f"precipitation {precip:g} mm",
                        lat=lat,
                        lon=lon,
                        occurred_at=now,
                        confidence=0.85,
                        dedup_key=f"open-meteo:{name.lower().replace(' ', '-')}:{half_hour_bucket}",
                        raw={"weather_code": code, "wind_kmh": wind, "gusts_kmh": gusts,
                             "precipitation_mm": precip, "temperature_c": temp},
                    )
                )

            # Hourly observation per city keeps the map alive without flooding.
            events.append(
                Event(
                    source_key=self.key,
                    type="weather_observation",
                    severity="info",
                    title=f"{name}: {description}",
                    description=f"{temp:g} C, wind {wind:g} km/h",
                    lat=lat,
                    lon=lon,
                    occurred_at=now,
                    confidence=0.85,
                    dedup_key=f"open-meteo:obs:{name.lower().replace(' ', '-')}:{hour_bucket}",
                    raw={"weather_code": code, "temperature_c": temp, "wind_kmh": wind},
                )
            )
        return events
