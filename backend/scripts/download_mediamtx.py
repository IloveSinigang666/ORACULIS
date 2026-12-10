"""Download the MediaMTX binary (Windows amd64) for local streaming.

Usage:
    uv run python scripts/download_mediamtx.py

Fetches the latest release from GitHub and extracts mediamtx.exe +
infra/mediamtx.yml into infra/mediamtx/.
"""

import json
import sys
import urllib.request
import zipfile
from io import BytesIO
from pathlib import Path

API = "https://api.github.com/repos/bluenviron/mediamtx/releases/latest"
DEST_DIR = Path(__file__).resolve().parents[2] / "infra" / "mediamtx"


def main() -> int:
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    print("Resolving latest MediaMTX release...")
    with urllib.request.urlopen(API, timeout=30) as response:  # noqa: S310
        release = json.load(response)

    asset = next(
        (
            a
            for a in release.get("assets", [])
            if "windows_amd64" in a.get("name", "") and a["name"].endswith(".zip")
        ),
        None,
    )
    if asset is None:
        print("No windows_amd64 zip found in latest release.")
        return 1

    print(f"Downloading {asset['name']} ({asset['size'] // (1024 * 1024)} MB)...")
    with urllib.request.urlopen(asset["browser_download_url"], timeout=300) as response:  # noqa: S310
        archive = BytesIO(response.read())

    with zipfile.ZipFile(archive) as z:
        for member in z.namelist():
            if member.endswith(("mediamtx.exe", "mediamtx.yml")):
                z.extract(member, DEST_DIR)

    extracted = list(DEST_DIR.rglob("mediamtx.exe"))
    print("Extracted to:", extracted[0] if extracted else DEST_DIR)
    print("Run: infra\\mediamtx\\mediamtx.exe infra\\mediamtx.yml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
