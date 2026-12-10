"""Per-camera capture worker.

Runs OpenCV capture + the vision pipeline (privacy masking -> motion ->
detection -> tracking -> annotation) in a dedicated daemon thread; submits
events to the asyncio loop for persistence/publication.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections import Counter
from pathlib import Path

# Bound FFmpeg RTSP connects/reads (TCP transport, ~30s worst-case open interrupt).
# Must be set before the first cv2.VideoCapture call.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|timeout;5000000")

import cv2
import numpy as np

from app.core.time import utcnow
from app.models.camera import Camera
from app.modules.vision.detector import DEFAULT_EVENT_CLASSES, YoloDetector
from app.modules.vision.masking import apply_privacy_masks
from app.modules.vision.motion import MotionDetector
from app.modules.vision.tracker import IoUTracker

logger = logging.getLogger(__name__)

SNAPSHOT_DIR = Path("data") / "snapshots"
_RECONNECT_DELAY = 5.0
_OFFLINE_AFTER_FAILURES = 2
_INFERENCE_INTERVAL = 1.0  # seconds between YOLO runs
_EVENT_DEBOUNCE_FRAMES = 2


class CameraWorker:
    def __init__(self, camera: Camera, loop: asyncio.AbstractEventLoop) -> None:
        self.camera = camera
        self.loop = loop
        self.status = "stopped"

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._jpeg_lock = threading.Lock()
        self._latest_jpeg: bytes | None = None

    # ------------------------------------------------------------ lifecycle

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._thread_main, name=f"camera:{self.camera.key}", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 6.0) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self.status = "stopped"

    # ------------------------------------------------------------- live view

    def current_jpeg(self) -> bytes | None:
        with self._jpeg_lock:
            return self._latest_jpeg

    # ------------------------------------------------------------ main loop

    def _thread_main(self) -> None:
        camera = self.camera
        detector = YoloDetector.instance() if camera.detect_enabled else None
        tracker = IoUTracker()
        motion = MotionDetector() if camera.motion_enabled else None

        cap = None
        consecutive_failures = 0
        offline_emitted = False
        motion_streak = 0
        last_motion_event = 0.0
        last_inference = 0.0
        last_detection_event = 0.0
        event_classes = camera.event_classes() or DEFAULT_EVENT_CLASSES
        pace = max(0.02, 1.0 / max(1, camera.target_fps))

        try:
            while not self._stop.is_set():
                if cap is None or not cap.isOpened():
                    cap = self._open_capture()
                    if cap is None:
                        consecutive_failures += 1
                        if consecutive_failures >= _OFFLINE_AFTER_FAILURES and not offline_emitted:
                            self.status = "offline"
                            self._emit_status_change(
                                "offline", f"cannot open {camera.camera_type} source"
                            )
                            offline_emitted = True
                        self._stop.wait(_RECONNECT_DELAY)
                        continue

                ok, frame = cap.read()
                if not ok or frame is None:
                    consecutive_failures += 1
                    if camera.camera_type == "file":
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    cap.release()
                    cap = None
                    continue

                consecutive_failures = 0
                if offline_emitted:
                    offline_emitted = False
                    self.status = "online"
                    self._emit_status_change("online", None)
                elif self.status != "online":
                    self.status = "online"
                    self._submit(status="online", last_error=None, event_specs=[])

                # Privacy masking FIRST (feature #40): nothing downstream sees
                # masked pixels.
                frame = apply_privacy_masks(frame, camera.masks())
                annotated = frame

                # --- motion (every frame, cheap) ---
                if motion is not None:
                    triggered, ratio = motion.process(frame)
                    motion_streak = motion_streak + 1 if triggered else 0
                    now = time.time()
                    if (
                        motion_streak >= _EVENT_DEBOUNCE_FRAMES
                        and (now - last_motion_event) >= camera.motion_cooldown_sec
                    ):
                        last_motion_event = now
                        self._emit_motion(ratio, annotated)

                # --- detection (throttled) ---
                if detector is not None and detector.available:
                    now = time.time()
                    if now - last_inference >= _INFERENCE_INTERVAL:
                        last_inference = now
                        detections = tracker.update(detector.detect(frame))
                        self._annotate(annotated, detections)

                        counts = Counter(
                            d.class_name for d in detections if d.class_name in event_classes
                        )
                        if counts and (now - last_detection_event) >= camera.detection_interval_sec:
                            last_detection_event = now
                            self._emit_detection(counts, detections, annotated)

                # --- publish live frame ---
                self._set_jpeg(annotated)

                # pace the loop
                self._stop.wait(pace)
        except Exception:  # noqa: BLE001
            logger.exception("camera worker %s crashed", camera.key)
            self.status = "error"
            self._submit_status("error", "worker crashed")
        finally:
            if cap is not None:
                cap.release()

    # ------------------------------------------------------------- helpers

    def _open_capture(self):
        camera = self.camera
        try:
            if camera.camera_type == "rtsp":
                cap = cv2.VideoCapture(camera.source)
            else:
                cap = cv2.VideoCapture(camera.source_ref)
            if not cap.isOpened():
                cap.release()
                return None
            if camera.camera_type != "file":
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return cap
        except Exception as exc:  # noqa: BLE001
            logger.warning("camera %s: open failed: %s", camera.key, exc)
            return None

    def _set_jpeg(self, frame: np.ndarray) -> None:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if ok:
            with self._jpeg_lock:
                self._latest_jpeg = buf.tobytes()

    def _annotate(self, frame: np.ndarray, detections) -> None:
        for det in detections:
            x1, y1, x2, y2 = (int(v) for v in det.bbox)
            label = f"#{det.track_id} {det.class_name} {det.confidence:.2f}"
            cv2.rectangle(frame, (x1, y1), (x2, y2), (80, 220, 100), 2)
            cv2.putText(
                frame, label, (x1, max(12, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 220, 100), 1, cv2.LINE_AA,
            )

    def _save_snapshot(self, frame: np.ndarray, tag: str) -> None:
        try:
            directory = SNAPSHOT_DIR / self.camera.key
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{tag}.jpg"
            cv2.imwrite(str(path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        except Exception:  # noqa: BLE001
            logger.exception("camera %s: snapshot save failed", self.camera.key)

    def _base_spec(self, event_type: str, severity: str, title: str, description: str) -> dict:
        return {
            "type": event_type,
            "severity": severity,
            "title": title,
            "description": description,
            "lat": self.camera.lat,
            "lon": self.camera.lon,
            "confidence": 0.9,
            "simulated": False,
            "occurred_at": utcnow(),
        }

    def _emit_motion(self, ratio: float, frame: np.ndarray) -> None:
        camera = self.camera
        bucket = int(time.time() // max(camera.motion_cooldown_sec, 1))
        self._save_snapshot(frame, "motion")
        self._submit_event(
            {
                **self._base_spec(
                    "motion",
                    "minor",
                    f"{camera.name}: motion detected",
                    f"Foreground coverage {ratio * 100:.1f}% (threshold "
                    f"{4.0:.0f}%). Snapshot saved.",
                ),
                "dedup_key": f"motion:{camera.key}:{bucket}",
                "raw": {"camera_id": str(camera.id), "motion_ratio": round(ratio, 4)},
            }
        )

    def _emit_detection(self, counts: Counter, detections, frame: np.ndarray) -> None:
        camera = self.camera
        interval = max(camera.detection_interval_sec, 1)
        bucket = int(time.time() // interval)
        summary = ", ".join(f"{name} x{count}" for name, count in sorted(counts.items()))
        sample = [d.to_dict() for d in detections][:20]
        self._save_snapshot(frame, "detection")
        self._submit_event(
            {
                **self._base_spec(
                    "object_detection",
                    "info",
                    f"{camera.name}: {sum(counts.values())} objects detected",
                    f"Tracked objects: {summary}. Snapshot saved.",
                ),
                "dedup_key": f"det:{camera.key}:{bucket}",
                "raw": {
                    "camera_id": str(camera.id),
                    "counts": dict(counts),
                    "detections": sample,
                },
            }
        )

    def _submit_event(self, spec: dict) -> None:
        self._submit(status=None, last_error=None, event_specs=[spec])

    def _emit_status_change(self, status: str, error: str | None) -> None:
        """Emit a camera_offline / camera_status event on health transitions."""
        camera = self.camera
        bucket = int(time.time() // 300)  # 5-minute dedup bucket
        if status == "offline":
            spec = {
                **self._base_spec(
                    "camera_offline",
                    "moderate",
                    f"{camera.name} offline",
                    error or "camera source unreachable",
                ),
                "dedup_key": f"camoff:{camera.key}:{bucket}",
                "raw": {"camera_id": str(camera.id)},
            }
        else:
            spec = {
                **self._base_spec(
                    "camera_status",
                    "info",
                    f"{camera.name} online",
                    "Camera source restored",
                ),
                "dedup_key": f"camaon:{camera.key}:{bucket}",
                "raw": {"camera_id": str(camera.id)},
            }
        self._submit(status=status, last_error=error, event_specs=[spec])

    def _submit(self, *, status, last_error, event_specs) -> None:
        from app.modules.vision.persist import persist_camera_events

        asyncio.run_coroutine_threadsafe(
            persist_camera_events(self.camera.id, event_specs, status=status, last_error=last_error),
            self.loop,
        )
