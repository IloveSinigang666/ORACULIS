"""Lightweight IoU tracker (feature #24): assigns stable IDs across frames.

Sufficient for object counting / short-lived tracks on a few cameras; swap for
ByteTrack later if needed (YOLO11 exports remain identical).
"""

from __future__ import annotations

from app.modules.vision.detector import Detection


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


class IoUTracker:
    def __init__(self, match_iou: float = 0.3, max_age: int = 8) -> None:
        self.match_iou = match_iou
        self.max_age = max_age
        self._next_id = 1
        # track_id -> {"bbox": xyxy, "class": str, "age": int}
        self._tracks: dict[int, dict] = {}

    def update(self, detections: list[Detection]) -> list[Detection]:
        """Match detections to existing tracks; age out unmatched tracks."""
        unmatched_tracks = set(self._tracks.keys())

        for det in detections:
            best_id, best_iou = None, self.match_iou
            for track_id in list(self._tracks):
                if self._tracks[track_id]["class"] != det.class_name:
                    continue
                iou = _iou(self._tracks[track_id]["bbox"], det.bbox)
                if iou > best_iou:
                    best_id, best_iou = track_id, iou

            if best_id is not None:
                det.track_id = best_id
                self._tracks[best_id].update({"bbox": det.bbox, "age": 0})
                unmatched_tracks.discard(best_id)
            else:
                det.track_id = self._next_id
                self._tracks[self._next_id] = {"bbox": det.bbox, "class": det.class_name, "age": 0}
                self._next_id += 1

        for track_id in unmatched_tracks:
            self._tracks[track_id]["age"] += 1
            if self._tracks[track_id]["age"] > self.max_age:
                del self._tracks[track_id]

        return detections
