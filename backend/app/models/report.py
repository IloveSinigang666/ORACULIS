"""Generated intelligence reports (feature #74) + event feedback (#80)."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class Report(Base):
    """An AI- or template-generated intelligence report."""

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(255))
    # "ollama" | "template"
    engine: Mapped[str] = mapped_column(String(16), default="template")
    # Filters used to build the report (type, severity, since_hours, ...)
    params: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    event_count: Mapped[int] = mapped_column(default=0)
    content_md: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class EventFeedback(Base):
    """Analyst feedback on events — feeds false-positive evaluation (#80)."""

    __tablename__ = "event_feedback"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    useful: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
