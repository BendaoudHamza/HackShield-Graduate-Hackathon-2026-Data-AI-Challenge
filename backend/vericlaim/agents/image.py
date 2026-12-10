"""Image agent: photo quality checks and YOLOv8-seg damage evidences.

Vector drawings (the kit's SVG files) and a missing weight file are explicit errors.
The agent still returns an ``AgentOutput`` and never writes the EvidenceStore.
"""

from __future__ import annotations

import asyncio
import math
import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from vericlaim.schemas import AgentOutput, ClassifiedFile, ErrorRecord, Evidence
from vericlaim.schemas.common import ErrorState

AGENT = "agent.image"
MODEL_NAME = "yolov8-seg"

#: File the training notebook must copy into ``models/``. Git ignores ``*.pt``.
WEIGHTS_FILENAME = "vehide-yolov8-seg.pt"

#: Training and inference resolution. The notebook must use the same value.
IMGSZ = 640

#: Detections at or above this YOLO confidence become evidences.
CONFIDENCE_THRESHOLD = 0.25

#: Shortest side, in pixels, accepted as a usable photo.
MIN_SIDE_PX = 64

#: Laplacian variance below this is treated as blur.
MIN_LAPLACIAN_VARIANCE = 100.0

#: Mean grayscale brightness must stay inside this inclusive range.
MIN_BRIGHTNESS = 40.0
MAX_BRIGHTNESS = 220.0

#: VehiDE class codes (Vietnamese) -> English damage class used in evidences.
VEHIDE_CLASSES: dict[str, str] = {
    "be_den": "broken-lamp",
    "mat_bo_phan": "missing-part",
    "mop_lom": "dent",
    "rach": "tear",
    "thung": "puncture",
    "tray_son": "scratch",
    "vo_kinh": "broken-glass",
}

_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Detection:
    """One damage instance returned by a detector. Coordinates are pixels."""

    damage_class: str
    confidence: float
    bbox: tuple[float, float, float, float]
    mask_area_ratio: float
    #: Class name as the model outputs it (VehiDE code), when it differs from ``damage_class``.
    source_class: str | None = None


@dataclass(frozen=True)
class QualityReport:
    """Result of the resolution, blur and brightness checks."""

    ok: bool
    state: ErrorState | None = None
    reason: str | None = None


Detector = Callable[[Path], Sequence[Detection]]
QualityCheck = Callable[[Path], QualityReport]

#: Loaded YOLO models, keyed by weights path and modification time (loaded once per process).
_DETECTORS: dict[tuple[str, float], Detector] = {}
_DETECTORS_LOCK = threading.Lock()


