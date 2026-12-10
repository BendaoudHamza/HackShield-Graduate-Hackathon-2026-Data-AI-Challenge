"""Extract metadata and rendered damage markers from synthetic vehicle SVGs.

Raster photos (PNG/JPG) are skipped offline. When a vision model is configured
(``VERICLAIM_VISION_MODEL``), they are sent to an OpenAI-compatible
``/chat/completions`` endpoint, local (Ollama) or cloud.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from unicodedata import combining, normalize
from xml.dom.minidom import parseString
from xml.etree import ElementTree as ET
from urllib.parse import urlsplit
from xml.parsers.expat import ExpatError

import httpx
import numpy as np
import pymupdf

from vericlaim.agents.common import CONFIDENCE_FAILED, require_processable, slug
from vericlaim.agents.ocr import OcrError, ocr_image
from vericlaim.config import Settings, get_settings
from vericlaim.models.evidence import Evidence, EvidenceStatus, SourceType
from vericlaim.models.intake import AttachmentCheck, AttachmentKind, IntakeResult
from vericlaim.pipeline.orchestrator import STEP_IMAGE, Extractor

METHOD_METADATA = "svg_metadata"
METHOD_PIXELS = "synthetic_pixel_marker"
METHOD_BOTH = f"{METHOD_METADATA}+{METHOD_PIXELS}"
DISAGREEMENT = "Level A SVG metadata disagrees with Level B rendered pixel markers"
RASTER_SKIPPED = ("Offline image agent only analyses synthetic SVG diagrams; "
                  "raster photo requires human review or vision model.")

METHOD_OFFLINE_RASTER = "offline_no_vision_llm"
# A vision model's finding never auto-approves: below KEY_CONFIDENCE_MIN (0.70), so a human looks,
# but still a usable fact, so a zone contradiction reaches the consistency audit.
VISION_CONFIDENCE = 0.65
DEFAULT_VISION_BASE_URL = "http://127.0.0.1:11434/v1"
VISION_VIEWS = ("front", "rear", "left_side", "right_side", "unknown")
VISION_ZONES = (
    "pare-chocs avant", "pare-chocs arriere", "portiere avant gauche", "portiere avant droite",
    "aile avant gauche", "aile avant droite", "capot", "coffre", "avant", "arriere", "lateral",
)
VISION_PROMPT = (
    "You inspect one photo of a vehicle for an insurance claim. Describe only what is visible. "
    "Reply with JSON ONLY, no prose and no code fence, using exactly these keys:\n"
    '{"damaged": true|false, "view": "front"|"rear"|"left_side"|"right_side"|"unknown", '
    '"zones": [zero or more of ' + ", ".join(f'"{zone}"' for zone in VISION_ZONES) + "], "
    '"summary": "one short factual sentence"}\n'
    "damaged is true only if body damage (dent, scratch, crack, deformation) is visible. "
    "zones lists the damaged zones, or the visible zones when there is no damage."
)
_MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_FENCE = re.compile(r"\A```(?:json)?\s*(.*?)\s*```\Z", re.DOTALL | re.IGNORECASE)

VisionClient = Callable[[bytes, str, Settings], "dict | str"]

_SVG_NAMESPACE = "http://www.w3.org/2000/svg"
_VIEW_NAMES = {
    "front": "avant", "rear": "arriere", "left_side": "cote gauche", "right_side": "cote droit", "side": "lateral",
}
_VIEWS = {
    "left_side": r"\b(?:left (?:side|view|profile)|(?:cote|profil|vue laterale) gauche)\b",
    "right_side": r"\b(?:right (?:side|view|profile)|(?:cote|profil|vue laterale) droit(?:e)?)\b",
    "front": r"\b(?:front view|view (?:from |of )(?:the )?front|(?:vue|vu) (?:de (?:l )?|d |du |l )?(?:avant|face))\b",
    "rear": r"\b(?:(?:rear|back) view|view (?:from |of )(?:the )?(?:rear|back)|"
            r"(?:vue|vu) (?:de (?:l )?|d |du |l )?arriere)\b",
    "side": r"\b(?:side (?:view|damage)|lateral (?:view|damage)|dommages? latera(?:l|ux)|"
            r"(?:vue|vu) (?:de )?(?:cote|profil|laterale))\b",
}
_POSITIONS = {
    "front": "avant", "rear": "arriere", "back": "arriere", "left": "gauche", "right": "droite",
    "avant": "avant", "arriere": "arriere", "gauche": "gauche", "droite": "droite", "droit": "droite",
}
_PANELS = {
    "doors?": "portiere", "portieres?": "portiere", "portes?": "portiere",
    "fenders?": "aile", "wings?": "aile", "ailes?": "aile",
    "bumpers?": "pare-chocs", "pare ?chocs?": "pare-chocs",
}
_POSITION = "|".join(_POSITIONS)
_PANEL = re.compile(
    rf"\b(?P<before>(?:(?:{_POSITION}) )*)(?P<part>{'|'.join(_PANELS)})\b"
    rf"(?P<after>(?: (?:{_POSITION})\b)*)"
)
_DAMAGE = r"(?:dommages?|degats?|damage[ds]?|zone rouge|red (?:zone|marker))"
_CLEAR = re.compile(
    rf"\b(?:(?:sans|aucun(?:e)?|pas de|no|without|not) (?:\w+ ){{0,2}}?{_DAMAGE}|"
    r"intact(?:e|s|es)?|undamaged|damage free)\b"
)


@dataclass(frozen=True)
class LevelAResult:
    damaged: bool | None
    view: str | None
    zones: list[str]
    title: str | None
    desc: str | None
    method: str = METHOD_METADATA


@dataclass(frozen=True)
class LevelBResult:
    damaged: bool
    red_pixel_count: int
    red_pixel_ratio: float
    ocr_available: bool = False
    ocr_used: bool = False
    ocr_text: str | None = None
    ocr_view: str | None = None
    ocr_zones: list[str] = field(default_factory=list)
    metadata_stripped: bool = True
    method: str = METHOD_PIXELS


def _fold(text: str) -> str:
    text = "".join(char for char in normalize("NFKD", text.casefold()) if not combining(char))
    return re.sub(r"[^a-z0-9\n,;:.]+", " ", text)


def _location(text: str) -> tuple[str | None, list[str]]:
    view = next((view for view, pattern in _VIEWS.items() if re.search(pattern, text)), None)
    panels = []
    for match in _PANEL.finditer(text):
        part = next(name for pattern, name in _PANELS.items() if re.fullmatch(pattern, match["part"]))
        positions = [_POSITIONS[word] for word in (match["before"] + match["after"]).split()]
        panels.append((part, positions))

    positions = {position for _, qualifiers in panels for position in qualifiers}
    sides = positions & {"gauche", "droite"}
    ends = positions & {"avant", "arriere"}
    if view in (None, "side") and len(sides) == 1:
        view = "left_side" if "gauche" in sides else "right_side"
    elif view is None and len(ends) == 1:
        view = "front" if "avant" in ends else "rear"

    zones = []
    for part, qualifiers in panels:
        end = next((position for position in qualifiers if position in ("avant", "arriere")), None)
        side = next((position for position in qualifiers if position in ("gauche", "droite")), None)
        if part == "pare-chocs" and end is None and view in ("front", "rear"):
            end = _VIEW_NAMES[view]
        zones.append(" ".join(item for item in (part, end, side) if item))
    return view, list(dict.fromkeys(zones)) or ([_VIEW_NAMES[view]] if view else [])


def analyze_svg_metadata(svg_bytes: bytes) -> LevelAResult:
    """Read the diagram's title and description using French and English labels."""
    root = ET.fromstring(svg_bytes)  # ElementTree does not resolve external entities.
    if root.tag not in ("svg", f"{{{_SVG_NAMESPACE}}}svg"):
        raise ValueError("expected an SVG root element")
    labels = {}
    for element in root:
        name = element.tag.rsplit("}", 1)[-1]
        if name in ("title", "desc"):
            value = " ".join("".join(element.itertext()).split())
            if value:
                labels.setdefault(name, value)
    title, desc = labels.get("title"), labels.get("desc")
    text = _fold("\n".join(label for label in (title, desc) if label))
    view, zones = _location(text)
    damaged = None
    if re.search(rf"\b{_DAMAGE}\b", _CLEAR.sub(" ", text)):
        damaged = True
    elif _CLEAR.search(text):
        damaged = False
    return LevelAResult(damaged, view, zones, title, desc)


