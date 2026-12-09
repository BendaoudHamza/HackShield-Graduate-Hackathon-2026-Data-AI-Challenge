"""Turn image attachments into traceable, explainable image evidences.

Raster photos (JPEG, PNG, WebP) are decoded with Pillow. Usable photos
are evaluated with the VehiDE region detector after pixel-quality checks.

The official synthetic SVG illustrations are never rendered. Their text
annotations (title, desc, text) and their red markers are read as XML and
reported with ``synthetic_annotation: True``; they describe synthetic data
only and must not be extrapolated to real photos.

Every file must resolve under ``dataset_dir.parent``. Nothing is fetched
over the network.
"""

from pathlib import Path
import re
import unicodedata
import warnings
import xml.etree.ElementTree as ET

from .intake import evidence
from .damage import detect_damage

MODEL_PATH = Path(__file__).with_name("vehide-model.json")


RASTER_SUFFIXES = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
IMAGE_SUFFIXES = set(RASTER_SUFFIXES) | {".svg"}

MAX_RASTER_BYTES = 15 * 1024 * 1024
MAX_SVG_BYTES = 1024 * 1024
MAX_PIXELS = 50_000_000
ANALYSIS_SIZE = (512, 512)

# Simple, explainable quality thresholds (luminance on a 0-255 scale).
QUALITY_THRESHOLDS = {
    "min_side_px": 320,
    "min_mean_luminance": 40.0,
    "max_mean_luminance": 245.0,
    "min_luminance_stddev": 10.0,
}

SYNTHETIC_MARKER = "donnee synthetique"
NO_DAMAGE_PHRASES = ("aucun dommage", "sans dommage")
SHAPE_TAGS = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line"}
ACTIVE_TAGS = {"script", "foreignobject", "iframe", "embed", "object", "handler", "listener"}
HEX_COLOR = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
STYLE_COLOR = re.compile(r"(?:^|;)\s*(fill|stroke)\s*:\s*([^;]+)")
NAMED_REDS = {"red", "crimson", "darkred", "firebrick", "orangered", "tomato"}
MAX_TEXT = 300


def extract_images(attachments: list[str], dataset_dir: Path) -> list[dict]:
    """Return one evidence per image attachment, in attachment order.

    Evidence ids are ``ev-image-1``, ``ev-image-2``... and ``attributes.status``
    is one of ok, missing, invalid, low_quality or unreadable.
    """
    if not isinstance(attachments, list) or any(
        not isinstance(reference, str) for reference in attachments
    ):
        raise ValueError("Attachments must be a list of paths.")

    dataset_dir = Path(dataset_dir)
    images = [ref for ref in attachments if Path(ref).suffix.lower() in IMAGE_SUFFIXES]
    return [
        _extract_one(f"ev-image-{index}", reference, dataset_dir)
        for index, reference in enumerate(images, start=1)
    ]


def _extract_one(evidence_id, reference, dataset_dir):
    suffix = Path(reference).suffix.lower()
    fmt = "SVG" if suffix == ".svg" else RASTER_SUFFIXES[suffix]

    data_root = dataset_dir.resolve().parent
    path = (dataset_dir / reference).resolve()
    if not path.is_relative_to(data_root):
        return _status(evidence_id, reference, fmt, "invalid", "path_outside_data_root",
                       "La référence de l'image sort du dossier de données.")
    if not path.exists():
        return _status(evidence_id, reference, fmt, "missing", "file_not_found",
                       "L'image référencée est absente.")
    if not path.is_file():
        return _status(evidence_id, reference, fmt, "invalid", "not_a_file",
                       "La référence de l'image ne désigne pas un fichier.")
    try:
        size = path.stat().st_size
    except OSError:
        return _status(evidence_id, reference, fmt, "unreadable", "stat_failed",
                       "L'image référencée est illisible.")

    limit = MAX_SVG_BYTES if fmt == "SVG" else MAX_RASTER_BYTES
    if size > limit:
        return _status(evidence_id, reference, fmt, "invalid", "file_too_large",
                       f"L'image dépasse la taille maximale de {limit} octets.",
                       file_bytes=size, max_bytes=limit)
    if size == 0:
        return _status(evidence_id, reference, fmt, "unreadable", "empty_file",
                       "L'image référencée est vide.", file_bytes=0)

    if fmt == "SVG":
        return _extract_svg(evidence_id, reference, path, size)
    return _extract_raster(evidence_id, reference, path, fmt, size)


