"""Multimodal Image Specialist handling synthetic SVGs and real raster damage photos."""

from __future__ import annotations

import asyncio
import io
import time
import xml.etree.ElementTree as ET
from typing import Literal

import cairosvg
import numpy as np
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from vericlaim.llm.client import LiteLLMClient, LLMUnavailableError
from vericlaim.schemas.claim_input import AttachmentRef, ClaimBundle, ErrorState
from vericlaim.schemas.decision import StageTelemetry
from vericlaim.schemas.evidence_store import EvidenceItem, SourceType
from vericlaim.specialists.base import SpecialistResult, make_evidence_id

IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}


class VisionDamageExtraction(BaseModel):
    """Structured output schema enforced for Vision LLM calls."""

    zone: str = Field(description="Affected vehicle zone in French or English.")
    severity: Literal["none", "minor", "moderate", "severe"]
    damage_detected: bool
    summary: str = Field(description="Factual one-sentence summary of visible vehicle damage.")
    confidence: float = Field(ge=0.0, le=1.0)


def _rasterize_svg_to_png(svg_bytes: bytes) -> bytes:
    """Convert SVG XML bytes to PNG bytes using CairoSVG."""
    return cairosvg.svg2png(bytestring=svg_bytes)  # type: ignore[no-any-return]


def _extract_svg_semantics(svg_bytes: bytes) -> dict[str, str | bool | None]:
    """Extract deterministic structural cues and labels from synthetic SVG fixtures."""
    root = ET.fromstring(svg_bytes)
    root_tag = root.tag.split("}")[-1].lower()
    if root_tag != "svg":
        raise ValueError(f"Balise racine SVG invalide : <{root_tag}>.")

    width_attr = (root.attrib.get("width") or "").strip().lower()
    height_attr = (root.attrib.get("height") or "").strip().lower()
    if width_attr in {"0", "0px"} or height_attr in {"0", "0px"}:
        raise ValueError("Dimensions SVG nulles (width/height=0).")

    texts: list[str] = []
    drawable_count = 0
    has_red_damage_marker = False
    drawable_tags = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "image"}
    for el in root.iter():
        tag = el.tag.split("}")[-1].lower()
        if tag in drawable_tags:
            drawable_count += 1
        if tag in {"title", "desc", "text", "tspan"} and el.text and el.text.strip():
            texts.append(el.text.strip())
        fill = (el.attrib.get("fill") or "").lower()
        stroke = (el.attrib.get("stroke") or "").lower()
        if "#dc4b4b" in fill or "#a82222" in stroke:
            has_red_damage_marker = True

    if drawable_count == 0 and not texts:
        raise ValueError("SVG vide sans elements visuels ni texte.")

    combined = " ".join(texts).lower()
    no_damage_cue = any(
        phrase in combined for phrase in ("aucun dommage", "intact", "sans dommage", "no damage")
    )
    damage_cue = any(
        kw in combined
        for kw in (
            "dommage",
            "damage",
            "impact",
            "choc",
            "rayure",
            "enfoncement",
            "fissure",
            "bosse",
            "dent",
            "scratch",
        )
    )
    zone = "vehicule"
    if "portiere avant gauche" in combined:
        zone = "portiere avant gauche"
    elif "pare-chocs avant" in combined or "vue avant" in combined:
        zone = "pare-chocs avant"
    elif "arriere" in combined:
        zone = "arriere"
    elif "lateral" in combined:
        zone = "cote gauche"

    damage_detected: bool | None
    if has_red_damage_marker and not no_damage_cue:
        severity = "moderate"
        damage_detected = True
    elif no_damage_cue:
        severity = "none"
        damage_detected = False
    elif damage_cue:
        severity = "minor"
        damage_detected = True
    else:
        severity = "undetermined"
        damage_detected = None

    return {
        "zone": zone,
        "severity": severity,
        "damage_detected": damage_detected,
        "raw_text": " | ".join(texts),
    }


def _extract_exif_date(img: Image.Image) -> str | None:
    """Extract ISO YYYY-MM-DD capture date from EXIF DateTimeOriginal or DateTime."""
    try:
        exif = img.getexif()
        if not exif:
            return None
        raw = exif.get(36867)
        if not raw:
            exif_ifd = exif.get_ifd(0x8769)
            raw = exif_ifd.get(36867) if exif_ifd else None
        if not raw:
            raw = exif.get(306)
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="ignore")
        if isinstance(raw, str) and len(raw) >= 10:
            date_part = raw[:10].replace(":", "-")
            return date_part
    except Exception:
        return None
    return None


