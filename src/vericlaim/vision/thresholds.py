"""Per-class calibrated threshold config and support-tier / severity triage logic."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_HIGH_SEVERITY_CLASSES = [
    "broken_glass",
    "broken_lights",
    "lost_parts",
    "punctured",
    "torn",
]


@dataclass(slots=True)
class VisionDetection:
    """One post-NMS, per-class thresholded damage instance with mask geometry."""

    label: str
    class_id: int
    confidence: float
    bbox_xyxy: list[float]
    mask_area_px: int
    area_ratio: float
    is_weak_class: bool
    is_confirmed_confidence: bool
    mask_polygon_norm: list[list[list[float]]]


class VisionThresholdConfig(BaseModel):
    """Audited threshold & escalation policy decoupled from model weights."""

    schema_version: str = "1.0"
    calibration_source: str = "uncalibrated_default"
    nms_iou_threshold: float = Field(default=0.45, ge=0.05, le=0.95)
    max_detections_per_image: int = Field(default=50, ge=1, le=200)
    default_min_threshold: float = Field(default=0.25, ge=0.01, le=0.99)
    default_confirmed_threshold: float = Field(default=0.35, ge=0.01, le=0.99)
    weak_classes: list[str] = Field(default_factory=lambda: ["scratch"])
    per_class_min_threshold: dict[str, float] = Field(default_factory=dict)
    per_class_confirmed_threshold: dict[str, float] = Field(default_factory=dict)
    high_severity_classes: list[str] = Field(
        default_factory=lambda: list(DEFAULT_HIGH_SEVERITY_CLASSES)
    )
    minor_max_area_ratio: float = Field(default=0.03, gt=0.0, lt=1.0)
    moderate_max_area_ratio: float = Field(default=0.12, gt=0.0, lt=1.0)

    def min_threshold_for(self, class_name: str) -> float:
        """Return minimum acceptance threshold for a damage class."""
        return float(self.per_class_min_threshold.get(class_name, self.default_min_threshold))

    def confirmed_threshold_for(self, class_name: str) -> float:
        """Return confirmed confidence threshold (higher than min floor)."""
        min_t = self.min_threshold_for(class_name)
        conf_t = float(
            self.per_class_confirmed_threshold.get(class_name, self.default_confirmed_threshold)
        )
        return max(min_t, conf_t)

    @property
    def eval_floor_threshold(self) -> float:
        """Lowest per-class score cutoff needed before NMS filtering."""
        vals = [self.default_min_threshold, *self.per_class_min_threshold.values()]
        return max(0.01, min(float(v) for v in vals))


def load_vision_thresholds(
    thresholds_path: Path | None = None,
    *,
    class_mapping_path: Path | None = None,
    pre_cfg: dict[str, Any] | None = None,
) -> VisionThresholdConfig:
    """Load calibrated JSON thresholds or construct conservative defaults."""
    if thresholds_path is not None and thresholds_path.exists():
        raw = json.loads(thresholds_path.read_text(encoding="utf-8"))
        return VisionThresholdConfig.model_validate(raw)

    default_thr = float((pre_cfg or {}).get("score_threshold", 0.25))
    nms_iou = float((pre_cfg or {}).get("nms_iou_threshold", 0.45))
    max_det = int((pre_cfg or {}).get("max_detections_per_image", 50))

    minor_ratio = 0.03
    mod_ratio = 0.12
    high_sev = list(DEFAULT_HIGH_SEVERITY_CLASSES)
    if class_mapping_path is not None and class_mapping_path.exists():
        cm = json.loads(class_mapping_path.read_text(encoding="utf-8"))
        rules = cm.get("vericlaim_severity_rules", {})
        minor_ratio = float(rules.get("minor_max_area_ratio", minor_ratio))
        mod_ratio = float(rules.get("moderate_max_area_ratio", mod_ratio))
        if isinstance(rules.get("high_severity_classes"), list):
            high_sev = [str(x) for x in rules["high_severity_classes"]]

    return VisionThresholdConfig(
        nms_iou_threshold=nms_iou,
        max_detections_per_image=max_det,
        default_min_threshold=default_thr,
        default_confirmed_threshold=max(default_thr, 0.35),
        high_severity_classes=high_sev,
        minor_max_area_ratio=minor_ratio,
        moderate_max_area_ratio=mod_ratio,
    )


def classify_support_and_severity(
    detections: list[VisionDetection],
    total_area_ratio: float,
    cfg: VisionThresholdConfig,
) -> tuple[str, str, bool]:
    """Compute (support_tier, severity, requires_vision_confirmation) from detections & area.

    - No detections -> ("none", "none", True) so zero-hit images escalate safely.
    - Weak/cosmetic-only detections -> ("weak", severity, True) for C-03 human confirmation.
    - Strong structural or multi-region confirmed -> ("confirmed", severity, False).
    """
    if not detections:
        return "none", "none", True

    strong_confirmed = [
        d for d in detections if (not d.is_weak_class) and d.is_confirmed_confidence
    ]
    if strong_confirmed:
        support_tier = "confirmed"
        requires_confirmation = False
    else:
        support_tier = "weak"
        requires_confirmation = True

    high_set = set(cfg.high_severity_classes)
    has_high_confirmed = any(d.label in high_set and d.is_confirmed_confidence for d in detections)
    confirmed_non_weak_count = len(strong_confirmed)

    if total_area_ratio > cfg.moderate_max_area_ratio or (
        has_high_confirmed and total_area_ratio > cfg.minor_max_area_ratio
    ):
        severity = "severe"
    elif (
        total_area_ratio > cfg.minor_max_area_ratio
        or has_high_confirmed
        or confirmed_non_weak_count >= 2
    ):
        severity = "moderate"
    else:
        severity = "minor"

    return support_tier, severity, requires_confirmation
