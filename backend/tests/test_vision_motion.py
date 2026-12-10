"""Motion detector tests with synthetic frames (no hardware needed)."""

import cv2
import numpy as np

from app.modules.vision.motion import MotionDetector


def _frame(w: int = 320, h: int = 240, bg: int = 40) -> np.ndarray:
    return np.full((h, w, 3), bg, dtype=np.uint8)


def test_static_scene_has_no_motion() -> None:
    detector = MotionDetector(ratio_threshold=0.04)
    detector.process(_frame())  # warm up background model
    triggered, ratio = detector.process(_frame())
    assert not triggered
    assert ratio < 0.04


def test_moving_object_triggers_motion() -> None:
    detector = MotionDetector(ratio_threshold=0.04)
    # Warm up with a static background.
    for _ in range(5):
        detector.process(_frame())

    # Drop a bright moving square into the scene.
    frame = _frame()
    cv2.rectangle(frame, (50, 50), (150, 150), (240, 240, 240), -1)
    triggered, ratio = detector.process(frame)
    assert triggered
    assert ratio >= 0.04


def test_motion_then_still() -> None:
    detector = MotionDetector(ratio_threshold=0.04)
    for _ in range(5):
        detector.process(_frame())
    frame = _frame()
    cv2.circle(frame, (200, 120), 40, (255, 255, 255), -1)
    triggered, _ = detector.process(frame)
    assert triggered
    # Same static frame again -> background adapts, ratio drops over time.
    for _ in range(30):
        triggered, ratio = detector.process(frame)
    assert ratio < 0.04
