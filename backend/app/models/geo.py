"""User-imported GeoJSON layers (#54, #55).

Each row stores one FeatureCollection so operators can bring their own
boundaries, points of interest, or analysis sketches onto the map. Event and
camera exports are generated on demand from live data instead of being stored.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class GeoLayer(Base):
    """A named, operator-imported GeoJSON FeatureCollection."""

    __tablename__ = "geo_layers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Sketch colour used by the map renderer (greyscale by default).
    color: Mapped[str] = mapped_column(String(24), default="#d4d4d4")
    feature_count: Mapped[int] = mapped_column(Integer, default=0)
    # Stored FeatureCollection (validation happens in the API layer).
    data: Mapped[dict[str, Any]] = mapped_column(JSON)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
