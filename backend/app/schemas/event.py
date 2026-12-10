from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer

from app.core.time import iso_utc


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_key: str
    type: str
    severity: str
    title: str
    description: str | None = None
    lat: float | None = None
    lon: float | None = None
    occurred_at: datetime
    ingested_at: datetime
    confidence: float | None = None
    simulated: bool = False
    raw: Any | None = None

    @field_serializer("occurred_at", "ingested_at")
    def _ser_dt(self, dt: datetime) -> str:
        return iso_utc(dt)


class EventList(BaseModel):
    total: int
    items: list[EventOut]
