import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_serializer, field_validator

from app.core.time import iso_utc

DEFAULT_DETECT_CLASSES = ["car", "truck", "bus", "motorcycle"]


class CameraBase(BaseModel):
    name: str
    camera_type: str
    source: str
    location_name: str | None = None
    lat: float | None = None
    lon: float | None = None
    enabled: bool = True
    motion_enabled: bool = True
    detect_enabled: bool = True
    detection_classes: list[str] | None = None
    privacy_masks: list[dict[str, float]] | None = None
    motion_cooldown_sec: int = 60
    detection_interval_sec: int = 15
    target_fps: int = 10
    record_enabled: bool = False
    pre_event_seconds: int = 5
    post_event_seconds: int = 10
    enhance_enabled: bool = False
    mediamtx_path: str | None = None

    @field_validator("camera_type")
    @classmethod
    def _check_type(cls, v: str) -> str:
        if v not in ("world", "rtsp", "file"):
            raise ValueError("camera_type must be world, rtsp or file (no personal-hardware capture)")
        return v


class CameraCreate(CameraBase):
    pass


class CameraUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    source: str | None = None
    location_name: str | None = None
    lat: float | None = None
    lon: float | None = None
    enabled: bool | None = None
    motion_enabled: bool | None = None
    detect_enabled: bool | None = None
    detection_classes: list[str] | None = None
    privacy_masks: list[dict[str, float]] | None = None
    motion_cooldown_sec: int | None = None
    detection_interval_sec: int | None = None
    target_fps: int | None = None
    record_enabled: bool | None = None
    pre_event_seconds: int | None = None
    post_event_seconds: int | None = None
    enhance_enabled: bool | None = None
    mediamtx_path: str | None = None


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    name: str
    camera_type: str
    source: str
    location_name: str | None = None
    lat: float | None = None
    lon: float | None = None
    enabled: bool
    status: str
    last_frame_at: datetime | None = None
    last_error: str | None = None
    motion_enabled: bool
    detect_enabled: bool
    detection_classes: list[str] | None = None
    privacy_masks: list[dict[str, float]] | None = None
    motion_cooldown_sec: int
    detection_interval_sec: int
    target_fps: int
    record_enabled: bool = False
    pre_event_seconds: int = 5
    post_event_seconds: int = 10
    enhance_enabled: bool = False
    mediamtx_path: str | None = None
    running: bool = False

    @field_serializer("last_frame_at")
    def _ser_dt(self, dt: datetime | None) -> str | None:
        return iso_utc(dt) if dt else None


class RecordingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    camera_id: uuid.UUID
    trigger: str
    started_at: datetime
    duration_sec: float
    size_bytes: int

    @field_serializer("started_at")
    def _ser_dt(self, dt: datetime) -> str:
        return iso_utc(dt)