def _check_raster_quality(
    image_bytes: bytes,
) -> tuple[bool, str | None, bytes | None, dict[str, object]]:
    """Validate raster readability, resolution, sharpness, and EXIF capture metadata."""
    if not image_bytes:
        return False, "Image vide (0 octet).", None, {}
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(image_bytes)) as img:
            exif_date = _extract_exif_date(img)
            rgb = img.convert("RGB")
            width, height = rgb.size
            if width < 64 or height < 64:
                return False, f"Resolution insuffisante ({width}x{height}).", None, {}
            gray = np.asarray(rgb.convert("L"), dtype=np.float32)
            # Discrete 2D Laplacian sharpness proxy
            lap = (
                gray[:-2, 1:-1]
                + gray[2:, 1:-1]
                + gray[1:-1, :-2]
                + gray[1:-1, 2:]
                - 4.0 * gray[1:-1, 1:-1]
            )
            sharpness = float(np.var(lap))
            if sharpness < 12.0:
                return (
                    False,
                    f"Image trop floue ou uniforme (variance={sharpness:.2f}).",
                    None,
                    {},
                )
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            meta: dict[str, object] = {
                "width": width,
                "height": height,
                "sharpness_var": round(sharpness, 2),
                "exif_date": exif_date,
            }
            return True, None, buf.getvalue(), meta
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return False, f"Image illisible ou corrompue ({exc}).", None, {}


