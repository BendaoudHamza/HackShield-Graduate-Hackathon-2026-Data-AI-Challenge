"""Evaluate the fine-tuned damage detector on the VehiDE validation split.

Writes ``results/vehide-own-model.json`` with box mAP, per-class AP and image-level
detection rate. Usage: ``python scripts/evaluate_damage_model.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

from ultralytics import YOLO

DATA_YAML = Path("/tmp/vehide-yolo/data.yaml")
VAL_IMAGES = Path("/tmp/vehide-yolo/images/val")
MODEL = Path("models/vehide_damage_yolo11n.pt")
OUTPUT = Path("results/vehide-own-model.json")


def main() -> int:
    model = YOLO(str(MODEL))
    metrics = model.val(data=str(DATA_YAML), imgsz=320, device="cpu", verbose=False)
    per_class = {}
    for index, name in (metrics.names or {}).items():
        try:
            per_class[name] = {
                "precision": round(float(metrics.box.p[index]), 4),
                "recall": round(float(metrics.box.r[index]), 4),
                "ap50": round(float(metrics.box.ap50[index]), 4),
                "ap50_95": round(float(metrics.box.ap[index]), 4),
            }
        except Exception:
            continue

    images = sorted(VAL_IMAGES.rglob("*.jpg")) + sorted(
        VAL_IMAGES.rglob("*.png")
    )
    hits = 0
    for image in images:
        result = model.predict(str(image), conf=0.25, imgsz=320, verbose=False)[0]
        boxes = getattr(result, "boxes", None)
        if boxes is not None and len(boxes):
            hits += 1

    payload = {
        "model": {
            "name": "vericlaim-damage-yolo11n",
            "base": "yolo11n.pt (COCO-pretrained)",
            "classes": list(model.names.values()),
            "training": {
                "dataset": "VehiDE (Apache-2.0)",
                "train_images": 2500,
                "val_images": 400,
                "epochs": 20,
                "imgsz": 320,
                "batch": 16,
                "device": "cpu",
            },
            "license": "trained by the team; weights not committed",
        },
        "box_map50": round(float(metrics.box.map50), 4),
        "box_map50_95": round(float(metrics.box.map), 4),
        "per_class": per_class,
        "image_level": {
            "images": len(images),
            "detected": hits,
            "detection_rate": round(hits / len(images), 4) if images else 0.0,
            "confidence_threshold": 0.25,
        },
        "command": "python scripts/evaluate_damage_model.py",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        f"mAP50 {payload['box_map50']} · mAP50-95 {payload['box_map50_95']} · "
        f"detection {payload['image_level']['detected']}/{len(images)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
