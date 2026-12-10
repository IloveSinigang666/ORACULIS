"""Camera Management API (Module 3, features #27-#42 subset for Phase 2)."""

import asyncio
import logging
import re
import uuid as uuid_module
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse, Response
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.config import settings
from app.models import Camera, Source
from app.models.report import Recording
from app.modules.vision import mediamtx
from app.modules.vision.manager import camera_manager
from app.modules.vision.persist import ensure_camera_source
from app.schemas.camera import CameraCreate, CameraOut, CameraUpdate, RecordingOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cameras", tags=["cameras"])

_PLACEHOLDER_JPEG: bytes | None = None


def _placeholder_jpeg() -> bytes:
    """Tiny gray JPEG shown before the first frame arrives (cached)."""
    global _PLACEHOLDER_JPEG
    if _PLACEHOLDER_JPEG is None:
        frame = np.full((270, 480, 3), 30, dtype=np.uint8)
        ok, buf = cv2.imencode(".jpg", frame)
        _PLACEHOLDER_JPEG = buf.tobytes() if ok else b""
    return _PLACEHOLDER_JPEG


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "camera"


async def _get_camera_or_404(session, camera_id: UUID) -> Camera:
    camera = await session.get(Camera, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail="Camera not found")
    return camera


@router.get("", response_model=list[CameraOut])
async def list_cameras(session: SessionDep) -> list[CameraOut]:
    rows = (await session.execute(select(Camera).order_by(Camera.created_at))).scalars().all()
    running = camera_manager.running_ids()
    out = []
    for camera in rows:
        item = CameraOut.model_validate(camera)
        item.running = camera.id in running
        out.append(item)
    return out


@router.post("", response_model=CameraOut)
async def create_camera(payload: CameraCreate, session: SessionDep) -> CameraOut:
    key = _slugify(payload.name)
    # ensure unique key
    existing = (
        await session.execute(select(Camera).where(Camera.key == key))
    ).scalar_one_or_none()
    if existing is not None:
        key = f"{key}-{uuid_module.uuid4().hex[:6]}"

    camera = Camera(key=key, **payload.model_dump())
    session.add(camera)
    await ensure_camera_source(session, camera)
    await session.commit()
    await session.refresh(camera)

    if camera.enabled:
        await camera_manager.start_camera(camera)
    await mediamtx.register_path(camera)

    item = CameraOut.model_validate(camera)
    item.running = camera.id in camera_manager.running_ids()
    logger.info("Camera created: %s (%s)", camera.key, camera.camera_type)
    return item


@router.get("/{camera_id}", response_model=CameraOut)
async def get_camera(camera_id: UUID, session: SessionDep) -> CameraOut:
    camera = await _get_camera_or_404(session, camera_id)
    item = CameraOut.model_validate(camera)
    item.running = camera.id in camera_manager.running_ids()
    return item


@router.patch("/{camera_id}", response_model=CameraOut)
async def update_camera(camera_id: UUID, payload: CameraUpdate, session: SessionDep) -> CameraOut:
    camera = await _get_camera_or_404(session, camera_id)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(camera, field, value)
    await session.commit()
    await session.refresh(camera)

    # Config changes (or enable/disable) require a worker restart.
    await camera_manager.start_camera(camera)
    await mediamtx.register_path(camera)

    item = CameraOut.model_validate(camera)
    item.running = camera.id in camera_manager.running_ids()
    return item


@router.delete("/{camera_id}")
async def delete_camera(camera_id: UUID, session: SessionDep) -> dict:
    camera = await _get_camera_or_404(session, camera_id)
    await camera_manager.stop_camera(camera_id)
    await mediamtx.delete_path(camera)

    # remove backing source row
    source = (
        await session.execute(select(Source).where(Source.key == f"cam:{camera.key}"))
    ).scalar_one_or_none()
    if source is not None:
        await session.delete(source)
    await session.delete(camera)
    await session.commit()
    return {"deleted": True, "id": str(camera_id)}


@router.post("/{camera_id}/start", response_model=CameraOut)
async def start_camera(camera_id: UUID, session: SessionDep) -> CameraOut:
    camera = await _get_camera_or_404(session, camera_id)
    camera.enabled = True
    await session.commit()
    await session.refresh(camera)
    await camera_manager.start_camera(camera)
    item = CameraOut.model_validate(camera)
    item.running = camera.id in camera_manager.running_ids()
    return item


