"""Image damage specialist supporting both synthetic SVGs and real raster photos (VehiDE)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from vericlaim.schemas import AttachmentInput, ErrorState, EvidenceItem
from vericlaim.vision.vehide import assess_image_quality, predict_raster_damage


@dataclass
class ImageAnalysisOutput:
    evidences: list[EvidenceItem]
    error_states: list[ErrorState]
    issues: list[str]


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:32] or "img"


def _analyze_svg(path: Path) -> tuple[EvidenceItem | None, list[str]]:
    raw = path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    texts = [el.text.strip() for el in root.iter() if el.text and el.text.strip()]
    joined = " | ".join(texts)
    lower = joined.lower()

    # Check visual red damage overlay in SVG attributes
    has_red_overlay = ("#dc4b4b" in raw.lower()) or ("#a82222" in raw.lower())
    no_damage = ("sans dommage" in lower) or ("aucun dommage" in lower) or ("intact" in lower)

    if "portiere avant gauche" in lower or "lateral" in lower:
        zone = "portiere avant gauche"
    elif "pare-chocs avant" in lower or "vue avant" in lower:
        zone = "pare-chocs avant"
    elif "arriere" in lower:
        zone = "arriere"
    else:
        zone = path.stem

    if has_red_overlay and not no_damage:
        severity = "moderate"
        conf = 0.90
        claim_txt = f"Synthetic image '{path.name}' shows visible damage on zone '{zone}'."
    elif no_damage:
        severity = "none"
        conf = 0.87
        claim_txt = f"Synthetic image '{path.name}' shows no notable damage on zone '{zone}'."
    else:
        severity = "minor"
        conf = 0.72
        claim_txt = f"Synthetic image '{path.name}' depicts vehicle zone '{zone}'."

    slug = _slugify(path.stem)
    item = EvidenceItem(
        evidence_id=f"ev-image-{slug}",
        source_type="image",
        source_ref=f"{path.name}#{_slugify(zone)}",
        claim=claim_txt,
        confidence=conf,
        attributes={
            "zone": zone,
            "severity": severity,
            "modality_format": "svg",
            "damage_detected": severity != "none",
        },
    )
    return item, []


def _analyze_raster(path: Path, model_path: Path | None) -> tuple[EvidenceItem | None, ErrorState | None, list[str]]:
    with Image.open(path) as im:
        quality = assess_image_quality(im)
        slug = _slugify(path.stem)
        if not quality.ok:
            item = EvidenceItem(
                evidence_id=f"ev-image-lowqual-{slug}",
                source_type="image",
                source_ref=f"{path.name}#quality-gate",
                claim=(
                    f"Image '{path.name}' failed quality checks: {'; '.join(quality.issues)}"
                ),
                confidence=0.95,
                attributes={
                    "quality_ok": False,
                    "quality_score": quality.quality_score,
                    "issues": quality.issues,
                    "severity": "unknown",
                },
            )
            return item, ErrorState.LOW_QUALITY, quality.issues

        pred = predict_raster_damage(im, model_path=model_path)
        item = EvidenceItem(
            evidence_id=f"ev-image-{slug}",
            source_type="image",
            source_ref=f"{path.name}#vehide-vision",
            claim=(
                f"Image '{path.name}' analyzed ({'VehiDE model' if pred.model_backed else 'heuristic'}): "
                f"detected '{pred.damage_type}' (VehiDE class '{pred.vehide_raw_class}') with severity '{pred.severity}'."
            ),
            confidence=pred.confidence,
            attributes={
                "zone": "exterior_body",
                "damage_type": pred.damage_type,
                "vehide_class": pred.vehide_raw_class,
                "severity": pred.severity,
                "quality_ok": True,
                "quality_score": quality.quality_score,
                "top_probabilities": pred.top_probabilities,
                "damage_detected": True,
                "modality_format": path.suffix.lower().lstrip("."),
            },
        )
        return item, None, []


def analyze_images(
    attachments: list[AttachmentInput],
    base_dir: Path | None,
    model_path: Path | None = None,
) -> ImageAnalysisOutput:
    """Analyze all image attachments (SVGs and rasters) and emit structured EvidenceItems."""
    evidences: list[EvidenceItem] = []
    error_states: list[ErrorState] = []
    issues: list[str] = []

    img_attachments = [a for a in attachments if a.type == "image"]
    for att in img_attachments:
        p = Path(att.path)
        resolved = p if p.is_absolute() else ((base_dir / p) if base_dir else p)
        if not resolved.is_file():
            error_states.append(ErrorState.EXTRACTION_FAILED)
            issues.append(f"Image file not found: {att.path}")
            continue

        try:
            if resolved.suffix.lower() == ".svg":
                item, warn = _analyze_svg(resolved)
                if item:
                    evidences.append(item)
                issues.extend(warn)
            else:
                item, err, warn = _analyze_raster(resolved, model_path=model_path)
                if item:
                    evidences.append(item)
                if err:
                    error_states.append(err)
                issues.extend(warn)
        except Exception as exc:
            error_states.append(ErrorState.EXTRACTION_FAILED)
            issues.append(f"Failed to analyze image '{att.path}': {exc}")

    return ImageAnalysisOutput(
        evidences=evidences,
        error_states=list(dict.fromkeys(error_states)),
        issues=issues,
    )
