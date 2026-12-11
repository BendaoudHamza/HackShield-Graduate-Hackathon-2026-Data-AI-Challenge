"""Download the optional fine-tuned car-damage model.

The weights are Apache-2.0 (scythe410/vehicle-damage-detection-yolo, v2) and are not
committed to the repository. Usage: ``python scripts/download_vision_model.py``.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

URL = (
    "https://huggingface.co/scythe410/vehicle-damage-detection-yolo/"
    "resolve/main/v2.pt"
)
DEST = Path("models/vehide_damage_v2.pt")


def main() -> int:
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if DEST.is_file() and DEST.stat().st_size > 0:
        print(f"model already present: {DEST}")
        return 0
    print(f"downloading {URL}")
    urllib.request.urlretrieve(URL, DEST)
    print(f"model written to {DEST} ({DEST.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
