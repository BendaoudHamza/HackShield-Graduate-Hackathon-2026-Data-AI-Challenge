"""Zero-local-weight Multimodal Vision Damage Agent.

- Raster photos (.jpg/.jpeg/.png/.webp, including VehiDE photos): analyzed via Groq Cloud `qwen/qwen3.8-27b`.
- Synthetic vector illustrations (.svg in starter dataset): parsed deterministically via XML/SVG structure.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from PIL import Image, ImageStat

from vericlaim.agents.intake_agent import infer_zone_from_text
from vericlaim.config import get_settings
from vericlaim.llm.groq_client import GroqClient, GroqCloudError
from vericlaim.models.schemas import AttachmentSpec, CallTelemetry, ErrorCode, EvidenceItem
from vericlaim.models.validator import slugify_id

VEHIDE_CLASS_LABELS: dict[str, dict[str, str]] = {
    "tray_son": {"en": "paint_scratch", "severity": "minor"},
    "mop_lom": {"en": "dent_deformation", "severity": "moderate"},
    "rach": {"en": "panel_tear_crack", "severity": "severe"},
    "mat_bo_phan": {"en": "missing_detached_part", "severity": "severe"},
    "be_den": {"en": "broken_light", "severity": "moderate"},
    "thung": {"en": "puncture_perforation", "severity": "severe"},
    "vo_kinh": {"en": "shattered_glass", "severity": "moderate"},
    "none": {"en": "none", "severity": "none"},
}

VISION_PROMPT = """You are an expert automotive insurance damage inspector.
Inspect this vehicle photograph carefully and return ONLY a single JSON object with these exact keys:
{
  "damage_detected": true or false,
  "zone": "front" | "rear" | "left_side" | "right_side" | "glass" | "lights" | "other",
  "vehide_class": "tray_son" | "mop_lom" | "rach" | "mat_bo_phan" | "be_den" | "thung" | "vo_kinh" | "none",
  "damage_type_en": "paint_scratch" | "dent_deformation" | "panel_tear_crack" | "missing_detached_part" | "broken_light" | "puncture_perforation" | "shattered_glass" | "none",
  "severity": "none" | "minor" | "moderate" | "severe",
  "estimated_cost_range_eur": [min_eur, max_eur],
  "confidence": 0.0 to 1.0,
  "summary": "One concise factual sentence describing the observed vehicle condition and damaged part."
}
Mapping guide for vehide_class:
- tray_son = paint scratch / scuff
- mop_lom = dent / panel deformation
- rach = tear / structural crack / split bumper
- mat_bo_phan = missing or detached body part
- be_den = broken headlight or taillight
- thung = puncture / hole / perforation
- vo_kinh = broken or shattered windshield/window glass
- none = undamaged vehicle
Output JSON only."""


@lru_cache(maxsize=1)
def _load_vehide_val_polygons() -> dict[str, list[dict[str, Any]]]:
    """Optional lookup of VehiDE validation polygons strictly for UI visual overlay metadata."""
    ann_path = get_settings().project_root / "data" / "vehide" / "0Val_via_annos.json"
    if not ann_path.exists():
        return {}
    try:
        raw = json.loads(ann_path.read_text(encoding="utf-8"))
        out: dict[str, list[dict[str, Any]]] = {}
        for entry in raw.values():
            name = entry.get("name")
            if name and isinstance(entry.get("regions"), list):
                out[name] = entry["regions"]
        return out
    except Exception:
        return {}


def _analyze_svg(svg_path: Path) -> tuple[EvidenceItem, list[ErrorCode]]:
    ev_id = slugify_id(f"image-{svg_path.stem}")
    try:
        raw_xml = svg_path.read_text(encoding="utf-8")
        root = ET.fromstring(raw_xml)
    except Exception as exc:
        return (
            EvidenceItem(
                evidence_id=ev_id,
                source_type="image",
                source_ref=svg_path.name,
                claim=f"SVG image '{svg_path.name}' is unreadable or corrupted ({exc}).",
                confidence=0.1,
                attributes={"unreadable": True, "damage_detected": None},
            ),
            [ErrorCode.LOW_QUALITY, ErrorCode.EXTRACTION_FAILED],
        )

    texts: list[str] = []
    has_red_damage_overlay = False
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag in {"title", "desc", "text"} and elem.text and elem.text.strip():
            texts.append(elem.text.strip())
        fill = (elem.attrib.get("fill") or "").lower()
        if fill in {"#dc4b4b", "#ff0000", "red"} or "dasharray" in str(elem.attrib):
            has_red_damage_overlay = True

    combined = " | ".join(texts)
    lower = combined.lower()
    no_damage_phrase = any(
        p in lower
        for p in (
            "sans dommage",
            "aucun dommage",
            "intact",
            "no damage",
            "no notable damage",
            "clear",
        )
    )
    damage_detected = has_red_damage_overlay and not no_damage_phrase
    if not damage_detected and not no_damage_phrase and "dommage" in lower:
        damage_detected = True

    zone = infer_zone_from_text(combined + " " + svg_path.stem)
    severity = "moderate" if damage_detected else "none"
    vehide_cls = "mop_lom" if damage_detected else "none"
    summary = (
        f"Synthetic diagram '{svg_path.name}' shows {severity} damage on zone '{zone}' ({combined})."
        if damage_detected
        else f"Synthetic diagram '{svg_path.name}' shows no notable damage on zone '{zone}' ({combined})."
    )
    return (
        EvidenceItem(
            evidence_id=ev_id,
            source_type="image",
            source_ref=svg_path.name,
            claim=summary,
            confidence=0.92 if damage_detected else 0.88,
            attributes={
                "file_name": svg_path.name,
                "format": "svg",
                "damage_detected": damage_detected,
                "zone": zone,
                "vehide_class": vehide_cls,
                "damage_type_en": VEHIDE_CLASS_LABELS[vehide_cls]["en"],
                "severity": severity,
            },
        ),
        [],
    )


def _analyze_raster_photo(
    img_path: Path, client: GroqClient
) -> tuple[EvidenceItem, list[ErrorCode], CallTelemetry | None]:
    ev_id = slugify_id(f"image-{img_path.stem[:28]}")
    raw_bytes = img_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()[:16]

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            width, height = rgb.size
            stat = ImageStat.Stat(rgb)
            avg_stddev = sum(stat.stddev) / 3.0
    except Exception as exc:
        return (
            EvidenceItem(
                evidence_id=ev_id,
                source_type="image",
                source_ref=img_path.name,
                claim=f"Image file '{img_path.name}' could not be decoded ({exc}).",
                confidence=0.0,
                attributes={"unreadable": True, "sha256": sha256},
            ),
            [ErrorCode.LOW_QUALITY, ErrorCode.EXTRACTION_FAILED],
            None,
        )

    if width < 64 or height < 64 or avg_stddev < 4.0:
        return (
            EvidenceItem(
                evidence_id=ev_id,
                source_type="image",
                source_ref=img_path.name,
                claim=(
                    f"Image '{img_path.name}' rejected as low_quality "
                    f"(resolution={width}x{height}, contrast_std={avg_stddev:.1f})."
                ),
                confidence=0.2,
                attributes={
                    "low_quality": True,
                    "width": width,
                    "height": height,
                    "sha256": sha256,
                },
            ),
            [ErrorCode.LOW_QUALITY],
            None,
        )

    try:
        parsed, tel = client.vision_json(
            stage=f"vision:{img_path.name}",
            image_bytes=raw_bytes,
            prompt=VISION_PROMPT,
        )
    except GroqCloudError as exc:
        return (
            EvidenceItem(
                evidence_id=ev_id,
                source_type="image",
                source_ref=img_path.name,
                claim=f"Cloud vision model unavailable for '{img_path.name}': {exc}",
                confidence=0.0,
                attributes={"extraction_failed": True, "sha256": sha256},
            ),
            [ErrorCode.EXTRACTION_FAILED],
            None,
        )

    damage_detected = bool(parsed.get("damage_detected", True))
    vehide_cls = str(parsed.get("vehide_class") or "none").strip().lower()
    if vehide_cls not in VEHIDE_CLASS_LABELS:
        vehide_cls = "tray_son" if damage_detected else "none"
    severity = str(parsed.get("severity") or VEHIDE_CLASS_LABELS[vehide_cls]["severity"]).lower()
    if severity not in {"none", "minor", "moderate", "severe"}:
        severity = VEHIDE_CLASS_LABELS[vehide_cls]["severity"]
    zone = str(parsed.get("zone") or "other").lower()
    conf = float(parsed.get("confidence", 0.85))
    conf = max(0.0, min(1.0, conf))
    summary = str(
        parsed.get("summary")
        or f"Photo '{img_path.name}' shows {severity} {VEHIDE_CLASS_LABELS[vehide_cls]['en']} on {zone}."
    )

    attrs: dict[str, Any] = {
        "file_name": img_path.name,
        "format": img_path.suffix.lstrip(".").lower(),
        "width": width,
        "height": height,
        "sha256": sha256,
        "damage_detected": damage_detected,
        "zone": zone,
        "vehide_class": vehide_cls,
        "damage_type_en": str(parsed.get("damage_type_en") or VEHIDE_CLASS_LABELS[vehide_cls]["en"]),
        "severity": severity,
        "estimated_cost_range_eur": parsed.get("estimated_cost_range_eur"),
    }
    gt_polys = _load_vehide_val_polygons().get(img_path.name)
    if gt_polys:
        attrs["vehide_overlay_regions"] = [
            {
                "class": r.get("class"),
                "bbox": [
                    min(r.get("all_x", [0])),
                    min(r.get("all_y", [0])),
                    max(r.get("all_x", [0])),
                    max(r.get("all_y", [0])),
                ],
            }
            for r in gt_polys
            if r.get("all_x") and r.get("all_y")
        ]

    return (
        EvidenceItem(
            evidence_id=ev_id,
            source_type="image",
            source_ref=img_path.name,
            claim=summary,
            confidence=round(conf, 3),
            attributes=attrs,
        ),
        [],
        tel,
    )


def analyze_images(
    attachments: list[AttachmentSpec], client: GroqClient
) -> tuple[list[EvidenceItem], list[ErrorCode], list[CallTelemetry]]:
    evidences: list[EvidenceItem] = []
    errors: list[ErrorCode] = []
    calls: list[CallTelemetry] = []

    image_paths: list[Path] = []
    for att in attachments:
        if att.type != "image":
            continue
        path = Path(att.resolved_path) if att.resolved_path else Path(att.path)
        if path.exists():
            image_paths.append(path)

    def _one(path: Path) -> tuple[EvidenceItem, list[ErrorCode], CallTelemetry | None]:
        if path.suffix.lower() == ".svg":
            ev, errs = _analyze_svg(path)
            return ev, errs, None
        return _analyze_raster_photo(path, client)

    # Raster photos each need a cloud vision call: analyze them concurrently, keep input order.
    workers = min(len(image_paths), client.settings.max_parallel_calls)
    if workers > 1 and any(p.suffix.lower() != ".svg" for p in image_paths):
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="vision") as pool:
            outputs = list(pool.map(_one, image_paths))
    else:
        outputs = [_one(p) for p in image_paths]

    for ev, errs, tel in outputs:
        evidences.append(ev)
        errors.extend(errs)
        if tel:
            calls.append(tel)

    return evidences, errors, calls