@router.post("/{camera_id}/stop", response_model=CameraOut)
async def stop_camera(camera_id: UUID, session: SessionDep) -> CameraOut:
    camera = await _get_camera_or_404(session, camera_id)
    camera.enabled = False
    camera.status = "stopped"
    await session.commit()
    await session.refresh(camera)
    await camera_manager.stop_camera(camera_id)
    item = CameraOut.model_validate(camera)
    item.running = False
    return item


@router.get("/{camera_id}/status")
async def camera_status(camera_id: UUID, session: SessionDep) -> dict:
    """Live worker stats: measured FPS, resolution, obstruction state (#25, #38, #39)."""
    camera = await _get_camera_or_404(session, camera_id)
    worker = camera_manager.get_worker(camera_id)
    return {
        "camera_id": str(camera_id),
        "status": camera.status,
        "running": worker is not None and worker.running,
        "stats": dict(worker.stats) if worker is not None else None,
        "mediamtx": {
            "enabled": mediamtx.enabled(),
            "webrtc_url": mediamtx.webrtc_url(camera),
        },
    }


@router.post("/{camera_id}/record")
async def record_now(camera_id: UUID, session: SessionDep, seconds: int = 10) -> dict:
    """Trigger a manual clip (#36)."""
    camera = await _get_camera_or_404(session, camera_id)
    worker = camera_manager.get_worker(camera_id)
    if worker is None or not worker.running:
        raise HTTPException(status_code=409, detail="Camera is not running")
    ok = worker.trigger_manual_clip(max(2, min(seconds, 60)))
    if not ok:
        raise HTTPException(status_code=409, detail="Could not start clip")
    return {"recording": True, "seconds": max(2, min(seconds, 60))}


@router.get("/{camera_id}/recordings", response_model=list[RecordingOut])
async def list_recordings(camera_id: UUID, session: SessionDep) -> list[RecordingOut]:
    await _get_camera_or_404(session, camera_id)
    rows = (
        await session.execute(
            select(Recording)
            .where(Recording.camera_id == camera_id)
            .order_by(Recording.started_at.desc())
            .limit(100)
        )
    ).scalars().all()
    return [RecordingOut.model_validate(r) for r in rows]


@router.get("/{camera_id}/recordings/{recording_id}/download")
async def download_recording(camera_id: UUID, recording_id: UUID, session: SessionDep) -> Response:
    await _get_camera_or_404(session, camera_id)
    recording = (
        await session.execute(
            select(Recording).where(
                Recording.id == recording_id, Recording.camera_id == camera_id
            )
        )
    ).scalar_one_or_none()
    if recording is None:
        raise HTTPException(status_code=404, detail="Recording not found")
    path = Path(recording.path)
    if not path.exists():
        raise HTTPException(status_code=410, detail="Recording file missing")
    return Response(
        content=path.read_bytes(),
        media_type="video/mp4",
        headers={
            "Content-Disposition": f'inline; filename="{path.name}"',
            "Accept-Ranges": "none",
        },
    )


@router.get("/{camera_id}/snapshot.jpg")
async def camera_snapshot(camera_id: UUID, session: SessionDep) -> Response:
    await _get_camera_or_404(session, camera_id)
    worker = camera_manager.get_worker(camera_id)
    if worker is None or not worker.running:
        raise HTTPException(status_code=409, detail="Camera is not running")
    jpeg = worker.current_jpeg()
    if jpeg is None:
        raise HTTPException(status_code=503, detail="No frame captured yet")
    return Response(content=jpeg, media_type="image/jpeg")


@router.get("/{camera_id}/stream.mjpg")
async def camera_stream(camera_id: UUID, session: SessionDep) -> StreamingResponse:
    """MJPEG live stream (annotated frames) — usable directly in <img> tags."""
    await _get_camera_or_404(session, camera_id)
    worker = camera_manager.get_worker(camera_id)
    if worker is None or not worker.running:
        raise HTTPException(status_code=409, detail="Camera is not running")

    async def generator():
        boundary = b"--frame\r\n"
        placeholder = _placeholder_jpeg()
        while True:
            jpeg = worker.current_jpeg() or placeholder
            yield (
                boundary
                + b"Content-Type: image/jpeg\r\n"
                + b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                + jpeg
                + b"\r\n"
            )
            await asyncio.sleep(0.1)  # ~10 fps

    return StreamingResponse(
        generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
