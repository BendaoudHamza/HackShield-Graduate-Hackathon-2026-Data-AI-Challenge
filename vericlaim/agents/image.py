"""Image agent: damage analysis with a YOLO detector, or an SVG metadata fallback.

The SVG fallback only reads the text embedded in the synthetic illustrations
(<title>, <desc>, <text>). It is not visual analysis, which is why its confidence
is capped and every evidence carries `method="svg_text_metadata"`.
"""

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Protocol

from vericlaim.agents.base import Agent, AgentOutcome, slugify
from vericlaim.config import DAMAGE_MODEL_PATH
from vericlaim.lexicon import NO_DAMAGE_PATTERN, ZONE_TERMS, find_terms, normalize_text
from vericlaim.models import Attachment, ClaimInput, ErrorState, Evidence, StageError

RASTER_EXT = {".jpg", ".jpeg", ".png"}
SVG_CONFIDENCE_CAP = 0.6


class ModelUnavailable(RuntimeError):
    """The analyzer cannot process this image (no model, missing dependency, wrong format)."""


class ImageReadError(RuntimeError):
    """The image file is corrupt or unparseable."""


class ImageAnalyzer(Protocol):
    """Interface implemented by every image analyzer."""

    name: str

    def analyze(self, attachment: Attachment, evidence_id: str) -> Evidence:
        """Return one evidence for the image, or raise ModelUnavailable / ImageReadError."""
        ...


class YoloDamageDetector:
    """YOLO11 damage detector trained on VehiDE (models/damage_yolo11s.pt)."""

    name = "yolo_damage_detector"

    def __init__(self, model_path: Path = DAMAGE_MODEL_PATH) -> None:
        self.model_path = Path(model_path)
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            if not self.model_path.is_file():
                raise ModelUnavailable(f"model file not found: {self.model_path.name}")
            try:
                from ultralytics import YOLO
            except ImportError as exc:
                raise ModelUnavailable("ultralytics is not installed") from exc
            self._model = YOLO(str(self.model_path))
        return self._model

    def analyze(self, attachment: Attachment, evidence_id: str) -> Evidence:
        """Detect damage on a raster image."""
        if not self.model_path.is_file():
            raise ModelUnavailable(f"model file not found: {self.model_path.name}")
        if attachment.path.suffix.lower() not in RASTER_EXT:
            raise ModelUnavailable(f"not a raster image: {attachment.path.name}")
        self._load()
        # TODO(next step): run self._model.predict on attachment.path, map VehiDE classes
        # (training/classes.json) to damage types, aggregate boxes into zone/severity and
        # return an Evidence with method="yolo11s", detections and per-box confidences.
        raise ModelUnavailable("YOLO detection is not implemented yet")


