"""Analyseur déterministe d'images SVG (modalité image, sans modèle de vision).

Il lit uniquement les métadonnées textuelles (title, desc, text) et les couleurs
des formes du SVG. Les conclusions sont donc limitées aux images synthétiques
fournies ; les photos réelles (raster) exigent un adaptateur de vision dédié.
"""

import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Protocol

from vericlaim.schemas.claim import DamageSeverity, ImageAnalysisResult, IngestionError


class ImageAnalyzer(Protocol):
    def __call__(
        self, image_path: Path | str, *, source_ref: str | None = None
    ) -> ImageAnalysisResult: ...


_TEXT_TAGS = {"title", "desc", "text"}
_SHAPE_TAGS = {"path", "rect", "circle", "ellipse", "polygon", "line", "polyline"}

_NEGATIVE_RE = re.compile(
    r"\b(aucun dommage|sans dommage|no damage|undamaged|intacte?s?)\b"
)
_POSITIVE_RE = re.compile(
    r"(?<![\w-])(dommages?|chocs?|impacts?|rayures?|enfoncements?|damage|dents?|scratch(?:es)?)(?![\w-])"
)
_SEVERE_RE = re.compile(r"\b(grave|majeur|severe|important|major)\b")
_MINOR_RE = re.compile(r"\b(leger|mineur|superficiel|minor|light)\b")
_ZONE_EXPLICIT_RE = re.compile(r"^zone[^:]*:\s*(.+)$")
_ZONE_LABEL_RE = re.compile(
    r"^([^:]+?)\s*:\s*(?:aucun dommage|sans dommage|dommage|choc|impact|intact)"
)
_ZONE_KEYWORDS = (
    "portiere avant gauche",
    "portiere avant droite",
    "aile avant gauche",
    "aile avant droite",
    "pare-chocs avant",
    "pare-chocs arriere",
    "carrosserie arriere",
    "capot",
    "toit",
    "lateral",
    "avant",
    "arriere",
)
_COLOR_ATTR_RE = re.compile(r"(?:fill|stroke)\s*:\s*([^;]+)")
_UNKNOWN_ZONE = "zone non identifiee"


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.lower().split())


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _is_red(color: str) -> bool:
    value = color.strip().lower()
    if value in {"red", "crimson"}:
        return True
    match = re.fullmatch(r"#([0-9a-f]{6}|[0-9a-f]{3})", value)
    if not match:
        return False
    hexa = match.group(1)
    if len(hexa) == 3:
        hexa = "".join(c * 2 for c in hexa)
    r, g, b = (int(hexa[i : i + 2], 16) for i in (0, 2, 4))
    return r >= 160 and r - max(g, b) >= 60


def _has_red_overlay(root: ET.Element) -> bool:
    for el in root.iter():
        for attr in ("fill", "stroke"):
            if _is_red(el.attrib.get(attr, "")):
                return True
        for color in _COLOR_ATTR_RE.findall(el.attrib.get("style", "")):
            if _is_red(color):
                return True
    return False


def _detect_zone(text_nodes: list[str], combined: str) -> str:
    for node in text_nodes:
        match = _ZONE_EXPLICIT_RE.match(node)
        if match and match.group(1).strip():
            return match.group(1).strip()
    for node in text_nodes:
        match = _ZONE_LABEL_RE.match(node)
        if match and match.group(1).strip():
            return match.group(1).strip()
    for keyword in _ZONE_KEYWORDS:
        if keyword in combined:
            return keyword
    return _UNKNOWN_ZONE


def _summary(zone: str, damage: bool | None, severity: DamageSeverity, ref: str) -> str:
    if damage is True:
        return f"L'image {ref} montre un dommage visible (gravité {severity}) sur la zone : {zone}."
    if damage is False:
        return f"L'image {ref} ne montre aucun dommage notable sur la zone : {zone}."
    return f"L'analyse de l'image {ref} est ambiguë ou contradictoire pour la zone : {zone}."


def analyze_svg_image(
    image_path: Path | str, *, source_ref: str | None = None
) -> ImageAnalysisResult:
    path = Path(image_path)
    ref = source_ref or path.name

    if not path.exists() or not path.is_file():
        raise IngestionError("invalid_input", "Fichier image introuvable.", source_ref=ref)
    if path.suffix.lower() != ".svg":
        raise IngestionError(
            "extraction_failed",
            "L'analyseur déterministe ne supporte que les images SVG ; "
            "un adaptateur de vision pour images raster est requis.",
            source_ref=ref,
        )

    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise IngestionError("low_quality", f"Image illisible : {exc}", source_ref=ref) from exc
    if b"\x00" in raw:
        raise IngestionError("low_quality", "Fichier binaire, SVG attendu.", source_ref=ref)
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IngestionError("low_quality", "Image SVG non UTF-8.", source_ref=ref) from exc
    if not content.strip():
        raise IngestionError("low_quality", "Image SVG vide.", source_ref=ref)
    if "<!DOCTYPE" in content.upper() or "<!ENTITY" in content.upper():
        raise IngestionError(
            "low_quality", "Déclarations DOCTYPE/ENTITY refusées dans le SVG.", source_ref=ref
        )

    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise IngestionError("low_quality", f"XML SVG mal formé : {exc}", source_ref=ref) from exc
    if _local(root.tag) != "svg":
        raise IngestionError("low_quality", "La racine du document n'est pas <svg>.", source_ref=ref)

    text_nodes = [
        _normalize("".join(el.itertext()))
        for el in root.iter()
        if _local(el.tag) in _TEXT_TAGS and "".join(el.itertext()).strip()
    ]
    has_shapes = any(_local(el.tag) in _SHAPE_TAGS for el in root.iter())
    if not text_nodes and not has_shapes:
        raise IngestionError("low_quality", "Image SVG vide ou inexploitable.", source_ref=ref)

    combined = " ".join(text_nodes)
    red = _has_red_overlay(root)
    negative = bool(_NEGATIVE_RE.search(combined))
    positive = bool(_POSITIVE_RE.search(_NEGATIVE_RE.sub(" ", combined)))
    zone = _detect_zone(text_nodes, combined)

    cues: list[str] = []
    if text_nodes:
        cues.append("text_metadata")
    if red:
        cues.append("red_damage_overlay")

    damage: bool | None
    severity: DamageSeverity
    if negative and not red and not positive:
        damage, severity = False, "none"
        confidence = 0.72 if zone == _UNKNOWN_ZONE else 0.88
    elif (red or positive) and not negative:
        damage = True
        if _SEVERE_RE.search(combined):
            severity = "severe"
        elif _MINOR_RE.search(combined):
            severity = "minor"
        else:
            severity = "moderate"
        confidence = 0.90 if (red and positive) else 0.75
    else:
        damage, severity, confidence = None, "unknown", 0.50

    return ImageAnalysisResult(
        source_ref=ref,
        image_format="svg",
        zone=zone,
        damage_detected=damage,
        severity=severity,
        confidence=confidence,
        summary=_summary(zone, damage, severity, ref),
        visual_cues=cues,
    )
