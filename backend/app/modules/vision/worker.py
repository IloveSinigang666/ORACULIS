"""Per-camera capture worker.

Runs OpenCV capture + the vision pipeline in a dedicated daemon thread:
privacy masking -> (enhancement) -> motion -> detection -> tracking ->
obstruction checks -> annotation -> MJPEG frames -> event-triggered clips.

Events are submitted to the asyncio loop for persistence/publication.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import threading
import time
from collections import Counter, deque

import cv2
import numpy as np

from app.core.time import utcnow
from app.models.camera import Camera
from app.modules.vision.detector import DEFAULT_EVENT_CLASSES, YoloDetector
from app.modules.vision.masking import apply_privacy_masks
from app.modules.vision.motion import MotionDetector
from app.modules.vision.recording import ClipWriter
from app.modules.vision.tracker import IoUTracker

logger = logging.getLogger(__name__)

_RECONNECT_DELAY = 5.0
_OFFLINE_AFTER_FAILURES = 2
_INFERENCE_INTERVAL = 1.0  # seconds between YOLO runs
_EVENT_DEBOUNCE_FRAMES = 2
_RING_BUFFER_SECONDS = 30
_OBSTRUCTION_CHECK_INTERVAL = 2.0
_OBSTRUCTION_FREEZE_SECONDS = 20.0
_OBSTRUCTION_DEDUP_BUCKET = 600

# Bound FFmpeg network I/O and point its OpenSSL (compiled with
# OPENSSLDIR=/ffmpeg_build, which doesn't exist in Linux containers) at the
# system CA bundle so HTTPS HLS streams verify correctly.
_FFMPEG_OPEN_LOCK = threading.Lock()
_RTSP_CAPTURE_OPTIONS = "rtsp_transport;tcp|timeout;5000000"
# HLS playlists + first segment can take a few seconds to fetch.
_HLS_CAPTURE_OPTIONS = "timeout;15000000"
_SYSTEM_CA_FILE = "/etc/ssl/certs/ca-certificates.crt"


class CameraWorker:
    def __init__(self, camera: Camera, loop: asyncio.AbstractEventLoop) -> None:
        self.camera = camera
        self.loop = loop
        self.status = "stopped"

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._jpeg_lock = threading.Lock()
        self._latest_jpeg: bytes | None = None
        self._frame_lock = threading.Lock()
        self._latest_frame: np.ndarray | None = None
        self._clip_lock = threading.Lock()
        self._active_clips: list[threading.Thread] = []

        # Quality monitoring (#38, #39)
        self.stats: dict = {
            "measured_fps": 0.0,
            "width": None,
            "height": None,
            "obstruction": None,  # None=unknown, False=clear, "dark"/"bright"/"frozen"/"flat"
            "drops": 0,
        }

        # Pre-event ring buffer for clips (#36): (timestamp, frame)
        self._ring: deque[tuple[float, np.ndarray]] = deque(
            maxlen=max(1, _RING_BUFFER_SECONDS * max(1, camera.target_fps))
        )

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

    def current_frame(self) -> np.ndarray | None:
        with self._frame_lock:
            return self._latest_frame

    def trigger_manual_clip(self, post_seconds: int = 10) -> bool:
        """Record a manual clip now (#36)."""
        if not self.running:
            return False
        self._start_clip("manual", post_seconds)
        return True

    # ------------------------------------------------------------ main loop

    def _thread_main(self) -> None:
        camera = self.camera
        detector = YoloDetector.instance() if camera.detect_enabled else None
        tracker = IoUTracker()
        motion = MotionDetector() if camera.motion_enabled else None
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)) if camera.enhance_enabled else None

        ring = self._ring

        cap = None
        consecutive_failures = 0
        offline_emitted = False
        motion_streak = 0
        last_motion_event = 0.0
        last_inference = 0.0
        last_detection_event = 0.0
        event_classes = camera.event_classes() or DEFAULT_EVENT_CLASSES
        pace = max(0.02, 1.0 / max(1, camera.target_fps))

        # FPS metering (#39)
        fps_window: deque[float] = deque(maxlen=60)
        last_fps_publish = 0.0

        # Obstruction monitoring (#25)
        last_obstruction_check = 0.0
        last_frame_hash: str | None = None
        frozen_since: float | None = None
        obstruction_state: str | None = None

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
                # masked pixels. Then optional enhancement (#26).
                frame = apply_privacy_masks(frame, camera.masks())
                if clahe is not None:
                    frame = self._enhance(frame, clahe)

                now = time.time()
                ring.append((now, frame.copy()))
                with self._frame_lock:
                    self._latest_frame = frame
                if frame_size := frame.shape[1::-1]:
                    self.stats["width"], self.stats["height"] = int(frame_size[0]), int(frame_size[1])
                fps_window.append(now)

                annotated = frame

                # --- obstruction checks (#25) ---
                if now - last_obstruction_check >= _OBSTRUCTION_CHECK_INTERVAL:
                    last_obstruction_check = now
                    found = self._check_obstruction(
                        frame, last_frame_hash, frozen_since, now
                    )
                    if found:
                        last_frame_hash, frozen_since = found.hash, found.frozen_since
                        if found.kind != obstruction_state:
                            obstruction_state = found.kind
                            self.stats["obstruction"] = found.kind
                            self._emit_obstruction(found.kind)
                    else:
                        if obstruction_state is not None:
                            obstruction_state = None
                            self.stats["obstruction"] = False
                        last_frame_hash = None
                        frozen_since = None

                # --- motion (every frame, cheap) ---
                if motion is not None:
                    triggered, ratio = motion.process(frame)
                    motion_streak = motion_streak + 1 if triggered else 0
                    if (
                        motion_streak >= _EVENT_DEBOUNCE_FRAMES
                        and (now - last_motion_event) >= camera.motion_cooldown_sec
                    ):
                        last_motion_event = now
                        self._emit_motion(ratio, annotated)

                # --- detection (throttled) ---
                if detector is not None and detector.available:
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

                # --- FPS stats publish (#39) ---
                if now - last_fps_publish >= 5.0:
                    last_fps_publish = now
                    if len(fps_window) >= 2:
                        span = fps_window[-1] - fps_window[0]
                        if span > 0:
                            self.stats["measured_fps"] = round((len(fps_window) - 1) / span, 1)

                # pace the loop
                self._stop.wait(pace)
        except Exception:  # noqa: BLE001
            logger.exception("camera worker %s crashed", camera.key)
            self.status = "error"
            self._submit(status="error", last_error="worker crashed", event_specs=[])
        finally:
            if cap is not None:
                cap.release()

    # ------------------------------------------------------------- helpers

    class _Obstruction:
        def __init__(self, kind: str, hash: str | None, frozen_since: float | None):
            self.kind = kind
            self.hash = hash
            self.frozen_since = frozen_since

    def _check_obstruction(self, frame, last_hash, frozen_since, now):
        """Cheap per-interval obstruction checks (#25)."""
        gray = cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY)
        mean_lum = float(gray.mean())
        std_lum = float(gray.std())

        kind: str | None = None
        if mean_lum < 12:
            kind = "dark"
        elif mean_lum > 243:
            kind = "bright"
        elif std_lum < 2.0:
            kind = "flat"  # lens covered / washed out

        h = hashlib.md5(gray.tobytes()).hexdigest()  # noqa: S324 - non-crypto
        frozen = last_hash is not None and h == last_hash
        if frozen and frozen_since is None:
            frozen_since = now
        if frozen and frozen_since is not None and now - frozen_since >= _OBSTRUCTION_FREEZE_SECONDS:
            kind = kind or "frozen"

        if kind:
            return self._Obstruction(kind, h, frozen_since)
        return None

    def _enhance(self, frame: np.ndarray, clahe) -> np.ndarray:
        """CLAHE on the L channel (#26)."""
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        lab[:, :, 0] = clahe.apply(lab[:, :, 0])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    def _open_capture(self):
        camera = self.camera
        # Live streams only (RTSP / HLS). No files or personal capture hardware.
        options = (
            _RTSP_CAPTURE_OPTIONS if camera.camera_type == "rtsp" else _HLS_CAPTURE_OPTIONS
        )
        try:
            # OpenCV's FFmpeg backend reads OPENCV_FFMPEG_CAPTURE_OPTIONS on each open.
            with _FFMPEG_OPEN_LOCK:
                if os.path.exists(_SYSTEM_CA_FILE):
                    os.environ.setdefault("SSL_CERT_FILE", _SYSTEM_CA_FILE)
                    os.environ.setdefault("SSL_CERT_DIR", "/etc/ssl/certs")
                previous = os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS")
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = options
                try:
                    cap = cv2.VideoCapture(camera.source_ref, cv2.CAP_FFMPEG)
                finally:
                    if previous is None:
                        os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
                    else:
                        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = previous
            if not cap.isOpened():
                cap.release()
                return None
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return cap
        except Exception:  # noqa: BLE001
            logger.warning("camera %s: open failed", camera.key)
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

    # ------------------------------------------------------------ recording

    def _start_clip(self, trigger: str, post_seconds: int) -> None:
        """Write pre-buffer + post-event frames to an mp4 (#36)."""
        camera = self.camera
        if not camera.record_enabled and trigger != "manual":
            return
        pre = [frame.copy() for _, frame in list(self._ring)]
        writer = ClipWriter(
            camera_key=camera.key,
            camera_id=str(camera.id),
            pre_frames=pre,
            fps=max(1, camera.target_fps),
            post_seconds=post_seconds,
            trigger=trigger,
            frame_provider=self.current_frame,
            loop=self.loop,
        )
        with self._clip_lock:
            self._active_clips = [t for t in self._active_clips if t.is_alive()]
            self._active_clips.append(writer)
        writer.start()
        logger.info("camera %s: %s clip recording started", camera.key, trigger)

    def _maybe_record(self, trigger: str) -> None:
        if self.camera.record_enabled:
            self._start_clip(trigger, max(2, self.camera.post_event_seconds))

    # ------------------------------------------------------------- events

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
        self._maybe_record("motion")
        self._submit_event(
            {
                **self._base_spec(
                    "motion",
                    "minor",
                    f"{camera.name}: motion detected",
                    f"Foreground coverage {ratio * 100:.1f}% (threshold "
                    f"{4.0:.0f}%).",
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
        self._maybe_record("detection")
        self._submit_event(
            {
                **self._base_spec(
                    "object_detection",
                    "info",
                    f"{camera.name}: {sum(counts.values())} objects detected",
                    f"Tracked objects: {summary}.",
                ),
                "dedup_key": f"det:{camera.key}:{bucket}",
                "raw": {
                    "camera_id": str(camera.id),
                    "counts": dict(counts),
                    "detections": sample,
                },
            }
        )

    def _emit_obstruction(self, kind: str) -> None:
        camera = self.camera
        bucket = int(time.time() // _OBSTRUCTION_DEDUP_BUCKET)
        self._maybe_record("obstruction")
        self._submit_event(
            {
                **self._base_spec(
                    "camera_obstruction",
                    "minor",
                    f"{camera.name}: view obstructed ({kind})",
                    "Automatic check flagged the camera view "
                    "(dark/bright/washed-out/frozen frame).",
                ),
                "dedup_key": f"obstr:{camera.key}:{bucket}",
                "raw": {"camera_id": str(camera.id), "kind": kind},
            }
        )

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

    def _submit_event(self, spec: dict) -> None:
        self._submit(status=None, last_error=None, event_specs=[spec])

    def _submit(self, *, status, last_error, event_specs) -> None:
        from app.modules.vision.persist import persist_camera_events

        asyncio.run_coroutine_threadsafe(
            persist_camera_events(self.camera.id, event_specs, status=status, last_error=last_error),
            self.loop,
        )
