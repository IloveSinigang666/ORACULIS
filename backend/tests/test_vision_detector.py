"""Detector postprocessing tests: NMS + real inference smoke test."""

import numpy as np
import pytest

from app.modules.vision.detector import MODEL_PATH, YoloDetector, _nms


def _boxes_xyxy(rows: list[tuple[float, float, float, float]]) -> np.ndarray:
    return np.array(rows, dtype=np.float32)


def test_nms_suppresses_overlaps() -> None:
    boxes = _boxes_xyxy(
        [
            (0, 0, 10, 10),    # keep (highest score)
            (1, 1, 11, 11),    # overlaps box 0 -> suppressed
            (100, 100, 120, 120),  # disjoint -> kept
        ]
    )
    scores = np.array([0.9, 0.8, 0.7], dtype=np.float32)
    keep = _nms(boxes, scores, iou_threshold=0.45)
    assert keep == [0, 2]


def test_nms_keeps_disjoint() -> None:
    boxes = _boxes_xyxy([(0, 0, 10, 10), (50, 50, 60, 60)])
    scores = np.array([0.5, 0.4], dtype=np.float32)
    assert _nms(boxes, scores, 0.45) == [0, 1]


@pytest.mark.skipif(not MODEL_PATH.exists(), reason="YOLO model not downloaded")
def test_detect_runs_on_synthetic_frame() -> None:
    """Smoke test: inference executes and returns a list (likely empty on noise)."""
    detector = YoloDetector()
    assert detector.available
    frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    detections = detector.detect(frame)
    assert isinstance(detections, list)
    for det in detections:
        x1, y1, x2, y2 = det.bbox
        assert 0 <= x1 < x2 <= 640
        assert 0 <= y1 < y2 <= 480


@pytest.mark.skipif(not MODEL_PATH.exists(), reason="YOLO model not downloaded")
def test_detect_realistic_scene_runs() -> None:
    """A plain colored scene should not crash; results may be empty."""
    detector = YoloDetector()
    frame = np.full((360, 640, 3), 90, dtype=np.uint8)
    detections = detector.detect(frame)
    assert isinstance(detections, list)
