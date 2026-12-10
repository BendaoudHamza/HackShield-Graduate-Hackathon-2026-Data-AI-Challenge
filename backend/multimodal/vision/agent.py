"""Visual Damage Intelligence agent.

Per image:
  1. secure ingestion (sniff, size) ; SVG -> sanitise (text removed) -> rasterise
  2. deterministic quality gate (OpenCV)
  3. illustrations with a marked region (option 1): OpenCV localises, the model
     only names the part under a system-drawn outline; side and front/rear are
     derived geometrically from the vehicle orientation (no one-shot guess)
     otherwise: path A OpenAI vision (structured, voted) + path B OpenCV baseline
  4. fusion by IoU ; agreement raises confidence, disagreement is reported
  5. one evidence per image (+ a diagnostic evidence when the image is unusable)

Attributes follow INTEGRATION_CONTRACT.md 1.1.0 section 12 (Vision).
"""

from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from backend.multimodal.common import llm
from backend.multimodal.common.security import check_file, slug
from backend.multimodal.compat import AgentError, Evidence
from backend.multimodal.contracts import AgentReport, ClaimFile, TaskInput, Usage, err, finalize
from backend.multimodal.vision import opencv_detector, quality, svg, vlm

VERSION = "vision-agent/0.3.0"
SEVERITY_ORDER = {"unknown": -1, "none": 0, "minor": 1, "moderate": 2, "severe": 3}
SEVERITY_FR = {"none": "aucun", "minor": "léger", "moderate": "modéré", "severe": "important", "unknown": "de gravité indéterminée"}
# quality codes stay in the attributes; sentences use French labels
ISSUE_FR = {"too_small": "trop petite", "blurry": "floue", "too_dark": "trop sombre", "overexposed": "surexposée",
            "no_content": "sans contenu", "low_contrast": "contraste faible"}
IOU_AGREE = 0.3
# Baseline confidence of the colour heuristic alone (no learned model): kept low on purpose.
OPENCV_ONLY_CONFIDENCE = 0.6
OPENCV_CLEAR_CONFIDENCE = 0.55


def iou(a: list[float], b: list[float]) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def image_key(name: str) -> str:
    key = slug(Path(name).stem)
    for prefix in ("damage-", "img-", "image-", "photo-"):
        if key.startswith(prefix) and len(key) > len(prefix):
            key = key[len(prefix):]
    return key


def _clip_bbox(b: list[float]) -> list[float]:
    x0, y0, x1, y1 = (min(max(float(v), 0.0), 1.0) for v in b)
    return [round(min(x0, x1), 4), round(min(y0, y1), 4), round(max(x0, x1), 4), round(max(y0, y1), 4)]


def load_image(f: ClaimFile) -> tuple[np.ndarray, bytes, dict[str, Any]]:
    """Return (rgb array, png bytes, info). Raises ValueError for unsupported input."""
    check = check_file(f.path)
    info: dict[str, Any] = {"detected_kind": check.kind}
    if check.kind == "svg":
        text = f.path.read_text(encoding="utf-8", errors="strict")
        clean, report = svg.sanitize_svg(text, strip_text=True)
        info["svg_sanitized"] = {
            "removed_elements": report.removed_elements,
            "removed_attributes": report.removed_attributes,
            "removed_text_chars": report.removed_text_chars,
        }
        png = svg.rasterize_svg(clean)
    elif check.kind in {"png", "jpeg", "webp"}:
        with Image.open(f.path) as im:
            im.load()
            if max(im.size) > svg.MAX_RASTER_SIDE:
                im.thumbnail((svg.MAX_RASTER_SIDE, svg.MAX_RASTER_SIDE))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="PNG")
            png = buf.getvalue()
    else:
        raise ValueError(f"Type d'image non supporte ({check.kind}).")
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    return rgb, png, info


