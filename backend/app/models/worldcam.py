"""World camera catalog models (Windy Webcams API).

- Worldcam: one row per public webcam in the catalog (synced from Windy).
- WorldcamCell: quadtree sync state — a lat/lon rectangle of the globe that the
  catalog sweep must enumerate. The Windy API caps `offset` (~1000) and
  `nearby` radius (250 km), so full-catalog coverage is built by recursively
  subdividing rectangles until each fits inside one query window.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class Worldcam(Base):
    """A public world camera in the synced catalog."""

    __tablename__ = "worldcam_catalog"

    webcam_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    region: Mapped[str | None] = mapped_column(String(255), nullable=True)
    country: Mapped[str | None] = mapped_column(String(255), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    # active | inactive (Windy "status")
    status: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    view_count: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    preview_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    player_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_updated_on: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Track state: when tracked, a Camera row (camera_type="world") exists and
    # the vision pipeline runs on it.
    tracked: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    camera_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)

    synced_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WorldcamCell(Base):
    """A rectangle of the globe pending/enumerated by the catalog sweep."""

    __tablename__ = "worldcam_cells"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lat_min: Mapped[float] = mapped_column(Float)
    lat_max: Mapped[float] = mapped_column(Float)
    lon_min: Mapped[float] = mapped_column(Float)
    lon_max: Mapped[float] = mapped_column(Float)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    # pending -> needs a Windy query; done -> enumerated (or subdivided away)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
