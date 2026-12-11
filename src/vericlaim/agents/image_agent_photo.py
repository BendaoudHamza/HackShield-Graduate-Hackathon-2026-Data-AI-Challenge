"""Zero-shot photo assessor for raster damage images.

Real photographs are assessed with a zero-shot detector restricted to a
damage-and-parts vocabulary. The detector (YOLO-World via ultralytics) is an optional
dependency: when the vision extra is not installed the agent reports an extraction
issue and the rest of the claim continues.

Inference is CPU-bound and therefore guarded by a timeout and cached by content hash
in :class:`vericlaim.persistence.ImageCache`; the detector call itself is injectable so
the classification logic is testable without the model.
"""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from pathlib import Path
from typing import Callable, Protocol

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.common import unique_evidence_id
from vericlaim.agents.image_agent_svg import BBox, DamageFinding, Severity
from vericlaim.agents.zones import zone_display
from vericlaim.contracts.claim import Attachment, AttachmentKind
from vericlaim.contracts.evidence import Evidence, SourceType
from vericlaim.contracts.errors import ErrorState, ValidationIssue

DETECTION_CLASSES: list[str] = [
    "front bumper",
    "rear bumper",
    "hood",
    "windshield",
    "door",
    "fender",
    "trunk",
    "dent",
    "scratch",
    "cracked glass",
    "broken headlight",
    "deformed body",
]

DAMAGE_CLASSES = frozenset(
    {
        "dent",
        "dents",
        "scratch",
        "scratches",
        "crack",
        "cracked glass",
        "glass shatter",
        "lamp broken",
        "broken headlight",
        "tire flat",
        "deformed body",
        "missing part",
        "missing_part",
        "broken_lamp",
        "broken_glass",
        "tear",
        "puncture",
    }
)

_PART_ZONES: dict[str, str] = {
    "front bumper": "front_bumper",
    "rear bumper": "rear_bumper",
    "hood": "hood",
    "windshield": "windshield",
    "door": "body",
    "fender": "front_left_fender",
    "trunk": "trunk",
}

MODEL_ID = "yolov8s-worldv2"


class VisionBackendUnavailable(RuntimeError):
    """Raised when the optional vision backend is not installed."""


class DetectorTimeout(RuntimeError):
    """Raised when detection exceeds its time budget."""


class Detection(BaseModel):
    """One detector box."""

    model_config = ConfigDict(extra="forbid")

    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: BBox


class DetectionCache(Protocol):
    """Minimal cache interface used by :func:`process_photo`."""

    def get(self, key: str) -> list[Detection] | None: ...

    def put(self, key: str, detections: list[Detection]) -> None: ...


DetectorCallable = Callable[[Path], list[Detection]]

_MODEL_CACHE: dict[str, object] = {}


def _load_model(model_path: str | None = None):
    """Load a detector once per process.

    Without ``model_path`` the zero-shot YOLO-World model is used with the generic
    class vocabulary. With ``model_path`` a fine-tuned damage model is loaded as-is,
    keeping its own class names (for example a two-class dents/scratches model).
    """
    cache_key = model_path or MODEL_ID
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]
    try:
        from ultralytics import YOLO
    except ImportError as exc:  # optional [vision] extra
        raise VisionBackendUnavailable(
            "ultralytics is not installed; install the [vision] extra"
        ) from exc
    if model_path:
        model = YOLO(model_path)
    else:
        model = YOLO(f"{MODEL_ID}.pt")
        model.set_classes(DETECTION_CLASSES)
    _MODEL_CACHE[cache_key] = model
    return model


def _predict(
    path: Path,
    model_path: str | None = None,
    confidence: float = 0.15,
) -> list[Detection]:
    model = _load_model(model_path)
    results = model.predict(
        str(path), conf=confidence, imgsz=640, verbose=False
    )
    detections: list[Detection] = []
    for result in results:
        names = getattr(result, "names", None) or {}
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            continue
        for box in boxes:
            class_index = int(box.cls[0])
            label = str(names.get(class_index, class_index)).lower()
            x1, y1, x2, y2 = (float(value) for value in box.xyxy[0])
            detections.append(
                Detection(
                    label=label,
                    confidence=round(float(box.conf[0]), 4),
                    bbox=BBox(
                        x=x1,
                        y=y1,
                        width=max(x2 - x1, 0.0),
                        height=max(y2 - y1, 0.0),
                    ),
                )
            )
    return detections


