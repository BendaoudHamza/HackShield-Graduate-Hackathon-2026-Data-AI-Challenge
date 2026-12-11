"""Evaluate the public two-class damage model on the VehiDE validation split.

Writes ``results/vehide-public-model.json``. This makes the comparison cited in
the report reproducible: same 400 validation images as the team detector, public
Apache-2.0 weights, image-level detection at several confidence thresholds.

Usage: ``python scripts/evaluate_public_model.py`` (requires the vision extra and
the downloaded VehiDE split under ``/tmp/vehide-yolo``).
"""

from __future__ import annotations

import json
from pathlib import Path

from ultralytics import YOLO

MODEL = Path("models/vehide_damage_v2.pt")
VAL_IMAGES = Path("/tmp/vehide-yolo/images/val")
OUTPUT = Path("results/vehide-public-model.json")
THRESHOLDS = (0.10, 0.15, 0.25, 0.40)


def main() -> int:
    model = YOLO(str(MODEL))
    images = sorted(VAL_IMAGES.rglob("*.jpg")) + sorted(
        VAL_IMAGES.rglob("*.png")
    )
    table = {}
    for threshold in THRESHOLDS:
        hits = 0
        boxes = 0
        for image in images:
            result = model.predict(
                str(image), conf=threshold, imgsz=640, verbose=False
            )[0]
            found = getattr(result, "boxes", None)
            count = 0 if found is None else len(found)
            boxes += count
            hits += int(count > 0)
        table[str(threshold)] = {
            "images_with_detection": hits,
            "detection_rate": round(hits / len(images), 4) if images else 0.0,
            "total_detections": boxes,
        }
    payload = {
        "model": {
            "name": "scythe410/vehicle-damage-detection-yolo (v2)",
            "classes": list(model.names.values()),
            "license": "Apache-2.0",
            "runtime": "ultralytics YOLO, CPU, imgsz 640",
            "weights_committed": False,
        },
        "dataset": {
            "name": "VehiDE",
            "license": "Apache-2.0",
            "split": "validation",
            "images": len(images),
            "note": "all annotated images contain damage; no clean class",
        },
        "thresholds": table,
        "command": "python scripts/evaluate_public_model.py",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    for threshold, stats in table.items():
        print(
            f"conf {threshold}: {stats['images_with_detection']}/{len(images)} "
            f"({stats['detection_rate']:.1%})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