class ImageDamageSpecialist:
    """Analyzes SVG and raster vehicle images with quality gating and optional Vision LLM."""

    def __init__(self, llm_client: LiteLLMClient | None = None) -> None:
        self.llm_client = llm_client or LiteLLMClient()

    def _is_image_attachment(self, att: AttachmentRef) -> bool:
        if att.declared_type == "audio":
            return False
        return att.path.suffix.lower() in IMAGE_EXTENSIONS or att.declared_type == "image"

    async def _analyze_single_image(
        self,
        att: AttachmentRef,
    ) -> tuple[EvidenceItem | None, ErrorState | None, str | None, StageTelemetry]:
        start = time.perf_counter()
        filename = att.path.name
        ev_id = make_evidence_id("ev-image", att.path.stem)

        if not att.path.exists():
            msg = f"Piece image introuvable : {att.label or filename}."
            return (
                None,
                ErrorState.EXTRACTION_FAILED,
                msg,
                StageTelemetry(
                    stage=f"image:{filename}",
                    status="error",
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    error_state=ErrorState.EXTRACTION_FAILED,
                    detail=msg,
                ),
            )

        raw_bytes = await asyncio.to_thread(att.path.read_bytes)
        suffix = att.path.suffix.lower()

        if suffix == ".svg":
            try:
                svg_meta = _extract_svg_semantics(raw_bytes)
            except (ET.ParseError, ValueError) as exc:
                msg = f"SVG invalide ou vide ({filename}) : {exc}"
                return (
                    None,
                    ErrorState.LOW_QUALITY,
                    msg,
                    StageTelemetry(
                        stage=f"image:{filename}",
                        status="error",
                        latency_ms=(time.perf_counter() - start) * 1000.0,
                        error_state=ErrorState.LOW_QUALITY,
                        detail=msg,
                    ),
                )

            png_bytes: bytes | None = None
            try:
                png_bytes = await asyncio.to_thread(_rasterize_svg_to_png, raw_bytes)
                if not png_bytes:
                    png_bytes = None
            except Exception:
                png_bytes = None

            if self.llm_client.is_enabled and png_bytes is not None:
                try:
                    vision_out, stats = await self.llm_client.complete_structured(
                        system_prompt=(
                            "Tu es un expert en evaluation de dommages automobiles. "
                            "Analyse l'image et retourne uniquement des faits observables."
                        ),
                        user_prompt=(
                            f"Analyse cette image ({filename}) et decris la zone, la gravite "
                            "(none, minor, moderate, severe) et si un dommage est visible."
                        ),
                        response_model=VisionDamageExtraction,
                        image_png_bytes=png_bytes,
                    )
                    item = EvidenceItem(
                        evidence_id=ev_id,
                        source_type=SourceType.IMAGE,
                        source_ref=f"{filename}#{vision_out.zone.replace(' ', '-')}",
                        claim=vision_out.summary,
                        confidence=vision_out.confidence,
                        attributes={
                            "zone": vision_out.zone,
                            "severity": vision_out.severity,
                            "damage_detected": vision_out.damage_detected,
                            "format": "svg->png",
                        },
                    )
                    return (
                        item,
                        None,
                        None,
                        StageTelemetry(
                            stage=f"image:{filename}",
                            status="ok",
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            prompt_tokens=stats.prompt_tokens,
                            completion_tokens=stats.completion_tokens,
                            cost_usd=stats.cost_usd,
                            used_llm=True,
                            routed_via=stats.routed_via or stats.model,
                        ),
                    )
                except LLMUnavailableError:
                    pass

            zone = str(svg_meta["zone"])
            severity = str(svg_meta["severity"])
            raw_damage = svg_meta["damage_detected"]
            damage_detected = raw_damage if isinstance(raw_damage, bool) else None
            if damage_detected is True:
                claim_text = f"L'image montre un dommage ({severity}) sur la zone : {zone}."
                confidence = 0.90
            elif damage_detected is False:
                claim_text = f"L'image ({zone}) ne montre pas de dommage notable."
                confidence = 0.87
            else:
                claim_text = (
                    f"L'image SVG ({zone}) ne comporte pas d'indice explicite ; "
                    "confirmation visuelle humaine ou Vision LLM requise."
                )
                confidence = 0.55

            attrs: dict[str, object] = {
                "zone": zone,
                "severity": severity,
                "damage_detected": damage_detected,
                "svg_text": svg_meta["raw_text"],
                "format": "svg",
            }
            if damage_detected is None:
                attrs["requires_vision_confirmation"] = True

            item = EvidenceItem(
                evidence_id=ev_id,
                source_type=SourceType.IMAGE,
                source_ref=f"{filename}#{zone.replace(' ', '-')}",
                claim=claim_text,
                confidence=confidence,
                attributes=attrs,
            )
            return (
                item,
                None,
                None,
                StageTelemetry(
                    stage=f"image:{filename}",
                    status="ok",
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    used_llm=False,
                ),
            )

        # Raster photo path (JPG / PNG / WEBP)
        ok, quality_reason, png_bytes, meta = await asyncio.to_thread(
            _check_raster_quality, raw_bytes
        )
        if not ok or png_bytes is None:
            msg = quality_reason or f"Qualite image insuffisante ({filename})."
            return (
                None,
                ErrorState.LOW_QUALITY,
                msg,
                StageTelemetry(
                    stage=f"image:{filename}",
                    status="error",
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    error_state=ErrorState.LOW_QUALITY,
                    detail=msg,
                ),
            )

        if self.llm_client.is_enabled:
            try:
                vision_out, stats = await self.llm_client.complete_structured(
                    system_prompt=(
                        "Tu es un expert en evaluation de dommages automobiles. "
                        "Identifie la zone touchee et la gravite observable."
                    ),
                    user_prompt=f"Analyse cette photo automobile ({filename}).",
                    response_model=VisionDamageExtraction,
                    image_png_bytes=png_bytes,
                )
                item = EvidenceItem(
                    evidence_id=ev_id,
                    source_type=SourceType.IMAGE,
                    source_ref=f"{filename}#{vision_out.zone.replace(' ', '-')}",
                    claim=vision_out.summary,
                    confidence=vision_out.confidence,
                    attributes={
                        "zone": vision_out.zone,
                        "severity": vision_out.severity,
                        "damage_detected": vision_out.damage_detected,
                        "format": suffix.lstrip("."),
                        "exif_date": meta.get("exif_date"),
                        "sharpness_var": meta.get("sharpness_var"),
                    },
                )
                return (
                    item,
                    None,
                    None,
                    StageTelemetry(
                        stage=f"image:{filename}",
                        status="ok",
                        latency_ms=(time.perf_counter() - start) * 1000.0,
                        prompt_tokens=stats.prompt_tokens,
                        completion_tokens=stats.completion_tokens,
                        cost_usd=stats.cost_usd,
                        used_llm=True,
                        routed_via=stats.routed_via or stats.model,
                    ),
                )
            except LLMUnavailableError:
                pass

        # Offline raster fallback when no Vision API key is available
        with Image.open(io.BytesIO(png_bytes)) as img:
            w, h = img.size
        item = EvidenceItem(
            evidence_id=ev_id,
            source_type=SourceType.IMAGE,
            source_ref=f"{filename}#photo",
            claim=(
                f"Photo valide ({w}x{h}px) analysee en mode local sans Vision LLM ; "
                "presence et gravite du dommage indeterminees (confirmation humaine requise)."
            ),
            confidence=0.50,
            attributes={
                "zone": "undetermined",
                "severity": "undetermined",
                "damage_detected": None,
                "resolution": f"{w}x{h}",
                "exif_date": meta.get("exif_date"),
                "sharpness_var": meta.get("sharpness_var"),
                "requires_vision_confirmation": True,
            },
        )
        return (
            item,
            None,
            None,
            StageTelemetry(
                stage=f"image:{filename}",
                status="ok",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                used_llm=False,
            ),
        )

    async def extract(self, bundle: ClaimBundle) -> SpecialistResult:
        """Process all image attachments concurrently."""
        image_atts = [att for att in bundle.attachments if self._is_image_attachment(att)]
        if not image_atts:
            return SpecialistResult(
                stage_name="image_specialist",
                notes=["Aucune piece image fournie dans le dossier."],
            )

        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(self._analyze_single_image(att)) for att in image_atts]

        result = SpecialistResult(stage_name="image_specialist")
        for task in tasks:
            item, err_state, note, telemetry = task.result()
            result.telemetry.append(telemetry)
            if item is not None:
                result.evidences.append(item)
            if err_state is not None:
                result.error_states.append(err_state)
            if note is not None:
                result.notes.append(note)
        return result
