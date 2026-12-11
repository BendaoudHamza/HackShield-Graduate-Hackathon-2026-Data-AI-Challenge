"""Detector threshold study: image-level recall vs confidence on VehiDE validation.

Usage: ``python scripts/analyze_detector.py --model models/vehide_damage_yolo11n.pt``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ultralytics import YOLO

VAL_IMAGES = Path("/tmp/vehide-yolo/images/val")
THRESHOLDS = (0.10, 0.15, 0.20, 0.25, 0.40)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="models/vehide_damage_yolo11n.pt")
    parser.add_argument(
        "--out", default="results/detector-thresholds.json"
    )
    args = parser.parse_args()

    model = YOLO(args.model)
    images = sorted(VAL_IMAGES.glob("*.jpg"))
    table = {}
    for threshold in THRESHOLDS:
        hits = 0
        detections = 0
        for image in images:
            result = model.predict(
                str(image), conf=threshold, imgsz=320, verbose=False
            )[0]
            boxes = getattr(result, "boxes", None)
            count = 0 if boxes is None else len(boxes)
            detections += count
            hits += int(count > 0)
        table[str(threshold)] = {
            "images_with_detection": hits,
            "detection_rate": round(hits / len(images), 4) if images else 0.0,
            "total_detections": detections,
        }
    payload = {
        "model": args.model,
        "validation_images": len(images),
        "thresholds": table,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    for threshold, stats in table.items():
        print(
            f"conf {threshold}: {stats['images_with_detection']}/{len(images)} "
            f"({stats['detection_rate']:.3f}) · {stats['total_detections']} boxes"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
