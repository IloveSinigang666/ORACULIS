"""Privacy masking (feature #40): black out configured regions at ingest,
before any processing, storage, or AI sees the pixels."""

import cv2
import numpy as np


def apply_privacy_masks(frame: np.ndarray, masks: list[dict[str, float]]) -> np.ndarray:
    """Apply normalized rects [{x,y,w,h} in 0..1] to a BGR frame (in place is fine)."""
    if not masks:
        return frame
    h, w = frame.shape[:2]
    for rect in masks:
        x1 = int(rect["x"] * w)
        y1 = int(rect["y"] * h)
        x2 = int((rect["x"] + rect["w"]) * w)
        y2 = int((rect["y"] + rect["h"]) * h)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 0), thickness=-1)
    return frame