def strip_svg_metadata(svg_bytes: bytes) -> bytes:
    """Remove title, desc, and accessibility references before rendering."""
    # minidom preserves the original SVG namespace prefix and skips external entities.
    with parseString(svg_bytes) as document:
        root = document.documentElement
        if root.localName != "svg" or root.namespaceURI not in (None, _SVG_NAMESPACE):
            raise ValueError("expected an SVG root element")
        for element in [root, *root.getElementsByTagName("*")]:
            if element.localName in ("title", "desc") and element.parentNode is not None:
                element.parentNode.removeChild(element)
            elif element.hasAttribute("aria-labelledby"):
                element.removeAttribute("aria-labelledby")
        return root.toxml(encoding="utf-8")  # Serializing the root also omits the DTD.


def analyze_svg_pixels(
    svg_bytes: bytes, *, settings: Settings | None = None, enable_ocr: bool = True,
) -> LevelBResult:
    """Measure red markers in RGB pixels and optionally read visible captions."""
    with pymupdf.open(stream=strip_svg_metadata(svg_bytes), filetype="svg") as document:
        page = document[0]
        scale = min(1.0, 1600 / max(page.rect.width, page.rect.height, 1))
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    if not pixmap.width or not pixmap.height:
        raise ValueError("SVG rendered without pixels")
    pixels = np.frombuffer(pixmap.samples_mv, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
    red, green, blue = pixels.astype(np.int16).transpose(2, 0, 1)
    # Signed differences cover the translucent red fill. The green/blue limit excludes amber and brown.
    mask = (red >= 120) & (red - green >= 55) & (red - blue >= 45) & (green - blue <= 25)
    count = int(np.count_nonzero(mask))
    ratio = count / mask.size

    if enable_ocr:
        settings = settings or get_settings()
        try:
            result = ocr_image(pixels, lang=settings.ocr_lang, tesseract_cmd=settings.tesseract_cmd)
        except (OcrError, OSError):
            pass  # Pixel counts are usable without OCR.
        else:
            text = result.text.strip() or None
            view, zones = _location(_fold(text or ""))
            return LevelBResult(bool(count), count, ratio, ocr_available=True, ocr_used=True,
                                ocr_text=text, ocr_view=view, ocr_zones=zones)
    return LevelBResult(bool(count), count, ratio)


@dataclass(frozen=True)
class VisionResult:
    damaged: bool
    view: str
    zones: list[str]
    summary: str | None
    model: str
    local_endpoint: bool


class VisionResponseError(ValueError):
    """The vision model's reply is not the JSON object the prompt asks for."""


def _vision_base_url(settings: Settings) -> str:
    return (settings.llm_base_url or DEFAULT_VISION_BASE_URL).rstrip("/")


def _is_local(base_url: str) -> bool:
    return (urlsplit(base_url).hostname or "").lower() in _LOCAL_HOSTS


def request_vision(image_bytes: bytes, media_type: str, settings: Settings) -> str:
    """POST one photo to an OpenAI-compatible endpoint and return the reply text."""
    data_uri = f"data:{media_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:  # A local Ollama server needs no key.
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    body = {
        "model": settings.vision_model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": VISION_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": "Analyse this vehicle photo. JSON only."},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]},
        ],
    }
    response = httpx.post(f"{_vision_base_url(settings)}/chat/completions", json=body, headers=headers,
                          timeout=settings.vision_timeout_s)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise VisionResponseError("the reply has no text content")
    return content


