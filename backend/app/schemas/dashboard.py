from datetime import datetime

from pydantic import BaseModel, field_serializer

from app.core.time import iso_utc


class DashboardStats(BaseModel):
    events_total: int
    events_24h: int
    sources_total: int
    sources_online: int
    alerts_open: int
    last_event_at: datetime | None = None

    @field_serializer("last_event_at")
    def _ser_dt(self, dt: datetime | None) -> str | None:
        return iso_utc(dt) if dt else None
