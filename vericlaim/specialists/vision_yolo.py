"""Damage detector wrapper (YOLO fine-tuned on VehiDE). Optional: ``pip install -e ".[vision]"``.

Weights are looked up in ``$VERICLAIM_YOLO_WEIGHTS`` then ``models/vehide_yolo26s.pt``, and must match their SHA-256
in ``models/weights.sha256``. Per-class thresholds come from ``config/vision_thresholds.yaml`` (hand-set priors,
frozen at rules-freeze). If the weights are missing, the hash does not match or Ultralytics is not installed,
``load_detector_checked()`` returns ``(None, reason)`` and photos are recorded as not analysed, with that reason.

Inference is deterministic: CPU, the training image size, no test-time augmentation, no half precision, fixed NMS
settings, detections sorted. The detector reports damage types only: no car zone and no severity.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WEIGHTS = ROOT / "models" / "vehide_yolo26s.pt"
HASH_FILE = ROOT / "models" / "weights.sha256"
THRESHOLDS_FILE = ROOT / "config" / "vision_thresholds.yaml"
NMS_IOU = 0.7  # Ultralytics default, pinned
MAX_DET = 300  # Ultralytics default, pinned


def _import_ultralytics():
    """Import Ultralytics without letting it change the rest of the pipeline.

    Ultralytics replaces ``PIL.Image.open`` process-wide with a wrapper that, on an unidentified image, tries to
    pip-install ``pi-heif`` and then fails with ``ModuleNotFoundError``: a corrupted photo would no longer be
    reported as unreadable. We restore Pillow's own ``Image.open`` and switch off Ultralytics' runtime auto-install.
    """
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    from PIL import Image

    before = Image.open
    import ultralytics
    import ultralytics.utils.patches as patches

    Image.open = getattr(patches, "_image_open", before)
    return ultralytics


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_sha256(weights: Path, hash_file: Path = HASH_FILE) -> str | None:
    """The recorded hash for ``weights`` (by file name) in a ``sha256sum`` file, or None."""
    if not hash_file.is_file():
        return None
    for line in hash_file.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == weights.name:
            return parts[0].lower()
    return None


def load_thresholds(path: Path = THRESHOLDS_FILE) -> dict:
    import yaml  # PyYAML comes with ultralytics (the vision extra)

    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    th = {str(k): float(v) for k, v in cfg["thresholds"].items()}
    if not all(0.0 < v < 1.0 for v in th.values()):
        raise ValueError("thresholds must be in (0, 1)")
    weak = {str(c) for c in cfg.get("weak_classes", [])}
    if not weak <= set(th):
        raise ValueError(f"weak_classes not in thresholds: {sorted(weak - set(th))}")
    return {"thresholds": th, "weak_classes": weak, "imgsz": int(cfg["imgsz"]), "version": cfg.get("version")}


def apply_thresholds(raw: list[dict], thresholds: dict[str, float], weak_classes: set[str]) -> tuple[list[dict], str]:
    """Keep the detections at or above their class threshold; map the kept set to a support level.

    ``"strong"``: at least one kept detection outside ``weak_classes``. ``"weak"``: kept detections are all weak
    classes (scratch). ``"none"``: nothing kept - missing support, never a contradiction (D-10).
    A class without a threshold is dropped (fail closed).
    """
    kept = [{**d, "threshold": thresholds[d["class"]]} for d in raw
            if d["class"] in thresholds and d["confidence"] >= thresholds[d["class"]]]
    kept.sort(key=lambda d: (-d["confidence"], d["class"], d["box_xyxy"]))
    if not kept:
        return kept, "none"
    return kept, "weak" if all(d["class"] in weak_classes for d in kept) else "strong"


class YoloDamageDetector:
    def __init__(self, weights: Path, sha256: str, config: dict):
        YOLO = _import_ultralytics().YOLO  # noqa: N806

        self.weights = weights
        self.sha256 = sha256
        self.thresholds: dict[str, float] = config["thresholds"]
        self.weak_classes: set[str] = config["weak_classes"]
        self.imgsz: int = config["imgsz"]
        self.model = YOLO(str(weights))
        names = set(self.model.names.values())
        if names != set(self.thresholds):
            raise ValueError(f"threshold classes {sorted(self.thresholds)} do not match model classes {sorted(names)}")

    def raw_detections(self, path: Path) -> list[dict]:
        from ultralytics.utils.patches import imread

        # Decode by content, not by file extension: a photo saved as .pdf is still analysed (D-19).
        image = imread(str(path))
        if image is None:
            raise ValueError(f"could not decode {path.name}")
        res = self.model.predict(image, conf=min(self.thresholds.values()), iou=NMS_IOU, imgsz=self.imgsz,
                                 device="cpu", half=False, augment=False, agnostic_nms=False, max_det=MAX_DET,
                                 verbose=False)[0]
        h, w = res.orig_shape
        out = []
        for box, cls, conf in zip(res.boxes.xyxy.tolist(), res.boxes.cls.tolist(), res.boxes.conf.tolist(),
                                  strict=True):
            x0, y0, x1, y1 = box
            out.append({"class": res.names[int(cls)], "confidence": round(conf, 3),
                        "box_xyxy": [round(v, 1) for v in box],
                        "area_fraction": round(max(0.0, (x1 - x0) * (y1 - y0)) / (w * h), 4)})
        return out

    def detect(self, path: Path) -> dict:
        kept, support = apply_thresholds(self.raw_detections(path), self.thresholds, self.weak_classes)
        return {"detections": kept, "support": support, "model": self.weights.name, "model_sha256": self.sha256,
                "imgsz": self.imgsz}


def load_detector_checked(weights: Path | None = None, hash_file: Path = HASH_FILE,
                          thresholds_file: Path = THRESHOLDS_FILE) -> tuple[YoloDamageDetector | None, str]:
    """``(detector, "loaded")`` or ``(None, reason)``. Checks run in order: weights file, SHA-256, Ultralytics,
    thresholds config, model load."""
    weights = Path(weights or os.environ.get("VERICLAIM_YOLO_WEIGHTS", DEFAULT_WEIGHTS))
    if not weights.is_file():
        return None, f"weights not found ({weights.name})"
    expected = expected_sha256(weights, hash_file)
    if expected is None:
        return None, f"no recorded SHA-256 for {weights.name} in {hash_file.name}"
    actual = sha256_of(weights)
    if actual != expected:
        return None, f"SHA-256 mismatch for {weights.name} (expected {expected[:12]}..., got {actual[:12]}...)"
    try:
        _import_ultralytics()
    except ImportError:
        return None, 'ultralytics not installed (pip install -e ".[vision]")'
    try:
        config = load_thresholds(thresholds_file)
    except Exception as exc:
        return None, f"invalid thresholds config {thresholds_file.name}: {type(exc).__name__}: {exc}"
    try:
        return YoloDamageDetector(weights, actual, config), "loaded"
    except Exception as exc:
        return None, f"model could not be loaded: {type(exc).__name__}: {exc}"


def load_detector() -> YoloDamageDetector | None:
    return load_detector_checked()[0]