async def run_image_agent(
    files: Sequence[ClassifiedFile],
    *,
    weights_path: Path | None = None,
    detector: Detector | None = None,
    quality_check: QualityCheck | None = None,
) -> AgentOutput:
    """Turn damage photos into image evidences.

    Args:
        files: Classified attachments. Only ``kind == "damage_photo"`` is processed.
        weights_path: YOLO weights. Defaults to ``Settings.yolo_weights_path``.
        detector: Replacement for YOLOv8, used by tests. Production loads the weights.
        quality_check: Replacement for the OpenCV checks, used by tests.

    Returns:
        Evidences for each detection, or one ``no-damage`` evidence per readable photo
        with nothing above the threshold. Errors use ``low_quality`` or ``extraction_failed``.
    """
    check = quality_check or assess_image_quality
    evidences: list[Evidence] = []
    errors: list[ErrorRecord] = []
    stems: set[str] = set()
    resolved: Detector | None = detector
    detector_note: str | None = None

    for file in files:
        if file.kind != "damage_photo":
            continue
        if not file.exists:
            errors.append(_error("invalid_input", f"{file.name}: missing file"))
            continue
        if not file.raster:
            errors.append(_error("low_quality", f"{file.name}: vector illustration, not a photo"))
            continue

        # OpenCV and YOLO are blocking: run them in a thread so the event loop (the API and
        # the orchestrator's timeouts) keeps running.
        quality = await asyncio.to_thread(check, file.path)
        if not quality.ok:
            errors.append(
                _error(
                    quality.state or "low_quality",
                    f"{file.name}: {quality.reason or 'image quality check failed'}",
                )
            )
            continue

        if resolved is None and detector_note is None:
            resolved, detector_note = await asyncio.to_thread(_load_detector, weights_path)
        if resolved is None:
            errors.append(_error("extraction_failed", f"{file.name}: {detector_note}"))
            continue

        try:
            raw = await asyncio.to_thread(_run_detector, resolved, file.path)
        except Exception:
            errors.append(_error("extraction_failed", f"{file.name}: damage detection failed"))
            continue

        usable = [item for item in raw if _usable(item)]
        if len(usable) != len(raw):
            errors.append(_error("extraction_failed", f"{file.name}: invalid detection"))
            if not usable:
                continue
        kept = [item for item in usable if item.confidence >= CONFIDENCE_THRESHOLD]
        stem = _unique_stem(_slug(Path(file.name).stem), stems)
        if not kept:
            evidences.append(_no_damage(file, stem))
            continue
        for index, item in enumerate(kept, start=1):
            evidences.append(_detection_evidence(file, stem, index, item))

    return AgentOutput(agent=AGENT, evidences=evidences, errors=errors)


def assess_image_quality(path: Path) -> QualityReport:
    """Check that a raster photo is large, sharp and reasonably exposed.

    OpenCV is optional. When it is missing the report says so and does not raise.
    """
    try:
        import cv2
    except ImportError:
        return QualityReport(
            ok=False, state="extraction_failed", reason="image quality library unavailable"
        )

    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        return QualityReport(ok=False, state="extraction_failed", reason="unreadable image")

    height, width = image.shape[:2]
    if width < MIN_SIDE_PX or height < MIN_SIDE_PX:
        return QualityReport(
            ok=False,
            state="low_quality",
            reason=f"resolution {width}x{height} is below {MIN_SIDE_PX}px",
        )

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    if blur < MIN_LAPLACIAN_VARIANCE:
        return QualityReport(
            ok=False,
            state="low_quality",
            reason=f"image is too blurry (laplacian variance {blur:.0f})",
        )
    if not MIN_BRIGHTNESS <= brightness <= MAX_BRIGHTNESS:
        return QualityReport(
            ok=False,
            state="low_quality",
            reason=f"brightness {brightness:.0f} is outside the usable range",
        )
    return QualityReport(ok=True)


def _load_detector(weights_path: Path | None) -> tuple[Detector | None, str | None]:
    """Return a YOLO detector, or the reason it could not be loaded."""
    if weights_path is None:
        from vericlaim.config import get_settings

        weights_path = get_settings().yolo_weights_path
    if not weights_path.is_file():
        return None, "damage model unavailable"
    key = (str(weights_path.resolve()), weights_path.stat().st_mtime)
    with _DETECTORS_LOCK:
        cached = _DETECTORS.get(key)
        if cached is not None:
            return cached, None
        try:
            detector = _yolo_detector(weights_path)
        except ImportError:
            return None, "damage model unavailable"
        except Exception:
            return None, "damage model could not be loaded"
        _DETECTORS[key] = detector
        return detector, None


def _run_detector(detector: Detector, path: Path) -> list[Detection]:
    return list(detector(path))


def english_class(name: str) -> str:
    """English damage class for a model class name (VehiDE codes are translated)."""
    return VEHIDE_CLASSES.get(name.strip().lower(), name)


