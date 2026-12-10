from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer

from app.core.time import iso_utc


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_id: UUID
    event_id: UUID | None = None
    severity: str
    message: str
    acknowledged: bool
    created_at: datetime

    @field_serializer("created_at")
    def _ser_dt(self, dt: datetime) -> str:
        return iso_utc(dt)