# --- Raster photos -----------------------------------------------------------

def _extract_raster(evidence_id, reference, path, expected_format, size):
    try:
        from PIL import Image, ImageStat
    except ImportError:
        return _status(evidence_id, reference, expected_format, "unreadable",
                       "pillow_unavailable",
                       "Pillow n'est pas installé : la photo ne peut pas être analysée.",
                       file_bytes=size)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path, formats=["JPEG", "PNG", "WEBP"]) as img:
                actual_format = img.format
                width, height = img.size
                if width * height > MAX_PIXELS:
                    return _status(evidence_id, reference, actual_format, "invalid",
                                   "too_many_pixels",
                                   "L'image dépasse le nombre maximal de pixels analysés.",
                                   width_px=width, height_px=height, max_pixels=MAX_PIXELS)
                img.draft("L", ANALYSIS_SIZE)
                img.thumbnail(ANALYSIS_SIZE)
                stat = ImageStat.Stat(img.convert("L"))
                mean = round(stat.mean[0], 1)
                stddev = round(stat.stddev[0], 1)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return _status(evidence_id, reference, expected_format, "invalid",
                       "decompression_bomb",
                       "L'image dépasse le nombre maximal de pixels analysés.",
                       file_bytes=size)
    except (OSError, ValueError, SyntaxError):
        return _status(evidence_id, reference, expected_format, "unreadable",
                       "decode_failed",
                       "La photo référencée ne peut pas être décodée.", file_bytes=size)

    issues = []
    t = QUALITY_THRESHOLDS
    if min(width, height) < t["min_side_px"]:
        issues.append("too_small")
    if mean < t["min_mean_luminance"]:
        issues.append("too_dark")
    if mean > t["max_mean_luminance"]:
        issues.append("too_bright")
    if stddev < t["min_luminance_stddev"]:
        issues.append("too_uniform")

    status = "low_quality" if issues else "ok"
    quality = ", ".join(issues) if issues else "aucun problème détecté"
    claim = (
        f"Photo {actual_format} lisible de {width}x{height} px "
        f"(luminance moyenne {mean}/255, écart-type {stddev}) ; "
        f"contrôle de qualité : {quality}. "
        "Ces mesures ne constituent pas une constatation de dommage."
    )
    detections = []
    assessment = "low_quality"
    if status == "ok":
        try:
            with Image.open(path, formats=["JPEG", "PNG", "WEBP"]) as original:
                detections = detect_damage(original, MODEL_PATH)
            assessment = "evaluated"
            claim += f" Le détecteur VehiDE propose {len(detections)} région(s) à vérifier."
        except (OSError, ValueError):
            assessment = "unavailable"
            claim += " La détection de dommages est indisponible."
    return evidence(evidence_id, "image", reference, claim, {
        "status": status,
        "format": actual_format,
        "extension_matches_content": actual_format == expected_format,
        "file_bytes": size,
        "width_px": width,
        "height_px": height,
        "mean_luminance": mean,
        "luminance_stddev": stddev,
        "quality_issues": issues,
        "quality_thresholds": dict(QUALITY_THRESHOLDS),
        "measurement_basis": "pixel_statistics",
        "synthetic_annotation": False,
        "damage_assessment": assessment,
        "damage_model": "vehide-model" if assessment == "evaluated" else None,
        "damage_candidates": detections,
    })


# --- Synthetic SVG illustrations ---------------------------------------------