def _yolo_detector(weights: Path) -> Detector:
    """Build a detector from local YOLOv8-seg weights. Imports ultralytics lazily."""
    from ultralytics import YOLO

    model = YOLO(str(weights))

    def detect(path: Path) -> list[Detection]:
        found: list[Detection] = []
        results = model.predict(
            source=str(path), imgsz=IMGSZ, conf=CONFIDENCE_THRESHOLD, verbose=False
        )
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            names = getattr(result, "names", {}) or {}
            height, width = result.orig_shape
            area = float(height * width)
            masks = getattr(result, "masks", None)
            mask_data = None if masks is None else getattr(masks, "data", None)
            for index, box in enumerate(boxes):
                class_id = int(box.cls[0])
                coords = tuple(float(value) for value in box.xyxy[0].tolist())
                ratio = 0.0
                if mask_data is not None and area > 0 and index < len(mask_data):
                    ratio = float(mask_data[index].sum()) / area
                if len(coords) != 4:
                    continue
                raw_class = str(names.get(class_id, class_id))
                damage_class = english_class(raw_class)
                found.append(
                    Detection(
                        damage_class=damage_class,
                        confidence=float(box.conf[0]),
                        bbox=(coords[0], coords[1], coords[2], coords[3]),
                        mask_area_ratio=ratio,
                        source_class=raw_class if raw_class != damage_class else None,
                    )
                )
        return found

    return detect


def _detection_evidence(file: ClassifiedFile, stem: str, index: int, item: Detection) -> Evidence:
    """One evidence for one detection, using the ids agreed in the integration guide."""
    class_slug = _slug(item.damage_class)
    ratio = min(item.mask_area_ratio, 1.0)
    label = item.damage_class.replace("-", " ").replace("_", " ")
    attributes: dict[str, object] = {
        "damage_class": item.damage_class,
        "bbox": [item.bbox[0], item.bbox[1], item.bbox[2], item.bbox[3]],
        "mask_area_ratio": ratio,
        "model": MODEL_NAME,
        "image_quality": "ok",
    }
    if item.source_class:
        attributes["source_class"] = item.source_class
    return Evidence(
        evidence_id=f"ev-image-{stem}-{class_slug}-{index}",
        source_type="image",
        source_ref=f"{file.name}#det-{index}",
        claim=f"The photo shows a {label} (YOLOv8-seg, confidence {item.confidence:.2f}).",
        confidence=item.confidence,
        attributes=attributes,
    )


def _no_damage(file: ClassifiedFile, stem: str) -> Evidence:
    """A photo with no detection is itself a citable fact."""
    return Evidence(
        evidence_id=f"ev-image-{stem}-no-damage",
        source_type="image",
        source_ref=f"{file.name}#no-damage",
        claim=f"The photo {file.name} shows no damage above the detection threshold.",
        confidence=1.0 - CONFIDENCE_THRESHOLD,
        attributes={"damage_class": "none", "model": MODEL_NAME, "image_quality": "ok"},
    )


def _usable(item: Detection) -> bool:
    """Reject a detection the schema could not store safely."""
    coords = item.bbox
    return (
        bool(item.damage_class.strip())
        and math.isfinite(item.confidence)
        and 0.0 <= item.confidence <= 1.0
        and len(coords) == 4
        and all(math.isfinite(value) for value in coords)
        and math.isfinite(item.mask_area_ratio)
        and item.mask_area_ratio >= 0.0
    )


def _unique_stem(stem: str, used: set[str]) -> str:
    """Keep evidence ids unique when two photos share a file name."""
    if stem not in used:
        used.add(stem)
        return stem
    number = 2
    while f"{stem}-{number}" in used:
        number += 1
    chosen = f"{stem}-{number}"
    used.add(chosen)
    return chosen


def _slug(value: str) -> str:
    """Lowercase token safe inside ``ev-[a-z0-9-]+``."""
    slug = _SLUG.sub("-", value.lower()).strip("-")
    return slug or "photo"


def _error(state: ErrorState, message: str) -> ErrorRecord:
    """An error that names the file and never includes a filesystem path."""
    return ErrorRecord(state=state, source=AGENT, message=message)
