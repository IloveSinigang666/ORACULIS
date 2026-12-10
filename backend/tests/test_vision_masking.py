"""Privacy masking tests (feature #40)."""

import numpy as np

from app.modules.vision.masking import apply_privacy_masks


def test_mask_blacks_out_region() -> None:
    frame = np.full((200, 300, 3), 180, dtype=np.uint8)
    masks = [{"x": 0.0, "y": 0.0, "w": 0.5, "h": 0.5}]
    masked = apply_privacy_masks(frame, masks)
    assert masked[50, 50].tolist() == [0, 0, 0]  # inside mask -> black
    assert masked[150, 200].tolist() == [180, 180, 180]  # outside -> unchanged


def test_empty_masks_noop() -> None:
    frame = np.full((100, 100, 3), 90, dtype=np.uint8)
    out = apply_privacy_masks(frame, [])
    assert (out == 90).all()


def test_invalid_masks_ignored_at_model_level() -> None:
    """Camera.masks() drops malformed rects before they reach the pipeline."""
    from app.models.camera import Camera

    camera = Camera(
        key="k",
        name="n",
        camera_type="file",
        source="x",
        privacy_masks=[
            {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},  # valid
            {"x": 2.0, "y": 0.0, "w": 0.1, "h": 0.1},  # out of range -> dropped
            {"x": "bad"},  # malformed -> dropped
        ],
    )
    assert camera.masks() == [{"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}]
