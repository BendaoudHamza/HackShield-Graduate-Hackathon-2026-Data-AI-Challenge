"""Damage detector wrapper (YOLO fine-tuned on VehiDE). Optional: ``pip install -e ".[vision]"``.

Weights are looked up in ``$VERICLAIM_YOLO_WEIGHTS`` then ``models/vehide-yolo26s.pt``. If neither exists, or
Ultralytics is not installed, ``load_detector()`` returns None and photos are recorded as unanalysed.
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_WEIGHTS = Path(__file__).resolve().parents[2] / "models" / "vehide-yolo26s.pt"
CONF_THRESHOLD = 0.25
MAJOR_CLASSES = {"broken glass", "missing part", "missing part other", "puncture"}


class YoloDamageDetector:
    def __init__(self, weights: Path):
        from ultralytics import YOLO

        self.weights = weights
        self.model = YOLO(str(weights))

    def detect(self, path: Path) -> dict:
        res = self.model.predict(str(path), conf=CONF_THRESHOLD, verbose=False)[0]
        h, w = res.orig_shape
        dets, area = [], 0.0
        for box, cls, conf in zip(res.boxes.xyxy.tolist(), res.boxes.cls.tolist(), res.boxes.conf.tolist(),
                                  strict=True):
            x0, y0, x1, y1 = box
            frac = max(0.0, (x1 - x0) * (y1 - y0)) / (w * h)
            area += frac
            dets.append({"class": res.names[int(cls)], "confidence": round(conf, 3),
                         "box_xyxy": [round(v, 1) for v in box], "area_fraction": round(frac, 4)})
        if not dets:
            severity, confidence = "none", 0.6  # absence of detections is weak evidence
        else:
            classes = {d["class"] for d in dets}
            severity = "major" if (area > 0.15 or classes & MAJOR_CLASSES) else "moderate" if area > 0.03 else "minor"
            confidence = max(d["confidence"] for d in dets)
        return {"detections": dets, "severity": severity, "confidence": confidence, "model": self.weights.name}


def load_detector() -> YoloDamageDetector | None:
    weights = Path(os.environ.get("VERICLAIM_YOLO_WEIGHTS", DEFAULT_WEIGHTS))
    if not weights.is_file():
        return None
    try:
        return YoloDamageDetector(weights)
    except ImportError:
        return None
