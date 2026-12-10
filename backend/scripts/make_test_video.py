"""Generate a synthetic test video (moving bright rectangle on noisy background)
for hardware-free end-to-end testing of the camera pipeline.

Usage:
    uv run python scripts/make_test_video.py [output_path]
"""

import sys
from pathlib import Path

import cv2
import numpy as np


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "data/test-video.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)

    w, h, fps, frames = 640, 360, 15, 120
    writer = cv2.VideoWriter(str(out), cv2.VideoWriter.fourcc(*"mp4v"), fps, (w, h))
    if not writer.isOpened():
        print("VideoWriter failed to open (missing codec?)")
        return 1

    rng = np.random.default_rng(42)
    for i in range(frames):
        frame = np.full((h, w, 3), 40, dtype=np.uint8)
        noise = rng.integers(0, 14, (h, w, 3), dtype=np.uint8)
        frame = cv2.add(frame, noise)
        # moving "object"
        x = int(20 + (i / frames) * (w - 160))
        cv2.rectangle(frame, (x, 140), (x + 130, 240), (90, 190, 230), -1)
        cv2.rectangle(frame, (x + 20, 160), (x + 60, 190), (40, 40, 40), -1)
        writer.write(frame)

    writer.release()
    print(f"Wrote {out} ({frames} frames, {fps} fps)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