def run_detector(
    path: Path,
    timeout_s: float = 20.0,
    model_path: str | None = None,
    confidence: float = 0.15,
) -> list[Detection]:
    """Run the detector with a hard result deadline."""
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_predict, path, model_path, confidence)
    try:
        return future.result(timeout=timeout_s)
    except FuturesTimeout as exc:
        raise DetectorTimeout(f"detection exceeded {timeout_s:.0f}s") from exc
    finally:
        executor.shutdown(wait=False)


def cache_key_for(
    path: Path,
    model_path: str | None = None,
    confidence: float = 0.15,
) -> str:
    """Stable cache key: content hash + model identity + confidence + version."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    model_tag = MODEL_ID if not model_path else Path(model_path).name
    return f"{digest}|{model_tag}|{confidence}|v1"


def _severity_for_count(count: int) -> Severity:
    """Severity heuristic for photo detections, documented for the report:
    one damaged region is light, two to three moderate, four or more severe."""
    if count <= 0:
        return Severity.NONE
    if count == 1:
        return Severity.LIGHT
    if count <= 3:
        return Severity.MODERATE
    return Severity.SEVERE


def _iou(first: BBox, second: BBox) -> float:
    left = max(first.x, second.x)
    top = max(first.y, second.y)
    right = min(first.x + first.width, second.x + second.width)
    bottom = min(first.y + first.height, second.y + second.height)
    if right <= left or bottom <= top:
        return 0.0
    intersection = (right - left) * (bottom - top)
    union = first.area + second.area - intersection
    if union <= 0:
        return 0.0
    return intersection / union


def _best_zone(detection: Detection, parts: list[Detection]) -> str:
    best_zone = "unknown"
    best_overlap = 0.05
    for part in parts:
        overlap = _iou(detection.bbox, part.bbox)
        if overlap > best_overlap:
            best_overlap = overlap
            best_zone = _PART_ZONES.get(part.label, "unknown")
    return best_zone


def findings_from_detections(
    detections: list[Detection],
    image_area: float,
) -> list[DamageFinding]:
    """Turn damage detections into zone findings.

    A damage box inherits the zone of the part box it overlaps most; when no part
    overlaps, the zone stays ``unknown`` rather than being guessed.
    """
    damage = [item for item in detections if item.label in DAMAGE_CLASSES]
    parts = [item for item in detections if item.label in _PART_ZONES]
    severity = _severity_for_count(len(damage))
    findings: list[DamageFinding] = []
    for detection in damage:
        findings.append(
            DamageFinding(
                zone=_best_zone(detection, parts),
                bbox=detection.bbox,
                area_ratio=(
                    round(detection.bbox.area / image_area, 4)
                    if image_area > 0
                    else 0.0
                ),
                severity=severity,
                fill=None,
            )
        )
    return findings


class PhotoResult(BaseModel):
    """The outcome of assessing one raster photo."""

    model_config = ConfigDict(extra="forbid")

    attachment: str
    detections: list[Detection] = Field(default_factory=list)
    findings: list[DamageFinding] = Field(default_factory=list)
    severity: Severity = Severity.NONE
    confidence: float = 0.0
    evidence: list[Evidence] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)
    cached: bool = False


def _photo_evidence(
    attachment: str,
    findings: list[DamageFinding],
    detections: list[Detection],
    severity: Severity,
    confidence: float,
    taken: set[str],
) -> list[Evidence]:
    damage = [item for item in detections if item.label in DAMAGE_CLASSES]
    items: list[Evidence] = []

    def add(
        base: str,
        claim: str,
        attributes: dict[str, object],
        item_confidence: float,
    ) -> None:
        evidence_id = unique_evidence_id(base, taken)
        taken.add(evidence_id)
        items.append(
            Evidence(
                evidence_id=evidence_id,
                source_type=SourceType.IMAGE,
                source_ref=f"{attachment}#{attributes.get('zone', 'photo')}",
                claim=claim,
                confidence=item_confidence,
                attributes=attributes,
            )
        )

    if findings:
        for detection, finding in zip(damage, findings):
            add(
                f"ev-image-photo-{finding.zone.replace('_', '-')}",
                (
                    f"L'image {attachment} montre un dommage de type "
                    f"{detection.label} sur {zone_display(finding.zone)} "
                    f"(confiance {detection.confidence:.2f})."
                ),
                {
                    "view": "photo",
                    "zone": finding.zone,
                    "damage_type": detection.label,
                    "severity": severity.value,
                    "confidence": round(detection.confidence, 3),
                },
                confidence,
            )
    else:
        add(
            "ev-image-photo-clear",
            f"L'image {attachment} ne montre pas de dommage detectable.",
            {"view": "photo", "severity": "none"},
            confidence,
        )
    return items


def process_photo(
    attachment: Attachment,
    taken: set[str],
    timeout_s: float = 20.0,
    cache: DetectionCache | None = None,
    detector: DetectorCallable | None = None,
    model_path: str | None = None,
    confidence: float = 0.15,
) -> PhotoResult:
    """Assess a raster photo, caching detections when a cache is supplied.

    ``detector`` is injectable so the classification logic can be tested without the
    optional model. ``model_path`` selects a fine-tuned damage model; otherwise the
    zero-shot vocabulary is used.
    """
    if attachment.kind is not AttachmentKind.IMAGE:
        return PhotoResult(
            attachment=attachment.relative_path,
            issues=[
                ValidationIssue(
                    state=ErrorState.EXTRACTION_FAILED,
                    code="image_type_unsupported",
                    message=f"{attachment.relative_path} is not an image",
                    attachment=attachment.relative_path,
                )
            ],
        )

    path = attachment.path
    key = cache_key_for(path, model_path, confidence)
    detections = cache.get(key) if cache is not None else None
    cached = detections is not None

    if detections is None:
        call = detector if detector is not None else (
            lambda item: run_detector(item, timeout_s, model_path, confidence)
        )
        try:
            detections = call(path)
        except VisionBackendUnavailable as exc:
            return PhotoResult(
                attachment=attachment.relative_path,
                issues=[
                    ValidationIssue(
                        state=ErrorState.EXTRACTION_FAILED,
                        code="vision_backend_unavailable",
                        message=f"{attachment.relative_path}: {exc}",
                        attachment=attachment.relative_path,
                    )
                ],
            )
        except DetectorTimeout as exc:
            return PhotoResult(
                attachment=attachment.relative_path,
                issues=[
                    ValidationIssue(
                        state=ErrorState.LOW_QUALITY,
                        code="image_detection_timeout",
                        message=f"{attachment.relative_path}: {exc}",
                        attachment=attachment.relative_path,
                    )
                ],
            )
        except Exception as exc:  # unexpected backend failure must not abort the claim
            return PhotoResult(
                attachment=attachment.relative_path,
                issues=[
                    ValidationIssue(
                        state=ErrorState.LOW_QUALITY,
                        code="image_detection_failed",
                        message=f"{attachment.relative_path}: {exc}",
                        attachment=attachment.relative_path,
                    )
                ],
            )
        if cache is not None:
            cache.put(key, detections)

    try:
        with Image.open(path) as image:
            width, height = image.size
    except (UnidentifiedImageError, OSError) as exc:
        return PhotoResult(
            attachment=attachment.relative_path,
            issues=[
                ValidationIssue(
                    state=ErrorState.LOW_QUALITY,
                    code="image_unreadable",
                    message=f"{attachment.relative_path}: {exc}",
                    attachment=attachment.relative_path,
                )
            ],
        )

    findings = findings_from_detections(detections, float(width * height))
    severity = _severity_for_count(len(findings))
    damage_confidences = [
        item.confidence for item in detections if item.label in DAMAGE_CLASSES
    ]
    confidence = (
        round(
            min(0.95, max(0.5, sum(damage_confidences) / len(damage_confidences))),
            3,
        )
        if damage_confidences
        else 0.85
    )
    evidence = _photo_evidence(
        attachment.relative_path,
        findings,
        detections,
        severity,
        confidence,
        taken,
    )
    return PhotoResult(
        attachment=attachment.relative_path,
        detections=detections,
        findings=findings,
        severity=severity,
        confidence=confidence,
        evidence=evidence,
        cached=cached,
    )
