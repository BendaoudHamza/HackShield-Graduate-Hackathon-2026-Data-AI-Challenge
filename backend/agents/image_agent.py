"""Image analysis specialist agent (Day-1 fixture stub)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.schemas import ErrorState, EvidenceItem

_LEFT_SIDE_DAMAGE = EvidenceItem(
    evidence_id="ev-image-left-side-damage",
    source_type="image",
    source_ref="damage-left-side.svg#left-door",
    claim="Synthetic image shows moderate lateral damage on the front-left door.",
    confidence=0.90,
    attributes={"zone": "portiere avant gauche", "severity": "moderate"},
)

_FRONT_BUMPER_CLEAR = EvidenceItem(
    evidence_id="ev-image-front-bumper-clear",
    source_type="image",
    source_ref="damage-front-bumper.svg#front-bumper",
    claim="Front view shows no notable damage on the front bumper.",
    confidence=0.86,
    attributes={"zone": "pare-chocs avant", "severity": "none"},
)

_REAR_VIEW_CLEAR = EvidenceItem(
    evidence_id="ev-image-rear-view-clear",
    source_type="image",
    source_ref="damage-rear-view.svg#rear-view",
    claim="Rear view shows no notable bodywork damage.",
    confidence=0.88,
    attributes={"zone": "arriere", "severity": "none"},
)

_DEMO_BY_FILENAME: dict[str, EvidenceItem] = {
    "damage-left-side.svg": _LEFT_SIDE_DAMAGE,
    "damage-front-bumper.svg": _FRONT_BUMPER_CLEAR,
    "damage-rear-view.svg": _REAR_VIEW_CLEAR,
}

_IMAGE_FIXTURES: dict[str, list[EvidenceItem]] = {
    "CLM-DEMO-001": [_LEFT_SIDE_DAMAGE, _FRONT_BUMPER_CLEAR, _REAR_VIEW_CLEAR],
    "CLM-SYN-001": [_LEFT_SIDE_DAMAGE],
    "CLM-SYN-002": [_FRONT_BUMPER_CLEAR],
    "CLM-SYN-003": [_LEFT_SIDE_DAMAGE],
    "CLM-SYN-004": [],
}


async def analyze_image(
    claim_id: str,
    image_path: Optional[str],
) -> tuple[list[EvidenceItem], Optional[ErrorState]]:
    """Analyze a claim image and return structured EvidenceItems plus any error state."""
    # TODO(track-b): Plug in OpenCV quality gate (blur/resolution/readability) and
    # ONNXRuntime YOLOv8n inference (YOLO_ONNX_PATH) here.
    if claim_id not in _IMAGE_FIXTURES:
        return [], "extraction_failed"

    if image_path is None:
        if claim_id == "CLM-SYN-004":
            return [], None
        return [], "needs_human_review"

    if claim_id == "CLM-DEMO-001":
        matched = _DEMO_BY_FILENAME.get(Path(image_path).name)
        if matched is not None:
            return [matched], None

    return list(_IMAGE_FIXTURES[claim_id]), None