def _fuse(det: opencv_detector.DetectorResult, vres: vlm.VLMImageAnalysis | None) -> dict[str, Any]:
    """Combine both paths into a single per-image finding."""
    regions = det.regions if det.applicable else []
    if vres is not None:
        damages = [d for d in vres.damages if len(d.bbox) == 4]
        if damages:
            matches = []
            for d in damages:
                box = _clip_bbox(d.bbox)
                best = max(regions, key=lambda r: iou(r.bbox, box), default=None)
                score = iou(best.bbox, box) if best else 0.0
                matches.append((d, box, best if score >= IOU_AGREE else None, score))
            d, box, region, score = max(matches, key=lambda m: (SEVERITY_ORDER[m[0].severity], m[0].confidence))
            agree = region is not None
            conf = d.confidence
            if det.applicable:
                conf = min(0.97, conf + 0.1) if agree else conf * 0.8
            # The VLM may abstain on severity; when both paths agree on the region,
            # fall back to the documented area-ratio measure instead of guessing.
            severity, severity_method = d.severity, "vlm"
            if severity == "unknown" and agree and region is not None:
                severity, severity_method = region.severity, "area_ratio"
            return {
                "damage": True, "zone": d.zone, "zone_raw": d.zone_raw, "damage_type": d.damage_type,
                "severity": severity, "severity_method": severity_method, "bbox": box, "confidence": conf,
                "method": "openai-vision+opencv" if agree else "openai-vision",
                "agreement": ("agree" if agree else "disagree") if det.applicable else "opencv-not-applicable",
                "iou": round(score, 3), "damage_count": len(damages), "visual_evidence": d.visual_evidence,
            }
        if regions:  # the VLM sees nothing, the heuristic sees something
            return {"damage": True, "zone": "unknown", "damage_type": "unknown", "severity": "unknown",
                    "bbox": regions[0].bbox, "confidence": 0.4, "method": "opencv", "agreement": "disagree"}
        return {"damage": False, "confidence": 0.85 if det.applicable else 0.75,
                "method": "openai-vision+opencv" if det.applicable else "openai-vision",
                "agreement": "agree" if det.applicable else "opencv-not-applicable"}
    # OpenCV only
    if not det.applicable:
        return {"damage": None, "method": "none", "note": det.reason}
    if regions:
        r = regions[0]
        return {"damage": True, "zone": "unknown", "damage_type": "unknown", "severity": r.severity,
                "bbox": r.bbox, "position_hint": r.position_hint, "confidence": OPENCV_ONLY_CONFIDENCE,
                "method": "opencv", "agreement": "single-path"}
    return {"damage": False, "confidence": OPENCV_CLEAR_CONFIDENCE, "method": "opencv", "agreement": "single-path"}


# --- option 1: illustration part naming ------------------------------------
FAMILY_FR = {"bumper": "pare-chocs", "door": "portière", "hood": "capot", "roof": "toit", "trunk": "coffre",
             "windshield": "pare-brise", "rear_window": "lunette arrière", "fender": "aile", "lamp": "feu",
             "mirror": "rétroviseur", "wheel": "roue", "other": "pièce", "undetermined": "pièce non identifiée"}
DIRECT_ZONE = {"hood": "hood", "roof": "roof", "trunk": "trunk", "windshield": "windshield"}
OUTLINE_RGB = (0, 90, 255)


