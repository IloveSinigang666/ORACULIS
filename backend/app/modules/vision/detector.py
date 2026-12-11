"""Object detection (features #13, #14, #16) via YOLO11 ONNX + ONNX Runtime.

No PyTorch runtime (see ADR-005): the model is an exported ONNX file
(backend/models/yolo11n.onnx) and postprocessing is pure numpy.

Graceful degradation: if the model file is missing, `available` is False and
the pipeline keeps running with motion detection only.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[3] / "models" / "yolo11n.onnx"

# COCO-80 class names in index order
COCO_CLASSES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
]

DEFAULT_EVENT_CLASSES = ["car", "truck", "bus", "motorcycle"]


@dataclass
class Detection:
    class_name: str
    confidence: float
    # xyxy in original frame pixels
    bbox: tuple[float, float, float, float]
    track_id: int | None = None

    def to_dict(self) -> dict:
        return {
            "class": self.class_name,
            "confidence": round(self.confidence, 3),
            "bbox": [round(v, 1) for v in self.bbox],
            **({"track_id": self.track_id} if self.track_id is not None else {}),
        }


@dataclass
class DetectorConfig:
    conf_threshold: float = 0.35
    iou_threshold: float = 0.45
    input_size: int = 640


class YoloDetector:
    """Singleton ONNX detector shared by all camera workers."""

    _instance: YoloDetector | None = None

    def __init__(self, model_path: Path = MODEL_PATH, config: DetectorConfig | None = None) -> None:
        self.model_path = Path(model_path)
        self.config = config or DetectorConfig()
        self.available = False
        self._session = None
        self._input_name = ""
        # AI inference performance counters (#157)
        self.inference_count = 0
        self.inference_total_ms = 0.0
        self.last_inference_ms = 0.0
        self._load()

    @classmethod
    def instance(cls) -> YoloDetector:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _load(self) -> None:
        if not self.model_path.exists():
            logger.warning(
                "YOLO model not found at %s — detection disabled (motion still active). "
                "Run backend/scripts/download_model.py",
                self.model_path,
            )
            return
        try:
            import onnxruntime as ort

            self._session = ort.InferenceSession(
                str(self.model_path), providers=["CPUExecutionProvider"]
            )
            self._input_name = self._session.get_inputs()[0].name
            self.available = True
            logger.info("YOLO detector loaded: %s", self.model_path.name)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to load YOLO model — detection disabled")
            self.available = False

    # -------------------------------------------------------------- inference

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        """Detect objects in a BGR frame. Returns [] when unavailable."""
        if not self.available or self._session is None:
            return []

        cfg = self.config
        h, w = frame_bgr.shape[:2]
        size = cfg.input_size
        scale = min(size / w, size / h)
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        dx, dy = (size - nw) // 2, (size - nh) // 2

        canvas = np.full((size, size, 3), 114, dtype=np.uint8)
        resized = cv2.resize(frame_bgr, (nw, nh))
        canvas[dy : dy + nh, dx : dx + nw] = resized

        blob = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        started = time.perf_counter()
        output = self._session.run(None, {self._input_name: blob})[0]
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.inference_count += 1
        self.inference_total_ms += elapsed_ms
        self.last_inference_ms = elapsed_ms

        preds = np.asarray(output[0]).T  # (8400, 4+nc)
        boxes_cxcywh = preds[:, :4]
        scores = preds[:, 4:]
        class_idx = scores.argmax(axis=1)
        confs = scores.max(axis=1)

        keep = confs >= cfg.conf_threshold
        if not np.any(keep):
            return []

        boxes_cxcywh = boxes_cxcywh[keep]
        confs = confs[keep]
        class_idx = class_idx[keep]

        # cxcywh -> xyxy (letterboxed), then un-letterbox to frame pixels
        xyxy = np.empty_like(boxes_cxcywh)
        xyxy[:, 0] = boxes_cxcywh[:, 0] - boxes_cxcywh[:, 2] / 2
        xyxy[:, 1] = boxes_cxcywh[:, 1] - boxes_cxcywh[:, 3] / 2
        xyxy[:, 2] = boxes_cxcywh[:, 0] + boxes_cxcywh[:, 2] / 2
        xyxy[:, 3] = boxes_cxcywh[:, 1] + boxes_cxcywh[:, 3] / 2
        xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - dx) / scale
        xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - dy) / scale
        xyxy = np.clip(xyxy, 0, [w - 1, h - 1, w - 1, h - 1])

        indices = _nms(xyxy, confs, cfg.iou_threshold)
        detections: list[Detection] = []
        for i in indices:
            name = (
                COCO_CLASSES[class_idx[i]]
                if class_idx[i] < len(COCO_CLASSES)
                else f"class_{class_idx[i]}"
            )
            detections.append(
                Detection(
                    class_name=name,
                    confidence=float(confs[i]),
                    bbox=(float(xyxy[i][0]), float(xyxy[i][1]), float(xyxy[i][2]), float(xyxy[i][3])),
                )
            )
        return detections

    def stats(self) -> dict:
        """Inference performance snapshot (#157)."""
        return {
            "available": self.available,
            "model": self.model_path.name,
            "inference_count": self.inference_count,
            "avg_inference_ms": round(
                self.inference_total_ms / self.inference_count, 2
            )
            if self.inference_count
            else None,
            "last_inference_ms": round(self.last_inference_ms, 2) if self.inference_count else None,
        }


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> list[int]:
    """Pure-numpy Non-Maximum Suppression. Returns kept indices, best-first."""
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1) * (y2 - y1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        union = areas[i] + areas[order[1:]] - inter
        ious = np.where(union > 0, inter / union, 0.0)
        order = order[1:][ious <= iou_threshold]
    return keep