class SvgMetadataReader:
    """Fallback for synthetic SVG illustrations: reads their embedded text, not pixels."""

    name = "svg_text_metadata"

    def analyze(self, attachment: Attachment, evidence_id: str) -> Evidence:
        """Derive zone and severity from the SVG's <title>, <desc> and <text> elements."""
        if attachment.path.suffix.lower() != ".svg":
            raise ModelUnavailable(f"not an SVG file: {attachment.path.name}")
        try:
            root = ET.parse(attachment.path).getroot()
        except (ET.ParseError, OSError) as exc:
            raise ImageReadError(f"cannot parse SVG {attachment.path.name}: {exc}") from exc

        parts: dict[str, list[str]] = {"title": [], "desc": [], "text": []}
        for el in root.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag in parts:
                content = "".join(el.itertext()).strip()
                if content:
                    parts[tag].append(content)
        all_text = " ".join(parts["title"] + parts["desc"] + parts["text"])
        if not all_text:
            raise ImageReadError(f"{attachment.path.name} has no readable metadata")

        zone = self._zone(parts["text"]) or "unknown"
        damaged = not NO_DAMAGE_PATTERN.search(normalize_text(all_text))
        severity = "moderate" if damaged else "none"
        zone_tags, _ = find_terms(f"{zone} {' '.join(parts['title'])}", ZONE_TERMS)
        confidence = SVG_CONFIDENCE_CAP if zone != "unknown" else 0.4
        verdict = f"damage on zone '{zone}'" if damaged else f"no notable damage on zone '{zone}'"
        return Evidence(
            evidence_id=evidence_id,
            source_type="image",
            source_ref=f"{attachment.path.name}#metadata",
            claim=(
                f"Embedded SVG text of {attachment.path.name} indicates {verdict} "
                "(text metadata, not vision)."
            ),
            confidence=min(confidence, SVG_CONFIDENCE_CAP),
            attributes={
                "method": self.name,
                "zone": zone,
                "zone_tags": zone_tags,
                "severity": severity,
                "damaged": damaged,
                "title": parts["title"][0] if parts["title"] else None,
            },
        )

    @staticmethod
    def _zone(texts: list[str]) -> str | None:
        """Read 'Zone ... : <zone>' or '<zone> : <status>' lines."""
        for line in texts:
            if ":" not in line:
                continue
            label, _, value = (s.strip() for s in line.partition(":"))
            zone = value if "zone" in normalize_text(label) else label
            if zone:
                return zone.lower()
        return None


class ImageAgent(Agent):
    """Analyzes image attachments with the first analyzer that can handle each file."""

    name = "image"

    def __init__(self, analyzers: list[ImageAnalyzer] | None = None) -> None:
        self.analyzers: list[ImageAnalyzer] = (
            analyzers if analyzers is not None else [YoloDamageDetector(), SvgMetadataReader()]
        )

    def _run(self, claim: ClaimInput) -> AgentOutcome:
        images = [a for a in claim.attachments if a.kind == "image"]
        if not images:
            return AgentOutcome(status="skipped", detail="no image attachment")
        evidences: list[Evidence] = []
        errors: list[StageError] = []
        notes: list[str] = []
        used_fallback = False
        seen: set[str] = set()
        for att in images:
            name = att.path.name
            if not att.exists:
                errors.append(
                    StageError(state=ErrorState.INVALID_INPUT, detail=f"{name}: missing", source=name)
                )
                continue
            if not att.readable:
                errors.append(
                    StageError(state=ErrorState.LOW_QUALITY, detail=f"{name}: {att.issue}", source=name)
                )
                continue
            evidence_id = self._unique_id(f"ev-image-{slugify(att.path.stem)}", seen)
            unavailable: list[str] = []
            for i, analyzer in enumerate(self.analyzers):
                try:
                    evidences.append(analyzer.analyze(att, evidence_id))
                    used_fallback = used_fallback or i > 0
                    break
                except ModelUnavailable as exc:
                    unavailable.append(f"{analyzer.name}: {exc}")
                except ImageReadError as exc:
                    errors.append(StageError(state=ErrorState.LOW_QUALITY, detail=str(exc), source=name))
                    break
            else:
                detail = f"{name}: no analyzer available ({'; '.join(unavailable)})"
                errors.append(StageError(state=ErrorState.EXTRACTION_FAILED, detail=detail, source=name))
            if unavailable:
                notes.extend(unavailable)
        detail_parts = [f"{len(evidences)}/{len(images)} images analyzed"]
        if used_fallback:
            detail_parts.append("vision model unavailable, using fallback")
        detail_parts.extend(sorted(set(notes)))
        return AgentOutcome(
            evidences=evidences,
            status="failed" if errors else "ok",
            detail="; ".join(detail_parts),
            errors=errors,
        )

    @staticmethod
    def _unique_id(base: str, seen: set[str]) -> str:
        candidate, n = base, 2
        while candidate in seen:
            candidate, n = f"{base}-{n}", n + 1
        seen.add(candidate)
        return candidate
