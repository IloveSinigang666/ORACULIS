"""Public camera catalogs (Phase 7).

Ingest of agency-published live HLS traffic cameras (Caltrans CWWP2, CARS 511,
…), normalised into one table keyed by ``source:native_id``. Rows are
health-probed on a schedule and served to the globe through the live-only
``camera_catalog`` view.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class CameraSource(Base):
    """One ingest source in the registry (mirrors worldcam.io's /api/sources)."""

    __tablename__ = "camera_sources"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    # attribution | public_domain | commercial_licence_required
    licence_kind: Mapped[str] = mapped_column(String(40), default="attribution")
    attribution: Mapped[str] = mapped_column(String(255), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    interval_s: Mapped[int] = mapped_column(Integer, default=3600)

    run_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    camera_count: Mapped[int] = mapped_column(Integer, default=0)
    online_count: Mapped[int] = mapped_column(Integer, default=0)
    live_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_hidden: Mapped[int] = mapped_column(Integer, default=0)


class PublicCamera(Base):
    """One normalized public camera (any source)."""

    __tablename__ = "public_cameras"

    uid: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # 'caltrans:d7-1069' — globally unique, district/state-qualified
    canonical_id: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(48), index=True)
    native_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(500))
    place: Mapped[str | None] = mapped_column(String(255), nullable=True)

    lat: Mapped[float] = mapped_column(Float, index=True)
    lon: Mapped[float] = mapped_column(Float, index=True)

    # hls (live streams only; legacy snapshot/mjpeg rows are pruned at startup)
    media_kind: Mapped[str] = mapped_column(String(16), default="snapshot", index=True)
    still_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    stream_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    refresh_s: Mapped[int] = mapped_column(Integer, default=120)
    attribution: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # online | offline | stale | unknown
    status: Mapped[str] = mapped_column(String(16), default="unknown", index=True)
    stream_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    stream_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_good_frame_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Trackable into the ORACULIS vision pipeline (live HLS streams)
    tracked: Mapped[bool] = mapped_column(Boolean, default=False)
    camera_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True
    )

    # Same physical pole seen elsewhere: [{source, id, dist_m}]
    aliases: Mapped[list | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, index=True)