def _vision_payload(reply: dict | str) -> dict:
    if isinstance(reply, str):
        text = reply.strip()
        if fenced := _FENCE.match(text):
            text = fenced[1]
        try:
            reply = json.loads(text)
        except json.JSONDecodeError as exc:
            raise VisionResponseError(f"the reply is not JSON: {exc.msg}") from exc
    if not isinstance(reply, dict):
        raise VisionResponseError("the reply is not a JSON object")
    return reply


def _vision_zones(values: list) -> list[str]:
    """Map the model's zone labels onto the canonical vocabulary; drop anything else."""
    canonical = {" ".join(_fold(zone).split()): zone for zone in VISION_ZONES}
    zones = []
    for value in values:
        if not isinstance(value, str):
            raise VisionResponseError("zones must be strings")
        folded = " ".join(_fold(value).split())
        if folded in canonical:
            zones.append(canonical[folded])
        else:
            zones.extend(zone for zone in _location(folded)[1] if zone in VISION_ZONES)
    return list(dict.fromkeys(zones))


def analyze_raster_vision(
    image_bytes: bytes, media_type: str, settings: Settings, *, vision_client: VisionClient | None = None,
) -> VisionResult:
    """Ask a vision model about one photo and validate its JSON reply.

    Raises ``httpx.HTTPError`` or ``VisionResponseError`` (a ``ValueError``) when no valid answer comes back.
    """
    payload = _vision_payload((vision_client or request_vision)(image_bytes, media_type, settings))
    damaged = payload.get("damaged")
    if not isinstance(damaged, bool):
        raise VisionResponseError("damaged must be a boolean")
    view = payload.get("view", "unknown")
    if not isinstance(view, str):
        raise VisionResponseError("view must be a string")
    view = re.sub(r"[\s-]+", "_", view.strip().casefold()) or "unknown"
    if view not in VISION_VIEWS:
        raise VisionResponseError(f"view must be one of {', '.join(VISION_VIEWS)}")
    zones = payload.get("zones", [])
    if not isinstance(zones, list):
        raise VisionResponseError("zones must be a list")
    summary = payload.get("summary")
    if summary is not None and not isinstance(summary, str):
        raise VisionResponseError("summary must be a string")
    summary = (" ".join(summary.split())[:500] or None) if summary else None
    return VisionResult(damaged, view, _vision_zones(zones), summary, _vision_model(settings),
                        _is_local(_vision_base_url(settings)))


