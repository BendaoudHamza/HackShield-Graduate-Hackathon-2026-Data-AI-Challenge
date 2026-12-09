"""Image agent: YOLO damage detection on photos, SVG metadata fallback on illustrations.

Routing: SVG -> SvgMetadataReader; raster (jpg/jpeg/png) -> YoloDamageDetector. A raster photo
with no model file or no importable ultralytics produces no image evidence and the agent status
`vision_model_unavailable` (recorded in trace.json); C-03 then sends a collision claim to human
review because no image shows damage.

The SVG fallback only reads the text embedded in the synthetic illustrations
(<title>, <desc>, <text>). It is not visual analysis, which is why its confidence
is capped and every evidence carries `method="svg_text_metadata"`.
"""

import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Protocol

from vericlaim import vision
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
    """YOLO11s damage detector fine-tuned on VehiDE (models/damage_yolo11s.pt), CPU by default."""

    name = "yolo_damage_detector"

    def __init__(self, model_path: Path = DAMAGE_MODEL_PATH) -> None:
        self.model_path = Path(model_path)
        # per photo: time spent loading the model (0 when already cached) and inference time
        self.timings: dict[str, dict[str, float | bool]] = {}

    def analyze(self, attachment: Attachment, evidence_id: str) -> Evidence:
        """Detect damage regions on a raster photo (original pixels); one evidence per photo."""
        if attachment.path.suffix.lower() not in RASTER_EXT:
            raise ModelUnavailable(f"not a raster image: {attachment.path.name}")
        # Warm = loaded and one dummy inference done (the app does it at start). Otherwise load and warm
        # up here, so model_load_ms carries the one-off cost and inference_ms is always a warm number.
        preloaded = "warmup_ms" in vision.load_stats(self.model_path)
        start = time.perf_counter()
        if preloaded:
            vision.load_model(self.model_path)
        else:
            state = vision.warm_up(self.model_path)
            if state["status"] != "ready":
                raise ModelUnavailable(state["reason"])
        loaded = time.perf_counter()
        try:
            detections, width, height = vision.detect(attachment.path, self.model_path)
        except Exception as exc:  # unreadable or corrupt photo
            raise ImageReadError(
                f"cannot analyse {attachment.path.name}: {type(exc).__name__}: {exc}"
            ) from exc
        self.timings[attachment.path.name] = {
            "model_preloaded": preloaded,
            "model_load_ms": round((loaded - start) * 1000, 1),
            "inference_ms": round((time.perf_counter() - loaded) * 1000, 1),
        }
        attrs = vision.summarize(detections, width, height)
        return Evidence(
            evidence_id=evidence_id,
            source_type="image",
            source_ref=f"{attachment.path.name}#{vision.METHOD}",
            claim=f"Photo {attachment.path.name}: {vision.describe(attrs)}.",
            confidence=round(vision.evidence_confidence(attrs), 4),
            attributes=attrs,
        )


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
        not_analysed: list[str] = []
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
            for analyzer in self.analyzers:
                try:
                    evidences.append(analyzer.analyze(att, evidence_id))
                    break
                except ModelUnavailable as exc:
                    unavailable.append(f"{analyzer.name}: {exc}")
                except ImageReadError as exc:
                    errors.append(StageError(state=ErrorState.LOW_QUALITY, detail=str(exc), source=name))
                    break
            else:
                if att.path.suffix.lower() in RASTER_EXT:
                    # A photo but no usable vision model: no evidence and no error state; C-03 decides.
                    not_analysed.append(name)
                    notes.extend(u for u in unavailable if "not a" not in u)
                else:
                    detail = f"{name}: no analyzer available ({'; '.join(unavailable)})"
                    errors.append(StageError(state=ErrorState.EXTRACTION_FAILED, detail=detail, source=name))
        methods = sorted({str(e.attributes.get("method")) for e in evidences})
        detail_parts = [f"{len(evidences)}/{len(images)} images analyzed ({', '.join(methods) or 'none'})"]
        if not_analysed:
            detail_parts.append(f"vision model unavailable, photo(s) not analysed: {', '.join(not_analysed)}")
        detail_parts.extend(sorted(set(notes)))
        status = "failed" if errors else "vision_model_unavailable" if not_analysed else "ok"
        return AgentOutcome(
            evidences=evidences,
            status=status,
            detail="; ".join(detail_parts),
            errors=errors,
            metrics=self._timing_metrics(),
        )

    def _timing_metrics(self) -> dict[str, object]:
        """Model load time (this run) kept apart from per-photo inference time."""
        timings: dict[str, dict[str, float | bool]] = {}
        for analyzer in self.analyzers:
            timings.update(getattr(analyzer, "timings", {}) or {})
        if not timings:
            return {}
        inference = {name: t["inference_ms"] for name, t in timings.items()}
        first = next(iter(timings.values()))
        return {
            "model_preloaded": bool(first["model_preloaded"]),
            "model_load_ms": round(sum(t["model_load_ms"] for t in timings.values()), 1),
            "inference_ms": inference,
            "inference_ms_total": round(sum(inference.values()), 1),
        }

    @staticmethod
    def _unique_id(base: str, seen: set[str]) -> str:
        candidate, n = base, 2
        while candidate in seen:
            candidate, n = f"{base}-{n}", n + 1
        seen.add(candidate)
        return candidate
