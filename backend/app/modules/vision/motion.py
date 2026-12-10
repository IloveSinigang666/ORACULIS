"""Motion detection (feature #15) via MOG2 background subtraction."""

import cv2
import numpy as np

_WORK_WIDTH = 320


class MotionDetector:
    """Frame-differencing motion scorer. Lightweight enough for every frame."""

    def __init__(
        self,
        ratio_threshold: float = 0.04,
        history: int = 200,
        var_threshold: int = 25,
    ) -> None:
        self.ratio_threshold = ratio_threshold
        self._sub = cv2.createBackgroundSubtractorMOG2(
            history=history, varThreshold=var_threshold, detectShadows=False
        )

    def process(self, frame_bgr: np.ndarray) -> tuple[bool, float]:
        """Return (motion_detected, foreground_ratio) for one frame."""
        h, w = frame_bgr.shape[:2]
        if w > _WORK_WIDTH:
            scale = _WORK_WIDTH / w
            small = cv2.resize(frame_bgr, (_WORK_WIDTH, max(1, int(h * scale))))
        else:
            small = frame_bgr

        fg = self._sub.apply(small)
        # Hard threshold removes anti-aliasing remnants; shadows are disabled.
        _, binary = cv2.threshold(fg, 200, 255, cv2.THRESH_BINARY)
        ratio = float(np.count_nonzero(binary)) / float(binary.size)
        return ratio >= self.ratio_threshold, ratio
