from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, computed_field, field_serializer

from app.core.time import iso_utc, utcnow


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    name: str
    source_type: str
    enabled: bool
    poll_interval: int | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    last_error_at: datetime | None = None
    consecutive_failures: int = 0

    @field_serializer("last_success_at", "last_error_at")
    def _ser_dt(self, dt: datetime | None) -> str | None:
        return iso_utc(dt) if dt else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def online(self) -> bool:
        if self.last_success_at is None or self.poll_interval is None:
            return False
        return (utcnow() - self.last_success_at).total_seconds() <= max(3 * self.poll_interval, 300)