def _vision_model(settings: Settings) -> str:
    return settings.vision_model or "custom"


def _image_id(used_ids: set[str], subject: str, suffix: str = "") -> str:
    prefix = f"ev-image-{subject}"
    evidence_id = prefix + suffix
    index = 2
    while evidence_id in used_ids:
        evidence_id = f"{prefix}-i{index}{suffix}"
        index += 1
    used_ids.add(evidence_id)
    return evidence_id


def _stem_slug(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _fold(Path(path).stem)).strip("-") or "attachment"


def _failed_svg(attachment: AttachmentCheck, used_ids: set[str], error: Exception) -> Evidence:
    return Evidence(evidence_id=_image_id(used_ids, _stem_slug(attachment.path)), source_type=SourceType.IMAGE,
                    source_ref=attachment.path, claim="The SVG could not be analysed.",
                    confidence=CONFIDENCE_FAILED, attributes={"status": EvidenceStatus.EXTRACTION_FAILED,
                                                              "reason": str(error)})


def _svg_evidence(
    attachment: AttachmentCheck, used_ids: set[str], *, settings: Settings | None, enable_ocr: bool,
) -> Evidence:
    path = attachment.resolved_path
    try:
        if path is None:
            raise ValueError("usable attachment has no resolved path")
        svg_bytes = path.read_bytes()
        level_a = analyze_svg_metadata(svg_bytes)
    except (OSError, ET.ParseError, LookupError, ValueError) as exc:
        return _failed_svg(attachment, used_ids, exc)

    raster_error = None
    try:
        level_b = analyze_svg_pixels(svg_bytes, settings=settings, enable_ocr=enable_ocr)
    except (ExpatError, LookupError, RuntimeError, ValueError) as exc:
        if level_a.damaged is None:
            return _failed_svg(attachment, used_ids, exc)
        level_b = None
        raster_error = f"Could not render SVG pixels: {exc}"

    damaged = level_b.damaged if level_b is not None else level_a.damaged
    view = level_a.view or (level_b.ocr_view if level_b else None)
    zones = level_a.zones or (level_b.ocr_zones if level_b else [])
    compared = level_a.damaged is not None and level_b is not None
    agreement = compared and level_a.damaged == level_b.damaged
    reason = raster_error
    if agreement:
        confidence = 0.90
    elif compared:
        confidence, reason = 0.55, DISAGREEMENT
    elif raster_error:
        confidence = 0.65
    elif view or zones:
        confidence = 0.75
    else:
        confidence, reason = 0.65, "No view or vehicle zone could be identified."

    method = METHOD_METADATA
    if level_b is not None:
        method = METHOD_BOTH if level_a.title or level_a.desc else METHOD_PIXELS
    view = view or "unknown"
    view_slug = slug(view)
    zone = zones[0] if zones else view
    value = "damage" if damaged else "clear"
    attributes = {
        "damaged": damaged, "view": view, "zone": zone, "zones": zones, "method": method,
        "level_a": asdict(level_a),
        "level_b": asdict(level_b) if level_b is not None else {
            "method": METHOD_PIXELS, "damaged": None, "red_pixel_count": None, "red_pixel_ratio": None,
            "metadata_stripped": True, "ocr_used": False, "ocr_available": False, "ocr_zones": [],
        },
        "ab_agreement": agreement,
    }
    if reason:
        attributes.update(status=EvidenceStatus.LOW_QUALITY, reason=reason)
    claim = f"Synthetic SVG shows {'a red damage marker' if damaged else 'no red damage marker'} for {zone}."
    if raster_error:
        claim = f"SVG metadata describes {'damage' if damaged else 'no damage'} for {zone}."
    return Evidence(evidence_id=_image_id(used_ids, view_slug, f"-{value}"), source_type=SourceType.IMAGE,
                    source_ref=f"{attachment.path}#{view_slug}", claim=claim,
                    confidence=confidence, attributes=attributes)


