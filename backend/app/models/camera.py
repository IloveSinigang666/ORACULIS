"""Camera model (Module 3 — Camera Management)."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base

# ORACULIS only supports public/world camera sources (public RTSP streams,
# video files of public feeds). No personal-hardware (webcam) capture.
CAMERA_TYPES = ("rtsp", "file", "world")
CAMERA_STATUSES = ("online", "offline", "error", "stopped")


class Camera(Base):
    """An authorized camera source: local webcam, RTSP stream, or video file."""

    __tablename__ = "cameras"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    # webcam | rtsp | file
    camera_type: Mapped[str] = mapped_column(String(16))
    # URL for rtsp, device index ("0") for webcam, file path for file
    source: Mapped[str] = mapped_column(String(500))

    location_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)

    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="stopped", index=True)
    last_frame_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # --- Vision pipeline config ---
    motion_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    detect_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # COCO class names to emit events for; None -> default vehicle set
    detection_classes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Privacy masking (#40): normalized rects [{x,y,w,h} in 0..1] applied at ingest
    privacy_masks: Mapped[list | None] = mapped_column(JSON, nullable=True)
    motion_cooldown_sec: Mapped[int] = mapped_column(Integer, default=60)
    detection_interval_sec: Mapped[int] = mapped_column(Integer, default=15)
    target_fps: Mapped[int] = mapped_column(Integer, default=10)

    # --- Phase 2 completion: recording, enhancement ---
    # Event-triggered recording (#36, #41): clip = pre-buffer + post-seconds
    record_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    pre_event_seconds: Mapped[int] = mapped_column(Integer, default=5)
    post_event_seconds: Mapped[int] = mapped_column(Integer, default=10)
    # Image enhancement (#26): CLAHE contrast boost before the pipeline
    enhance_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Optional MediaMTX path name for restream/WebRTC (ADR-007)
    mediamtx_path: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    @property
    def source_ref(self) -> str:
        """Connection target: URI or file path (world cameras never touch
        personal capture hardware)."""
        return self.source

    def masks(self) -> list[dict[str, float]]:
        """Validated normalized privacy-mask rects."""
        out: list[dict[str, float]] = []
        for m in self.privacy_masks or []:
            try:
                rect = {
                    "x": float(m["x"]),
                    "y": float(m["y"]),
                    "w": float(m["w"]),
                    "h": float(m["h"]),
                }
            except (KeyError, TypeError, ValueError):
                continue
            if all(0.0 <= rect[k] <= 1.0 for k in rect) and rect["w"] > 0 and rect["h"] > 0:
                out.append(rect)
        return out

    def event_classes(self) -> list[str] | None:
        """COCO classes this camera emits detection events for."""
        if self.detection_classes is None:
            return None
        classes = [str(c) for c in self.detection_classes if str(c)]
        return classes or None
