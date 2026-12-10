"""Universal intelligence event model.

Every earthquake, weather observation, airspace aggregate, alert, and
(later) camera/cyber/simulation item is an Event row. See docs/architecture.md §4.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    Uuid,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base

# Event types whose entries are transient and garbage-collected by the
# maintenance worker (they are "latest state", not durable history).
TRANSIENT_EVENT_TYPES: tuple[str, ...] = ("airspace_activity", "weather_observation")


class Event(Base):
    """Universal intelligence event."""

    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_key: Mapped[str] = mapped_column(String(64), index=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )

    type: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True, default="info")
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    lat: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)

    occurred_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Demo/simulation marker — filterable flag only, no other behavior attached.
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)

    # Duplicate detection (feature #131): collector-supplied natural key.
    dedup_key: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)

    raw: Mapped[dict | None] = mapped_column(JSON, nullable=True)


_FTS_DDL = [
    # External-content FTS5 index over events (feature #128)
    "CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5("
    "title, description, content='events', content_rowid='rowid')",
    """CREATE TRIGGER IF NOT EXISTS events_fts_ai AFTER INSERT ON events BEGIN
        INSERT INTO events_fts(rowid, title, description)
        VALUES (new.rowid, new.title, new.description);
    END""",
    """CREATE TRIGGER IF NOT EXISTS events_fts_ad AFTER DELETE ON events BEGIN
        INSERT INTO events_fts(events_fts, rowid, title, description)
        VALUES ('delete', old.rowid, old.title, old.description);
    END""",
    """CREATE TRIGGER IF NOT EXISTS events_fts_au AFTER UPDATE ON events BEGIN
        INSERT INTO events_fts(events_fts, rowid, title, description)
        VALUES ('delete', old.rowid, old.title, old.description);
        INSERT INTO events_fts(rowid, title, description)
        VALUES (new.rowid, new.title, new.description);
    END""",
]


@event.listens_for(Event.__table__, "after_create")
def _create_fts(target, connection, **kw) -> None:
    """Create the FTS5 index + sync triggers when the events table is created."""
    for ddl in _FTS_DDL:
        connection.execute(text(ddl))