def _skipped_raster(attachment: AttachmentCheck, used_ids: set[str], method: str, reason: str) -> Evidence:
    return Evidence(
        evidence_id=_image_id(used_ids, _stem_slug(attachment.path), "-skipped"), source_type=SourceType.IMAGE,
        source_ref=attachment.path, claim="Raster photo requires visual review.", confidence=CONFIDENCE_FAILED,
        attributes={"status": EvidenceStatus.SKIPPED, "method": method, "format": attachment.extension,
                    "reason": reason},
    )


def _raster_evidence(
    attachment: AttachmentCheck, used_ids: set[str], settings: Settings, vision_client: VisionClient | None,
) -> Evidence:
    if vision_client is None and not settings.vision_model:
        return _skipped_raster(attachment, used_ids, METHOD_OFFLINE_RASTER, RASTER_SKIPPED)
    method = f"vision_llm:{_vision_model(settings)}"
    try:
        if attachment.resolved_path is None:
            raise ValueError("usable attachment has no resolved path")
        result = analyze_raster_vision(attachment.resolved_path.read_bytes(),
                                       _MEDIA_TYPES.get(attachment.extension, "image/jpeg"), settings,
                                       vision_client=vision_client)
    except (httpx.HTTPError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        reason = f"Vision model unavailable or invalid reply ({type(exc).__name__}: {exc}); photo requires human review."
        return _skipped_raster(attachment, used_ids, f"vision_llm_fallback:{_vision_model(settings)}", reason)

    view_slug = slug(result.view)
    zone = result.zones[0] if result.zones else _VIEW_NAMES.get(result.view, result.view)
    value = "damage" if result.damaged else "clear"
    return Evidence(
        evidence_id=_image_id(used_ids, view_slug, f"-{value}"), source_type=SourceType.IMAGE,
        source_ref=f"{attachment.path}#{view_slug}",
        claim=f"Vision model reports {'visible damage' if result.damaged else 'no visible damage'} for {zone}.",
        confidence=VISION_CONFIDENCE,  # Never the model's self-reported confidence.
        attributes={"damaged": result.damaged, "view": result.view, "zone": zone, "zones": result.zones,
                    "method": method, "vision_summary": result.summary, "local_endpoint": result.local_endpoint,
                    "format": attachment.extension},
    )


def run(
    intake: IntakeResult, *, settings: Settings | None = None, enable_ocr: bool = True,
    vision_client: VisionClient | None = None,
) -> list[Evidence]:
    """Analyse each usable SVG offline; send raster photos to a configured vision model or record them as skipped."""
    require_processable(intake)
    evidences = []
    used_ids: set[str] = set()
    for attachment in intake.usable_attachments(AttachmentKind.IMAGE):
        if attachment.extension == ".svg":
            evidences.append(_svg_evidence(attachment, used_ids, settings=settings, enable_ocr=enable_ocr))
        else:
            settings = settings or get_settings()
            evidences.append(_raster_evidence(attachment, used_ids, settings, vision_client))
    return evidences


def extractor(
    settings: Settings | None = None, *, enable_ocr: bool = True, vision_client: VisionClient | None = None,
) -> Extractor:
    """Build the image extractor for the pipeline's image_analysis step."""
    return Extractor(STEP_IMAGE, partial(run, settings=settings, enable_ocr=enable_ocr, vision_client=vision_client))


def ab_agreement_rate(evidences: Iterable[Evidence]) -> float | None:
    """Return the agreement rate among images with two damage determinations."""
    comparisons = []
    for evidence in evidences:
        attributes = evidence.attributes or {}
        if evidence.source_type != SourceType.IMAGE or attributes.get("method") != METHOD_BOTH:
            continue
        levels = (attributes.get("level_a"), attributes.get("level_b"))
        if all(isinstance(level, dict) and isinstance(level.get("damaged"), bool) for level in levels):
            comparisons.append(attributes.get("ab_agreement") is True)
    return sum(comparisons) / len(comparisons) if comparisons else None