def _extract_svg(evidence_id, reference, path, size):
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeError):
        return _status(evidence_id, reference, "SVG", "unreadable", "decode_failed",
                       "Le SVG référencé est illisible (UTF-8 attendu).", file_bytes=size)

    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        return _status(evidence_id, reference, "SVG", "invalid", "dtd_or_entity_refused",
                       "Le SVG déclare une DTD ou des entités, refusées par sécurité.",
                       file_bytes=size)
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return _status(evidence_id, reference, "SVG", "unreadable", "xml_parse_failed",
                       "Le SVG référencé n'est pas un XML valide.", file_bytes=size)
    if _local(root.tag) != "svg":
        return _status(evidence_id, reference, "SVG", "invalid", "not_svg",
                       "Le fichier ne contient pas de racine SVG.", file_bytes=size)

    active = _active_content(root)
    if active:
        return _status(evidence_id, reference, "SVG", "invalid", "active_content_refused",
                       "Le SVG contient du contenu actif ou des références externes, refusés.",
                       file_bytes=size, active_content=active)

    title = _clean(_first_text(root, "title"))
    description = _clean(_first_text(root, "desc"))
    labels = [_clean("".join(el.itertext())) for el in root.iter() if _local(el.tag) == "text"]
    labels = [label for label in labels if label]
    annotations = [item for item in (title, description, *labels) if item]
    normalized = [_normalize(item) for item in annotations]

    if not any(SYNTHETIC_MARKER in item for item in normalized):
        return _status(evidence_id, reference, "SVG", "invalid", "not_official_synthetic",
                       "Le SVG ne porte pas la mention « DONNEE SYNTHETIQUE » : "
                       "il n'est pas analysé comme illustration officielle.",
                       file_bytes=size)

    markers = _red_markers(root)
    declares_no_damage = any(p in item for item in normalized for p in NO_DAMAGE_PHRASES)
    if markers and declares_no_damage:
        verdict = "conflicting_annotations"
    elif markers:
        verdict = "damage_marked"
    elif declares_no_damage:
        verdict = "no_damage_declared"
    else:
        verdict = "unannotated"

    summary = description or title or "illustration sans description"
    claim = (
        f"Illustration SVG synthétique annotée : {summary} "
        f"Repères rouges : {len(markers)} ; lecture des annotations : {verdict}. "
        "Ces annotations décrivent une donnée synthétique et ne s'appliquent pas à des photos réelles."
    )
    return evidence(evidence_id, "image", reference, claim, {
        "status": "ok",
        "format": "SVG",
        "file_bytes": size,
        "width": root.get("width"),
        "height": root.get("height"),
        "view_box": root.get("viewBox"),
        "title": title,
        "description": description,
        "annotation_texts": labels,
        "red_marker_count": len(markers),
        "red_markers": markers,
        "annotation_verdict": verdict,
        "measurement_basis": "svg_annotations",
        "synthetic_annotation": True,
        "applies_to_real_photos": False,
    })


def _active_content(root):
    found = []
    for el in root.iter():
        tag = _local(el.tag)
        if tag.lower() in ACTIVE_TAGS:
            found.append(f"element:{tag}")
        for name, value in el.attrib.items():
            attr = _local(name).lower()
            if attr.startswith("on"):
                found.append(f"attribute:{attr}")
            elif attr in {"href", "src"} and not value.strip().startswith("#"):
                found.append(f"external_ref:{attr}")
            elif "javascript:" in value.lower() or re.search(r"url\(\s*(?!['\"]?#)", value):
                found.append(f"external_ref:{attr}")
    return sorted(set(found))


def _red_markers(root):
    markers = []
    for el in root.iter():
        tag = _local(el.tag)
        if tag not in SHAPE_TAGS:
            continue
        colors = {}
        for prop in ("fill", "stroke"):
            if el.get(prop):
                colors[prop] = el.get(prop).strip()
        for prop, value in STYLE_COLOR.findall(el.get("style", "")):
            colors[prop] = value.strip()
        red = {prop: value for prop, value in colors.items() if _is_red(value)}
        if red:
            marker = {"element": tag, "colors": red}
            if el.get("id"):
                marker["id"] = el.get("id")
            markers.append(marker)
    return markers


def _is_red(value):
    value = value.strip().lower()
    if value in NAMED_REDS:
        return True
    match = HEX_COLOR.fullmatch(value)
    if not match:
        return False
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
    return r >= 150 and r - max(g, b) >= 80


# --- Helpers -----------------------------------------------------------------

def _status(evidence_id, reference, fmt, status, reason, description, **measures):
    return evidence(evidence_id, "image", reference, description, {
        "status": status,
        "format": fmt,
        "reason": reason,
        **measures,
    })


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _first_text(root, name):
    for el in root.iter():
        if _local(el.tag) == name:
            return "".join(el.itertext())
    return ""


def _clean(text):
    return " ".join(text.split())[:MAX_TEXT]


def _normalize(text):
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
