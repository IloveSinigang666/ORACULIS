"""Event-triggered recording (features #36, #41).

Clips are written from the worker thread: pre-event frames come from the
worker's ring buffer, post-event frames stream in live via a frame provider.
Each clip is an mp4 under data/recordings/<camera-key>/ and gets a
`recordings` row.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid as uuid_module
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from app.core.time import utcnow

logger = logging.getLogger(__name__)

RECORDING_DIR = Path("data") / "recordings"


class ClipWriter(threading.Thread):
    """Writes one clip: pre-buffer frames + live frames for post seconds."""

    def __init__(
        self,
        camera_key: str,
        camera_id: str,
        pre_frames: list[np.ndarray],
        fps: float,
        post_seconds: float,
        trigger: str,
        frame_provider: Callable[[], np.ndarray | None],
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        super().__init__(name=f"clip:{camera_key}", daemon=True)
        self.camera_key = camera_key
        self.camera_id = camera_id
        self.pre_frames = pre_frames
        self.fps = max(1.0, fps)
        self.post_seconds = post_seconds
        self.trigger = trigger
        self.frame_provider = frame_provider
        self.loop = loop

        self.directory = RECORDING_DIR / camera_key
        self.path = self.directory / f"{trigger}-{int(time.time())}-{uuid_module.uuid4().hex[:8]}.mp4"
        self.written = 0

    def run(self) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            writer: cv2.VideoWriter | None = None
            frame_size: tuple[int, int] | None = None

            def _new_writer(size: tuple[int, int]) -> cv2.VideoWriter:
                return cv2.VideoWriter(
                    str(self.path), cv2.VideoWriter.fourcc(*"mp4v"), self.fps, size
                )

            if self.pre_frames:
                h, w = self.pre_frames[0].shape[:2]
                frame_size = (w, h)
                writer = _new_writer(frame_size)
                for frame in self.pre_frames:
                    writer.write(frame)
                    self.written += 1

            # Live capture for the post-event window.
            started = time.time()
            while time.time() - started < self.post_seconds:
                frame = self.frame_provider()
                if frame is not None:
                    h, w = frame.shape[:2]
                    if frame_size != (w, h):
                        frame_size = (w, h)
                        if writer is not None:
                            writer.release()
                        writer = _new_writer(frame_size)
                    if writer is not None:
                        writer.write(frame)
                        self.written += 1
                time.sleep(1.0 / self.fps)

            if writer is not None:
                writer.release()

            size = self.path.stat().st_size if self.path.exists() else 0
            duration = self.written / self.fps if self.fps else 0.0
            logger.info(
                "recording saved: %s (%.1fs, %d KB, %d frames)",
                self.path.name,
                duration,
                size // 1024,
                self.written,
            )
            asyncio.run_coroutine_threadsafe(
                _persist_recording(self.camera_id, str(self.path), self.trigger, duration, size),
                self.loop,
            ).result(timeout=15)
        except Exception:  # noqa: BLE001
            logger.exception("clip writer failed for camera %s", self.camera_key)


async def _persist_recording(
    camera_id: str, path: str, trigger: str, duration: float, size: int
) -> None:
    from app.db.session import SessionLocal
    from app.models.camera import Camera
    from app.models.report import Recording

    try:
        async with SessionLocal() as session:
            camera = (
                await session.execute(
                    select_camera_by_id(uuid_module.UUID(camera_id))
                )
            ).scalar_one_or_none()
            if camera is None:
                return
            session.add(
                Recording(
                    camera_id=camera.id,
                    path=path,
                    trigger=trigger,
                    started_at=utcnow(),
                    duration_sec=round(duration, 2),
                    size_bytes=size,
                )
            )
            await session.commit()
    except Exception:  # noqa: BLE001
        logger.exception("failed to persist recording row for camera %s", camera_id)


def select_camera_by_id(camera_id):
    from sqlalchemy import select

    from app.models.camera import Camera

    return select(Camera).where(Camera.id == camera_id)
