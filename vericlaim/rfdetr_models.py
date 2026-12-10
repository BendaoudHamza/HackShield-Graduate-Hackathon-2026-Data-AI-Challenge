"""Optional RF-DETR segmentation models from AutoScan AI (Tarpit59/car-damage-and-parts-segmentation).

  models/rfdetr/checkpoint_damage.pth  - RFDETRSegMedium, 6 damage classes (CarDD)
  models/rfdetr/checkpoint_parts.pth   - RFDETRSegNano, 19 car-part classes

The checkpoints are published by the author on Google Drive (link in the repo README), not on
Hugging Face: download them by hand, then `pip install rfdetr`. When either is missing, VeriClaim
simply does not use it (YOLO models keep working). The adapters below expose the small subset of
the Ultralytics result API that vision.DamageAnalyzer reads (names, boxes.xyxy/cls/conf, masks.xy).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np

from .config import MODELS_DIR

RFDETR_DIR = Path(os.environ.get("VERICLAIM_RFDETR_DIR", MODELS_DIR / "rfdetr"))
DAMAGE_CKPT = RFDETR_DIR / "checkpoint_damage.pth"
PARTS_CKPT = RFDETR_DIR / "checkpoint_parts.pth"

DAMAGE_NAMES = ["crack", "dent", "shattered_glass", "broken_lamp", "scratch", "flat_tire"]
PARTS_RAW = ["Diggi_Back_Door", "Diggi_Back_Door_Glass", "Fender", "Front_Bumper", "Front_Door", "Front_Door_Glass",
             "Front_Windshield_Glass", "Grill", "Headlight", "Hood_Bonnet", "Quarter_Panel", "Rear_Bumper",
             "Rear_Door", "Rear_Door_Glass", "Roof", "Running_Board", "Side_Mirror", "Taillight", "tyre"]
# AutoScan raw part -> VeriClaim (YOLO carparts) vocabulary
PARTS_MAP = {"Diggi_Back_Door": "tailgate", "Diggi_Back_Door_Glass": "back_glass", "Fender": "fender",
             "Front_Bumper": "front_bumper", "Front_Door": "front_door", "Front_Door_Glass": "front_door_glass",
             "Front_Windshield_Glass": "front_glass", "Grill": "grille", "Headlight": "front_light",
             "Hood_Bonnet": "hood", "Quarter_Panel": "quarter_panel", "Rear_Bumper": "back_bumper",
             "Rear_Door": "rear_door", "Rear_Door_Glass": "back_door_glass", "Roof": "roof",
             "Running_Board": "running_board", "Side_Mirror": "side_mirror", "Taillight": "back_light",
             "tyre": "wheel"}


class _Boxes:
    def __init__(self, xyxy, cls, conf):
        self.xyxy, self.cls, self.conf = _L(xyxy), _L(cls), _L(conf)


class _L(list):
    def tolist(self):
        return list(self)


class _Masks:
    def __init__(self, polys):
        self.xy = polys


class _Result:
    def __init__(self, boxes, masks):
        self.boxes, self.masks = boxes, masks


def _mask_to_poly(m: np.ndarray):
    import cv2

    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return None
    return max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float32)


class RFDETRSeg:
    """Ultralytics-like wrapper around an RF-DETR segmentation checkpoint."""

    def __init__(self, ckpt: Path, kind: str):
        import rfdetr

        self.kind = kind
        if kind == "damage":
            self.model = rfdetr.RFDETRSegMedium(pretrain_weights=str(ckpt), resolution=960)
            self.names = dict(enumerate(DAMAGE_NAMES))
        else:
            self.model = rfdetr.RFDETRSegNano(pretrain_weights=str(ckpt), resolution=960)
            self.names = {i: PARTS_MAP[n] for i, n in enumerate(PARTS_RAW)}

    def predict(self, img_bgr: np.ndarray, conf: float = 0.4, verbose: bool = False):
        from PIL import Image

        det = self.model.predict(Image.fromarray(img_bgr[:, :, ::-1]), threshold=max(conf, 0.40))
        polys = [(_mask_to_poly(m) if m is not None else None) for m in (det.mask if det.mask is not None else [])]
        keep = [i for i in range(len(det.class_id)) if det.mask is None or polys[i] is not None]
        boxes = _Boxes([det.xyxy[i].tolist() for i in keep], [int(det.class_id[i]) for i in keep],
                       [float(det.confidence[i]) for i in keep])
        masks = _Masks([polys[i] for i in keep]) if det.mask is not None else None
        return [_Result(boxes, masks)]


def available() -> dict[str, Any]:
    try:
        import rfdetr  # noqa: F401
        lib = True
    except ImportError:
        lib = False
    return {"library": lib, "damage_checkpoint": DAMAGE_CKPT.exists(), "parts_checkpoint": PARTS_CKPT.exists()}


def load(kind: str) -> RFDETRSeg | None:
    ckpt = DAMAGE_CKPT if kind == "damage" else PARTS_CKPT
    if not ckpt.exists():
        return None
    try:
        return RFDETRSeg(ckpt, kind)
    except Exception:  # noqa: BLE001 - optional model: never break the pipeline
        return None
