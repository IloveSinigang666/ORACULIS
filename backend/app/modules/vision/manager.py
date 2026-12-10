"""CameraManager: owns the set of running CameraWorker instances."""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.camera import Camera
from app.modules.vision.worker import CameraWorker

logger = logging.getLogger(__name__)


class CameraManager:
    def __init__(self) -> None:
        self._workers: dict[uuid.UUID, CameraWorker] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------- lifecycle

    async def start(self) -> None:
        """Auto-start enabled cameras on application startup."""
        async with SessionLocal() as session:
            cameras = (
                (await session.execute(select(Camera).where(Camera.enabled.is_(True))))
                .scalars()
                .all()
            )
        loop = asyncio.get_running_loop()
        for camera in cameras:
            self._spawn(camera, loop)
        if cameras:
            logger.info("Camera manager started %d camera(s)", len(cameras))

    async def stop(self) -> None:
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
        for worker in workers:
            worker.stop()
        if workers:
            logger.info("Camera manager stopped %d worker(s)", len(workers))

    # --------------------------------------------------------------- control

    async def start_camera(self, camera: Camera) -> None:
        """(Re)start a camera worker with its current config."""
        await self.stop_camera(camera.id)
        if camera.enabled:
            loop = asyncio.get_running_loop()
            self._spawn(camera, loop)

    async def stop_camera(self, camera_id: uuid.UUID) -> None:
        with self._lock:
            worker = self._workers.pop(camera_id, None)
        if worker is not None:
            worker.stop()

    def get_worker(self, camera_id: uuid.UUID) -> CameraWorker | None:
        with self._lock:
            return self._workers.get(camera_id)

    def running_ids(self) -> set[uuid.UUID]:
        with self._lock:
            return {cid for cid, worker in self._workers.items() if worker.running}

    # --------------------------------------------------------------- private

    def _spawn(self, camera: Camera, loop: asyncio.AbstractEventLoop) -> None:
        worker = CameraWorker(camera, loop)
        with self._lock:
            self._workers[camera.id] = worker
        worker.start()
        logger.info("Camera worker started: %s (%s)", camera.key, camera.camera_type)


camera_manager = CameraManager()
