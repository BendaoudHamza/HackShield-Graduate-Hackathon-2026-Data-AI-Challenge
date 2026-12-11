"""Image agent.

- SVG (the kit's synthetic illustrations): the <title>/<desc>/<text> annotations are read and recorded with
  ``method = "svg_annotation"``. This is NOT computer vision and is labelled as such (docs/DECISIONS.md D-05);
  confidence is capped at ``SVG_CONFIDENCE_CAP``.
- Raster photos: EXIF capture date and pHash (the pHash is its own evidence, cited by the photo-reuse signal),
  quality gate (size, blank, blur), then the fine-tuned damage detector (``vision_yolo``) if it loaded. Without it
  the photo is recorded as received but not analysed, with the reason (weights missing, hash mismatch, ultralytics
  not installed, vision disabled) - it never counts as support.
  With it: one photo evidence with ``support`` = strong | weak | none and one evidence per kept detection.
  Only ``strong`` support satisfies the photo modality of D-14; scratch-only (``weak``) and ``none`` do not, and
  ``none`` is missing support, not a contradiction (D-10).

Every image evidence carries ``source`` ("annotation" | "vision" | "none") and ``vision`` (bool) so that the
explanation, the letter and the UI can say where an image finding comes from (D-17).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from vericlaim.models import Attachment, Evidence, StageResult
from vericlaim.textnorm import severity_of, zone_tokens

from .base import AGENT_VERSION, SpecialistOutput, slug

AGENT = f"image_agent@{AGENT_VERSION}"
SVG_CONFIDENCE_CAP = 0.7
MIN_SIDE_PX = 200
MIN_STDDEV = 6.0  # below: blank / uniform image
MIN_EDGE_VARIANCE = 12.0  # below: too blurry


def _svg_annotation(path: Path) -> dict:
    root = ET.parse(path).getroot()
    texts = {"title": [], "desc": [], "text": []}
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in texts and (el.text or "").strip():
            texts[tag].append(el.text.strip())
    # Headings such as "DONNEE SYNTHETIQUE - ..." carry no damage information.
    body = [t for t in texts["title"] + texts["desc"] + texts["text"] if not t.upper().startswith("DONNEE")]
    joined = " ".join(body)
    severity = severity_of(joined) or "unknown"
    return {"annotation_text": joined, "severity": severity, "damage_visible": severity not in ("none", "unknown"),
            "zones": sorted(zone_tokens(joined))}


def _raster_metadata(path: Path) -> dict:
    """Perceptual hash (photo reuse across claims) and EXIF capture date (D-20). Each is None when unavailable;
    the pHash needs the optional ``photos`` extra (imagehash)."""
    from PIL import Image

    meta: dict = {"phash": None, "capture_date": None}
    with Image.open(path) as im:
        exif = im.getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, else DateTime
        if raw:
            try:
                meta["capture_date"] = datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S").date().isoformat()
            except ValueError:
                pass
        try:
            import imagehash

            meta["phash"] = str(imagehash.phash(im))
        except ImportError:
            pass
    return meta


def _raster_quality(path: Path) -> tuple[bool, str, dict]:
    from PIL import Image, ImageFilter, ImageStat

    with Image.open(path) as im:
        im = im.convert("L")
        w, h = im.size
        stats = {"width": w, "height": h}
        if min(w, h) < MIN_SIDE_PX:
            return False, f"resolution too low ({w}x{h})", stats
        small = im.resize((512, round(512 * h / w))) if w > 512 else im
        stats["stddev"] = round(ImageStat.Stat(small).stddev[0], 2)
        if stats["stddev"] < MIN_STDDEV:
            return False, "image is blank or uniform", stats
        stats["edge_variance"] = round(ImageStat.Stat(small.filter(ImageFilter.FIND_EDGES)).var[0], 2)
        if stats["edge_variance"] < MIN_EDGE_VARIANCE:
            return False, "image is too blurry", stats
    return True, "quality ok", stats


def run_image(att: Attachment, img_index: int, detector=None,
              unavailable_reason: str | None = None) -> SpecialistOutput:
    ref = Path(att.path).name
    eid = f"ev-image-{slug(Path(att.path).stem)}"
    eid = eid if img_index == 1 else f"{eid}-{img_index}"
    raster_meta: dict = {}  # EXIF capture date of raster photos; merged into the photo evidence (pHash: own evidence)

    def ev(claim: str, attrs: dict, conf: float, method: str, anchor: str, suffix: str = "") -> Evidence:
        source = {"svg_annotation": "annotation", "vision_model": "vision"}.get(method, "none")
        return Evidence(evidence_id=eid + suffix, source_type="image", source_ref=f"{ref}#{anchor}", claim=claim,
                        confidence=round(conf, 3), produced_by=AGENT, method=method,
                        attributes={"attachment_id": att.attachment_id, "source": source,
                                    "vision": source == "vision", **raster_meta, **attrs})

    if not att.exists or not att.readable:
        state = "invalid_input" if not att.exists else "low_quality"
        reason = "missing" if not att.exists else "unreadable"
        return SpecialistOutput(
            StageResult(stage="image_agent", status="failed", error_state=state, attachment_id=att.attachment_id,
                        message=f"{ref}: image {reason}"),
            [ev(f"The image {ref} is {reason} and could not be analysed.",
                {"readable": False, "reason": reason, "damage_visible": None}, 1.0, "rule", "file")],
        )

    path = Path(att.resolved_path or "")
    if att.detected_type == "svg":
        a = _svg_annotation(path)
        where = ", ".join(a["zones"]) or "unspecified zone"
        claim = (f"The SVG illustration {ref} is annotated as showing damage ({a['severity']}, {where})."
                 if a["damage_visible"] else
                 f"The SVG illustration {ref} is annotated as showing no notable damage ({where}).")
        return SpecialistOutput(
            StageResult(stage="image_agent", status="ok", attachment_id=att.attachment_id,
                        message=f"{ref}: SVG annotation read (not computer vision)"),
            [ev(claim + " Source: SVG text annotations, not computer vision.",
                {**a, "synthetic": True, "readable": True}, SVG_CONFIDENCE_CAP, "svg_annotation", "annotation")],
        )

    # Raster photo
    try:
        raster_meta.update(_raster_metadata(path))
    except Exception:  # metadata is optional; the quality gate below reports unreadable files
        pass
    phash = raster_meta.pop("phash", None)
    return _with_phash(_run_raster(att, path, ref, eid, ev, detector, unavailable_reason), att, ref, eid, phash)


def _with_phash(out: SpecialistOutput, att: Attachment, ref: str, eid: str, phash: str | None) -> SpecialistOutput:
    """The pHash is its own evidence: computed from the pixels, certain whatever the detector says about the photo.
    The photo-reuse signal cites it, so a reused photo with no detections (photo confidence 0.6) does not lower the
    confidence of the fraud-review decision."""
    if phash:
        out.evidences.append(Evidence(
            evidence_id=f"{eid}-phash", source_type="image", source_ref=f"{ref}#phash",
            claim=f"Perceptual hash (pHash) of {ref}: {phash}. Computed from the pixels, used to find the same photo "
                  "in other claims.",
            confidence=1.0, produced_by=AGENT, method="rule",
            attributes={"attachment_id": att.attachment_id, "source": "none", "vision": False, "phash": phash,
                        "photo_evidence": eid}))
    return out


def _run_raster(att: Attachment, path: Path, ref: str, eid: str, ev, detector,
                unavailable_reason: str | None) -> SpecialistOutput:
    ok, note, stats = _raster_quality(path)
    if not ok:
        return SpecialistOutput(
            StageResult(stage="image_agent", status="degraded", error_state="low_quality",
                        attachment_id=att.attachment_id, message=f"{ref}: {note}"),
            [ev(f"The photo {ref} is unusable: {note}.", {"readable": True, "quality_ok": False, "quality": stats,
                "damage_visible": None}, 0.95, "rule", "quality")],
        )
    if detector is None:
        why = unavailable_reason or "no vision model loaded"
        return SpecialistOutput(
            StageResult(stage="image_agent", status="skipped", attachment_id=att.attachment_id,
                        message=f"{ref}: photo not analysed ({why})"),
            [ev(f"The photo {ref} was received (quality ok) but not analysed: {why}.",
                {"readable": True, "quality_ok": True, "quality": stats, "damage_visible": None,
                 "not_analysed_reason": why}, 1.0, "rule", "quality")],
        )
    try:
        result = detector.detect(path)
    except Exception as exc:
        return SpecialistOutput(
            StageResult(stage="image_agent", status="failed", error_state="extraction_failed",
                        attachment_id=att.attachment_id, message=f"{ref}: detector error {type(exc).__name__}"),
            [ev(f"The photo {ref} could not be analysed by the damage detector.",
                {"readable": True, "quality_ok": True, "damage_visible": None}, 1.0, "rule", "detector")],
        )
    return _vision_output(att, ref, eid, ev, result)


def _vision_output(att: Attachment, ref: str, eid: str, ev, result: dict) -> SpecialistOutput:
    """One photo-level evidence (support level, D-10/D-14) plus one evidence per kept detection.

    Detection evidence carries no ``damage_visible``, ``phash`` or ``capture_date``: support, photo reuse and date
    checks stay one per photo. No zone and no severity are taken from the detector.
    """
    dets, support = result["detections"], result["support"]
    model = {"model": result["model"], "model_sha256": result["model_sha256"]}
    det_evs = [Evidence(
        evidence_id=f"{eid}-det-{k}", source_type="image", source_ref=f"{ref}#detection-{k}",
        claim=(f"Detection {k} on {ref}: {d['class']} (confidence {d['confidence']:.3f}, class threshold "
               f"{d['threshold']:.2f})."),
        confidence=d["confidence"], produced_by=AGENT, method="vision_model",
        attributes={"attachment_id": att.attachment_id, "source": "vision", "vision": True, "photo_evidence": eid,
                    "class": d["class"], "box_xyxy": d["box_xyxy"], "area_fraction": d["area_fraction"],
                    "threshold": d["threshold"], **model})
        for k, d in enumerate(dets, 1)]
    classes = ", ".join(sorted({d["class"] for d in dets}))
    if support == "strong":
        claim = f"The damage detector finds {len(dets)} damage region(s) above threshold on {ref} ({classes})."
        conf = max(d["confidence"] for d in dets)
    elif support == "weak":
        claim = (f"The damage detector finds only {classes} on {ref} ({len(dets)} region(s) above threshold). "
                 "This is weak evidence: it does not count as photo support for an automatic decision.")
        conf = max(d["confidence"] for d in dets)
    else:
        claim = (f"The damage detector finds no damage above threshold on {ref}. This is missing photo support, "
                 "not a contradiction.")
        conf = 0.6  # absence of detections is weak evidence
    photo = ev(claim, {"readable": True, "quality_ok": True, "damage_visible": bool(dets), "support": support,
                       "zones": [], "detection_evidence": [e.evidence_id for e in det_evs], **model},
               conf, "vision_model", "detections")
    return SpecialistOutput(
        StageResult(stage="image_agent", status="ok", attachment_id=att.attachment_id,
                    message=f"{ref}: analysed by {result['model']} ({support} support, {len(dets)} detection(s))"),
        [photo, *det_evs],
    )
