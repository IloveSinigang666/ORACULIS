"""Simulation engine models (Module 11 — features #143-#152)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class Scenario(Base):
    """A simulation script: timed steps that publish synthetic events.

    `script` shape:
    {
      "duration_seconds": 120,
      "steps": [
        {"at": 0,   "events": [ {type, severity, title, description, lat, lon, raw?} ]},
        {"at": 10,  "events": [...]},
        ...
      ]
    }
    Every published event gets simulated=True and source_key "sim:<key>".
    """

    __tablename__ = "scenarios"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # builtin scenarios cannot be deleted
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    script: Mapped[dict] = mapped_column(JSON)
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def duration_seconds(self) -> int:
        try:
            return max(1, int(self.script.get("duration_seconds", 60)))
        except (AttributeError, TypeError, ValueError):
            return 60

    def steps(self) -> list[dict[str, Any]]:
        steps = self.script.get("steps", []) if isinstance(self.script, dict) else []
        return [s for s in steps if isinstance(s, dict) and "at" in s]
