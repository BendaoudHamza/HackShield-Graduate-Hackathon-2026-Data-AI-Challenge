"""Damage detection on raster photos with the YOLO11s model fine-tuned on VehiDE.

Pure helpers (no model needed, unit-tested with fake detections):
- `summarize(detections, width, height)`: evidence attributes, including the severity rule.
- `draw_detections(image_bytes, detections)`: annotated JPEG for the report and the demo.

Model access (`detect`) imports ultralytics lazily and always runs on the device named by the
VERICLAIM_DEVICE environment variable, default "cpu", so a GPU busy with training is never used
unless explicitly requested.

Severity rule (documented in models/README.md, thresholds are constants below):
- none:     no detection at or above the confidence threshold;
- severe:   total box area >= SEVERE_AREA_PCT of the photo, or a missing_part / broken_glass
            detection, or >= SEVERE_MIN_REGIONS regions;
- minor:    only scratches and total box area < MINOR_MAX_AREA_PCT;
- moderate: everything else.
`image_region` is the coarse position of the largest box in the PHOTO (left/center/right x
top/bottom). It is not a car part: VehiDE has no part labels.

Privacy: every VehiDE photo carries a burnt-in stamp in its top-left corner (inspector login,
licence plate "BKS: ...", timestamp). `blur_stamp` pixelates and blurs that region, and every
image this module renders for people (`draw_detections`, `privacy_copy`) goes through it. The
detector itself (`detect`) reads the original file, so detections are unchanged. The region is
STAMP_REGION (fractions of width and height), overridable with VERICLAIM_STAMP_REGION="0.45,0.12".

Cold start: `warm_up()` loads the model and runs one dummy inference; the demo app calls it once
at start. `load_stats()` reports the load and warm-up times for trace.json.
"""

import io
import json
import os
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from vericlaim.config import DAMAGE_MODEL_PATH, REPO_ROOT

CLASSES_FILE = REPO_ROOT / "training" / "classes.json"
CONF_THRESHOLD = 0.25
DEFAULT_IMGSZ = 640
# Confidence of a "no damage detected" evidence: the detector misses many boxes (test recall 0.47),
# so seeing nothing is weak evidence of no damage.
NO_DETECTION_CONFIDENCE = 0.5
SEVERE_AREA_PCT = 25.0
SEVERE_MIN_REGIONS = 4
SEVERE_CLASSES = frozenset({"missing_part", "broken_glass"})
MINOR_MAX_AREA_PCT = 5.0
MINOR_ONLY_CLASSES = frozenset({"scratch"})
METHOD = "yolo11s"
BOX_COLOR = "#f47230"
# VehiDE stamp: 3 text lines in about the top 8% x 20-35% of the frame on 800x600, 1066x600 and
# 1632x1224 photos; the default leaves a margin.
STAMP_REGION = (0.45, 0.12)  # (width fraction, height fraction) from the top-left corner


def device() -> str:
    """Inference device: VERICLAIM_DEVICE if set, otherwise CPU."""
    return os.environ.get("VERICLAIM_DEVICE", "").strip() or "cpu"


@lru_cache(maxsize=1)
def class_names() -> dict[int, str]:
    """YOLO class id -> English class name, from training/classes.json."""
    spec = json.loads(CLASSES_FILE.read_text(encoding="utf-8"))["classes"]
    return {int(c["id"]): c["en"] for c in spec}


@dataclass(frozen=True)
class Detection:
    """One detected damage region; box in pixels of the original photo."""

    cls: str
    confidence: float
    box: tuple[float, float, float, float]
    area_pct: float

    def to_dict(self) -> dict[str, Any]:
        """JSON form stored in the evidence attributes."""
        return {
            "class": self.cls,
            "confidence": round(self.confidence, 4),
            "box": [round(v, 1) for v in self.box],
            "area_pct": round(self.area_pct, 2),
        }


def make_detection(cls: str, confidence: float, box: tuple[float, ...], width: int, height: int) -> Detection:
    """Detection with its box area as a % of the photo."""
    x1, y1, x2, y2 = (float(v) for v in box)
    area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    return Detection(cls, float(confidence), (x1, y1, x2, y2), 100.0 * area / max(1, width * height))


def severity(detections: list[Detection], total_area_pct: float) -> str:
    """The documented severity rule (see module docstring)."""
    if not detections:
        return "none"
    classes = {d.cls for d in detections}
    if total_area_pct >= SEVERE_AREA_PCT or classes & SEVERE_CLASSES or len(detections) >= SEVERE_MIN_REGIONS:
        return "severe"
    if classes <= MINOR_ONLY_CLASSES and total_area_pct < MINOR_MAX_AREA_PCT:
        return "minor"
    return "moderate"


