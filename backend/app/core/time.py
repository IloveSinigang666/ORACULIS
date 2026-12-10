"""Time helpers.

SQLite's DATETIME storage drops timezone offsets, so we standardize on **naive
UTC datetimes** everywhere in the data layer, and render ISO-8601 with a "Z"
suffix only at the API boundary.
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC 'now' — the canonical clock for the data layer."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc(dt: datetime) -> datetime:
    """Coerce a datetime to naive UTC (aware inputs are converted, naive assumed UTC)."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def iso_utc(dt: datetime) -> str:
    """Render a naive-UTC datetime as ISO-8601 with a 'Z' suffix."""
    return to_utc(dt).replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 string (with or without Z) to naive UTC."""
    text = value.replace("Z", "+00:00")
    return to_utc(datetime.fromisoformat(text))