def _outline(png: bytes, bbox: list[float]) -> bytes:
    """Draw the system outline around the region the model must name."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = im.size
    pad = 0.015
    box = [max(0, (bbox[0] - pad) * w), max(0, (bbox[1] - pad) * h),
           min(w - 1, (bbox[2] + pad) * w), min(h - 1, (bbox[3] + pad) * h)]
    ImageDraw.Draw(im).rectangle(box, outline=OUTLINE_RGB, width=max(3, w // 200))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def orientation_is_reliable(votes: vlm.VoteInfo) -> bool:
    """Orientation is trusted only on a unanimous vote with at least two answers.

    The voted key includes the front direction, so unanimity means every answer
    agrees on it. Anything less leaves side and front/rear undetermined.
    """
    return votes.votes >= 2 and votes.agree == votes.votes


def derive_side(front: str, bbox: list[float], vehicle_bbox: list[float] | None) -> str:
    """Vehicle side (driver's frame) from the orientation and the region position.

    Profile facing image-left shows the vehicle's left side, facing right its right side.
    Front view mirrors left/right; rear view does not. Central regions stay undetermined.
    """
    if front == "left":
        return "left"
    if front == "right":
        return "right"
    if front not in {"toward_viewer", "away_from_viewer"} or not vehicle_bbox:
        return "undetermined"
    cx = (bbox[0] + bbox[2]) / 2
    rx = (cx - vehicle_bbox[0]) / max(1e-6, vehicle_bbox[2] - vehicle_bbox[0])
    if 0.4 <= rx <= 0.6:
        return "undetermined"
    image_left = rx < 0.4
    return ("right" if image_left else "left") if front == "toward_viewer" else ("left" if image_left else "right")


def derive_longitudinal(front: str, bbox: list[float], vehicle_bbox: list[float] | None, vlm_value: str) -> tuple[str, str]:
    """Front/rear of the part: geometric in a profile view, else the model's answer."""
    if front in {"left", "right"} and vehicle_bbox:
        cx = (bbox[0] + bbox[2]) / 2
        rx = (cx - vehicle_bbox[0]) / max(1e-6, vehicle_bbox[2] - vehicle_bbox[0])
        toward_front = rx < 0.5 if front == "left" else rx > 0.5
        return ("front" if toward_front else "rear"), "geometry"
    if front == "toward_viewer":
        return "front", "view"
    if front == "away_from_viewer":
        return "rear", "view"
    return vlm_value, "vlm"


def compose_zone(family: str, side: str, longitudinal: str) -> tuple[str, str]:
    """Contract zone + French label. Unknown parts of the label stay explicit."""
    side_fr = {"left": "gauche", "right": "droite"}.get(side)
    long_fr = {"front": "avant", "rear": "arrière"}.get(longitudinal)
    if family == "door":
        label = " ".join(x for x in ("portière", long_fr, side_fr) if x)
        if side_fr and long_fr:
            return f"{side}_{longitudinal}_door", label
        missing = [m for m, v in (("côté", side_fr), ("avant/arrière", long_fr)) if not v]
        return "unknown", f"{label} ({' et '.join(missing)} non déterminable)"
    if family == "bumper":
        if long_fr:
            return f"{longitudinal}_bumper", f"pare-chocs {long_fr}"
        return "unknown", "pare-chocs (avant/arrière non déterminable)"
    if family in DIRECT_ZONE:
        return DIRECT_ZONE[family], FAMILY_FR[family]
    if family == "undetermined":
        return "unknown", FAMILY_FR[family]
    label = " ".join(x for x in (FAMILY_FR[family], long_fr, side_fr) if x)
    return "other", label


def _name_marked_region(det: opencv_detector.DetectorResult, png: bytes, usage: Usage,
                        art: dict[str, Any]) -> tuple[dict[str, Any], vlm.VLMPartNaming, vlm.VoteInfo]:
    region = det.regions[0]
    named, votes = vlm.name_region_voted(_outline(png, region.bbox), region.bbox, usage)
    art["vlm_part"] = named.model_dump()
    art["vlm_votes"] = {"votes": votes.votes, "agree": votes.agree, "cached": votes.cached}
    front = named.front_of_vehicle_in_image
    orientation_note = None
    if not orientation_is_reliable(votes):
        # Side and front/rear are only asserted when every vote agrees: a 2/3 majority on the
        # vehicle orientation was seen to flip between runs on the same drawing.
        orientation_note = (f"Orientation du véhicule non retenue : votes non unanimes ({votes.agree}/{votes.votes}). "
                            "Le côté et la position avant/arrière ne sont pas affirmés.")
        front = "undetermined"
        side, longitudinal, long_method = "undetermined", "undetermined", "withheld_split_vote"
    else:
        side = derive_side(front, region.bbox, det.vehicle_bbox)
        longitudinal, long_method = derive_longitudinal(front, region.bbox, det.vehicle_bbox, named.longitudinal_position)
    zone, zone_raw = compose_zone(named.part_family, side, longitudinal)
    if not named.marked_region_is_damage_marker:
        # the model says the region is a normal part (lamp, logo...): keep it visible, low confidence
        return ({"damage": True, "zone": zone, "zone_raw": zone_raw, "damage_type": "unknown",
                 "severity": "unknown", "bbox": region.bbox, "confidence": 0.4, "method": "opencv",
                 "agreement": "disagree", "position_hint": region.position_hint}, named, votes)
    return ({"damage": True, "zone": zone, "zone_raw": zone_raw, "damage_type": named.damage_type,
             "severity": region.severity, "severity_method": "area_ratio", "bbox": region.bbox,
             "confidence": min(0.95, 0.55 + 0.4 * named.confidence),
             "method": "opencv-localization+openai-part-naming", "agreement": "agree",
             "part_naming": {"front_of_vehicle": front, "side": side, "longitudinal": longitudinal,
                             "longitudinal_method": long_method, "part_family": named.part_family,
                             "part_raw_vlm": named.part_raw[:120],
                             "orientation_votes": f"{votes.agree}/{votes.votes}"},
             "orientation_note": orientation_note,
             "visual_evidence": named.visual_evidence}, named, votes)


def analyze_image(f: ClaimFile, usage: Usage) -> tuple[list[Evidence], list[AgentError], dict[str, Any]]:
    name = f.original_name
    key = image_key(name)
    art: dict[str, Any] = {"file": name, "file_id": f.file_id}
    try:
        rgb, png, info = load_image(f)
    except (FileNotFoundError, ValueError, svg.SVGRejected, OSError) as exc:
        return [], [err("invalid_input", str(exc), name)], art
    art.update(info)
    q = quality.assess(rgb)
    w, h = int(rgb.shape[1]), int(rgb.shape[0])
    art["quality"] = q.as_dict()
    art["image_size"] = [w, h]
    base_attrs: dict[str, Any] = {"image_width_px": w, "image_height_px": h, **f.source_attrs()}
    errors: list[AgentError] = []
    evidences: list[Evidence] = []

    if not q.usable:
        evidences.append(Evidence(
            evidence_id=f"ev-image-{key}-quality", source_type="image", source_ref=f.ref("full"),
            claim=f"L'image {name} est inexploitable pour l'analyse des dommages ({', '.join(ISSUE_FR.get(i, i) for i in q.issues)}).",
            confidence=0.9, attributes={**base_attrs, "image_quality": "unusable", "quality_issues": q.issues},
        ))
        errors.append(err("low_quality", f"Image inexploitable : {', '.join(ISSUE_FR.get(i, i) for i in q.issues)}.", name))
        return evidences, errors, art

    usage.engines_tried.append("opencv")
    det = opencv_detector.detect(rgb, q.is_illustration)
    art["opencv"] = {"applicable": det.applicable, "reason": det.reason, "vehicle_bbox": det.vehicle_bbox,
                     "regions": [r.__dict__ for r in det.regions]}

    vres: vlm.VLMImageAnalysis | vlm.VLMPartNaming | None = None
    votes: vlm.VoteInfo | None = None
    fused: dict[str, Any] | None = None
    part_mode = q.is_illustration and det.applicable and bool(det.regions)
    art["vision_mode"] = "illustration-part-naming" if part_mode else "open-analysis"
    if llm.llm_configured("VISION"):
        try:
            if part_mode:
                fused, vres, votes = _name_marked_region(det, png, usage, art)
            else:
                vres, votes = vlm.analyze_voted(png, usage)
                art["vlm"] = vres.model_dump()
                art["vlm_votes"] = {"votes": votes.votes, "agree": votes.agree, "cached": votes.cached}
        except llm.LLMUnavailable as exc:
            errors.append(err(exc.code, str(exc), name, exc.retryable))
    else:
        art["vlm"] = None
        art["vlm_note"] = "Vision OpenAI non configurée : analyse limitée à l'heuristique OpenCV."

    if vres is not None and not vres.vehicle_present:
        evidences.append(Evidence(
            evidence_id=f"ev-image-{key}-out-of-domain", source_type="image", source_ref=f.ref("full"),
            claim=f"L'image {name} ne montre pas de véhicule identifiable.",
            confidence=0.8, attributes={**base_attrs, "image_quality": "out_of_domain", "view": vres.view},
        ))
        errors.append(err("low_quality", "Image hors domaine (aucun véhicule).", name))
        return evidences, errors, art

    if fused is None:
        fused = _fuse(det, vres if isinstance(vres, vlm.VLMImageAnalysis) else None)
    if votes is not None and fused.get("damage") is not None and votes.votes > 1:
        # split votes are an explicit uncertainty: confidence scales with agreement
        fused["confidence"] = fused["confidence"] * (0.5 + 0.5 * votes.ratio)
        fused["vlm_vote"] = f"{votes.agree}/{votes.votes}"
    art["fused"] = fused
    if fused.get("damage") is None:
        errors.append(err("extraction_failed", f"Aucune méthode d'analyse applicable : {fused.get('note')}", name))
        return evidences, errors, art

    attrs: dict[str, Any] = {**base_attrs, "analysis_method": fused["method"],
                             "paths_agreement": fused.get("agreement"), "image_quality": "usable",
                             "is_illustration": q.is_illustration}
    if vres is not None:
        attrs["view"] = vres.view
        if fused.get("orientation_note"):
            # the model's own note explains an orientation that was not retained
            attrs["uncertainty"] = fused["orientation_note"]
        elif vres.uncertainty_notes:
            attrs["uncertainty"] = vres.uncertainty_notes[:300]
        if vres.suspicious_instructions_found:
            attrs["injection_suspected"] = True

    if fused["damage"]:
        attrs.update(zone=fused["zone"], severity=fused["severity"], damage_type=fused["damage_type"],
                     bbox_normalized=fused["bbox"])
        for k in ("zone_raw", "severity_method", "vlm_vote", "position_hint", "iou", "damage_count", "part_naming"):
            if fused.get(k) is not None:
                attrs[k] = fused[k]
        if "opencv" in fused["method"] and det.regions:
            attrs["damage_area_ratio"] = det.regions[0].area_ratio_vehicle
            attrs["mask_polygon_normalized"] = det.regions[0].polygon
        zone_txt = fused.get("zone_raw") or (fused["zone"] if fused["zone"] != "unknown" else None)
        where = f"sur la zone « {zone_txt} »" if zone_txt else f"({fused.get('position_hint', 'zone non identifiée')})"
        bbox = fused["bbox"]
        evidences.append(Evidence(
            evidence_id=f"ev-image-{key}-damage", source_type="image",
            source_ref=f.ref("bbox=" + ",".join(f"{v:.3f}" for v in bbox)),
            claim=f"L'image {name} montre un dommage {SEVERITY_FR[fused['severity']]} {where}.",
            confidence=round(fused["confidence"], 4), attributes=attrs,
        ))
    else:
        attrs["severity"] = "none"
        if fused.get("vlm_vote"):
            attrs["vlm_vote"] = fused["vlm_vote"]
        view = f" (vue {vres.view})" if vres is not None and vres.view != "unknown" else ""
        evidences.append(Evidence(
            evidence_id=f"ev-image-{key}-clear", source_type="image", source_ref=f.ref("full"),
            claim=f"L'image {name}{view} ne montre pas de dommage notable.",
            confidence=round(fused["confidence"], 4), attributes=attrs,
        ))
    if fused.get("agreement") == "disagree":
        errors.append(err("low_quality", "Désaccord entre le modèle de vision et l'heuristique OpenCV ; confiance réduite.", name))
    return evidences, errors, art


def run_vision_agent(inp: TaskInput) -> AgentReport:
    started = time.perf_counter()
    usage = Usage()
    evidences: list[Evidence] = []
    errors: list[AgentError] = []
    images: list[dict[str, Any]] = []
    for f in inp.files:
        t0 = time.perf_counter()
        evs, errs, art = analyze_image(f, usage)
        art["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        images.append(art)
        evidences += evs
        errors += errs
    return finalize("vision", VERSION, inp.claim_id, evidences, errors, usage, started,
                    {"images": images, "cost_known": usage.cost_usd is not None}, skipped=not inp.files)