def image_region(box: tuple[float, float, float, float], width: int, height: int) -> str:
    """Coarse position of a box centre in the photo, e.g. 'center-bottom' (not a car part)."""
    cx, cy = (box[0] + box[2]) / 2 / max(1, width), (box[1] + box[3]) / 2 / max(1, height)
    horizontal = "left" if cx < 1 / 3 else "center" if cx < 2 / 3 else "right"
    return f"{horizontal}-{'top' if cy < 0.5 else 'bottom'}"


def summarize(detections: list[Detection], width: int, height: int) -> dict[str, Any]:
    """Evidence attributes for one photo. Total area sums boxes (overlaps counted twice), capped at 100."""
    dets = sorted(detections, key=lambda d: -d.confidence)
    total = min(100.0, sum(d.area_pct for d in dets))
    largest = max(dets, key=lambda d: d.area_pct) if dets else None
    return {
        "method": METHOD,
        "damage_detected": bool(dets),
        "damage_types": sorted({d.cls for d in dets}),
        "n_regions": len(dets),
        "max_confidence": round(dets[0].confidence, 4) if dets else None,
        "total_damage_area_pct": round(total, 2),
        "image_region": image_region(largest.box, width, height) if largest else None,
        "image_region_note": "position of the largest box in the photo, not a car part",
        "severity": severity(dets, total),
        "image_size": [width, height],
        "confidence_threshold": CONF_THRESHOLD,
        "detections": [d.to_dict() for d in dets],
    }


def describe(attrs: dict[str, Any]) -> str:
    """Claim text, e.g. '2 damage regions detected (dent 0.81, scratch 0.47), severity moderate'."""
    dets = attrs.get("detections") or []
    if not dets:
        return (
            f"No damage region detected at confidence >= {attrs.get('confidence_threshold', CONF_THRESHOLD)}"
        )
    parts = ", ".join(f"{d['class']} {d['confidence']:.2f}" for d in dets[:5])
    more = f", +{len(dets) - 5} more" if len(dets) > 5 else ""
    noun = "region" if len(dets) == 1 else "regions"
    return f"{len(dets)} damage {noun} detected ({parts}{more}), severity {attrs['severity']}"


def evidence_confidence(attrs: dict[str, Any]) -> float:
    """Evidence confidence: the best detection, or NO_DETECTION_CONFIDENCE."""
    return (
        float(attrs["max_confidence"]) if attrs.get("max_confidence") is not None else NO_DETECTION_CONFIDENCE
    )


# ---------------------------------------------------------------- privacy


def stamp_region() -> tuple[float, float]:
    """(width, height) fractions of the stamp region: VERICLAIM_STAMP_REGION="w,h" or STAMP_REGION."""
    raw = os.environ.get("VERICLAIM_STAMP_REGION", "").strip()
    if raw:
        try:
            w, h = (float(v) for v in raw.split(","))
            if 0 < w <= 1 and 0 < h <= 1:
                return w, h
        except ValueError:
            pass
    return STAMP_REGION


