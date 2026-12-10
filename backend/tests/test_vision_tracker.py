"""IoU tracker tests: stable IDs across small movements."""

from app.modules.vision.detector import Detection
from app.modules.vision.tracker import IoUTracker


def test_same_object_keeps_id() -> None:
    tracker = IoUTracker()
    d1 = Detection(class_name="car", confidence=0.9, bbox=(0, 0, 100, 100))
    tracker.update([d1])
    assert d1.track_id == 1

    # Small movement -> matched to the same track.
    d2 = Detection(class_name="car", confidence=0.9, bbox=(5, 5, 105, 105))
    tracker.update([d2])
    assert d2.track_id == 1


def test_new_object_gets_new_id() -> None:
    tracker = IoUTracker()
    d1 = Detection(class_name="car", confidence=0.9, bbox=(0, 0, 100, 100))
    tracker.update([d1])
    d2 = Detection(class_name="car", confidence=0.9, bbox=(400, 400, 500, 500))
    tracker.update([d2])
    assert d2.track_id != d1.track_id


def test_tracks_age_out() -> None:
    tracker = IoUTracker(max_age=2)
    d1 = Detection(class_name="car", confidence=0.9, bbox=(0, 0, 100, 100))
    tracker.update([d1])
    # Object disappears; after max_age+1 empty updates the track is gone.
    for _ in range(3):
        tracker.update([])
    assert not tracker._tracks
