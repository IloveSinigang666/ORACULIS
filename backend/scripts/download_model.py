"""Download the YOLO11n ONNX model for the vision engine.

Usage:
    uv run python scripts/download_model.py

Downloads the official Ultralytics export (~5.5 MB) into backend/models/.
If the download fails, detection degrades gracefully (motion still works).
"""

import sys
import urllib.request
from pathlib import Path

URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.onnx"
DEST = Path(__file__).resolve().parents[1] / "models" / "yolo11n.onnx"


def main() -> int:
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if DEST.exists():
        print(f"Model already present: {DEST}")
        return 0
    print(f"Downloading {URL} ...")
    try:
        urllib.request.urlretrieve(URL, DEST)  # noqa: S310 - fixed trusted URL
    except Exception as exc:  # noqa: BLE001
        print(f"Download failed: {exc}")
        print("Detection will stay disabled; motion detection is unaffected.")
        return 1
    size_mb = DEST.stat().st_size / (1024 * 1024)
    print(f"Saved {DEST} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