def blur_stamp(img: Any, region: tuple[float, float] | None = None) -> Any:
    """Copy of a PIL image with the top-left stamp region pixelated then blurred (text unreadable)."""
    from PIL import Image, ImageFilter

    fw, fh = region or stamp_region()
    w, h = max(1, round(img.width * fw)), max(1, round(img.height * fh))
    block = max(6, round(min(img.size) / 40))  # about one stamp text line high
    patch = img.crop((0, 0, w, h))
    small = patch.resize((max(1, w // block), max(1, h // block)), Image.Resampling.BILINEAR)
    patch = small.resize((w, h), Image.Resampling.NEAREST).filter(ImageFilter.GaussianBlur(block / 2))
    out = img.copy()
    out.paste(patch, (0, 0))
    return out


def _open_for_display(image: bytes, blur: bool) -> Any:
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(io.BytesIO(image))).convert("RGB")
    return blur_stamp(img) if blur else img


def privacy_copy(image: bytes, max_side: int = 1280) -> bytes:
    """JPEG of a photo with the stamp blurred and no boxes, e.g. for a report figure."""
    return draw_detections(image, [], max_side=max_side)


# ---------------------------------------------------------------- drawing


def draw_detections(
    image: bytes, detections: list[dict[str, Any]], max_side: int = 1280, blur: bool = True
) -> bytes:
    """Annotated JPEG (longest side <= max_side) with the stamp blurred (blur=False only for tests).

    Accepts {"box"|"bbox", "class"|"label", "confidence"}; boxes are in original-photo pixels.
    """
    from PIL import ImageDraw

    img = _open_for_display(image, blur)
    scale = min(1.0, max_side / max(img.size))
    if scale < 1.0:
        img = img.resize((round(img.width * scale), round(img.height * scale)))
    draw = ImageDraw.Draw(img)
    width = max(2, round(min(img.size) / 200))
    for det in detections:
        x1, y1, x2, y2 = (float(v) * scale for v in det.get("box") or det["bbox"])
        draw.rectangle([x1, y1, x2, y2], outline=BOX_COLOR, width=width)
        label = f"{det.get('class') or det.get('label') or 'damage'} {float(det.get('confidence', 0)):.2f}"
        tx, ty = x1 + width, max(0.0, y1 - 14)
        draw.rectangle([tx - 1, ty - 1, tx + 7 * len(label), ty + 12], fill=BOX_COLOR)
        draw.text((tx + 1, ty), label, fill="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


# ---------------------------------------------------------------- model


class VisionUnavailable(RuntimeError):
    """No model file, or ultralytics cannot be imported."""


# model path -> {"load_ms": ..., "warmup_ms": ...}, filled once per process
_STATS: dict[str, dict[str, float]] = {}
# One shared YOLO model per process. Its predictor is not thread-safe, and the agents of a claim run
# in parallel (and the web server handles several claims at once): loading and every inference go
# through this lock. Re-entrant because load_model() is called with it held.
_MODEL_LOCK = threading.RLock()


@lru_cache(maxsize=2)
def _load(model_path: str) -> Any:
    if not Path(model_path).is_file():
        raise VisionUnavailable(f"model file not found: {Path(model_path).name}")
    start = time.perf_counter()
    try:
        from ultralytics import YOLO
    except Exception as exc:  # ImportError, or a broken torch install
        raise VisionUnavailable(f"ultralytics cannot be imported: {type(exc).__name__}") from exc
    model = YOLO(model_path)
    _STATS[model_path] = {"load_ms": round((time.perf_counter() - start) * 1000, 1)}
    return model


def model_imgsz(model: Any) -> int:
    """imgsz from the checkpoint's training args (fallback 640)."""
    args = (getattr(model, "ckpt", None) or {}).get("train_args") or {}
    value = args.get("imgsz") or getattr(model, "overrides", {}).get("imgsz") or DEFAULT_IMGSZ
    return int(value[0] if isinstance(value, list | tuple) else value)


def load_model(model_path: Path = DAMAGE_MODEL_PATH) -> Any:
    """The cached YOLO model; raises VisionUnavailable."""
    with _MODEL_LOCK:  # never two loads of the same file
        return _load(str(Path(model_path).resolve()))


def load_stats(model_path: Path = DAMAGE_MODEL_PATH) -> dict[str, float]:
    """Load (and warm-up, if done) time of the model in this process; {} if not loaded yet."""
    return dict(_STATS.get(str(Path(model_path).resolve()), {}))


def warm_up(model_path: Path = DAMAGE_MODEL_PATH) -> dict[str, Any]:
    """Load the model and run one dummy inference on device() (CPU by default)."""
    import numpy as np

    try:
        model = load_model(model_path)
    except VisionUnavailable as exc:
        return {"status": "unavailable", "reason": str(exc), "device": device()}
    imgsz = model_imgsz(model)
    start = time.perf_counter()
    with _MODEL_LOCK:
        model.predict(
            np.zeros((imgsz, imgsz, 3), dtype=np.uint8),
            imgsz=imgsz,
            conf=CONF_THRESHOLD,
            device=device(),
            verbose=False,
        )
    key = str(Path(model_path).resolve())
    _STATS.setdefault(key, {})["warmup_ms"] = round((time.perf_counter() - start) * 1000, 1)
    return {"status": "ready", "device": device(), "imgsz": imgsz, **_STATS[key]}


def detect(image_path: Path, model_path: Path = DAMAGE_MODEL_PATH) -> tuple[list[Detection], int, int]:
    """Run the detector on one photo; returns (detections >= threshold, width, height)."""
    model = load_model(model_path)
    names = class_names()
    with _MODEL_LOCK:
        res = model.predict(
            str(image_path), imgsz=model_imgsz(model), conf=CONF_THRESHOLD, device=device(), verbose=False
        )[0]
    height, width = (int(v) for v in res.orig_shape)
    boxes = res.boxes
    out = [
        make_detection(names.get(int(c), str(int(c))), float(p), tuple(b), width, height)
        for b, p, c in zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist(), strict=True)
        if float(p) >= CONF_THRESHOLD
    ]
    return out, width, height
