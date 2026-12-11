"""Image extractor (owner: AI).

SVG  : synthetic sample images (title/desc/text) provided by the organisers.
RASTER (JPG/PNG): real photos. With a vision backend -> severity/damage evidence; without one -> low_quality
evidence and human review. Every raster photo also gets a perceptual hash so a photo reused across claims is caught.
"""

from __future__ import annotations


import os
import re


import xml.etree.ElementTree as ET
from pathlib import Path

from ..schemas import Evidence
from ..vision.phash import dhash
from .estimate import ExtractionError, slugify

RASTER = {".png", ".jpg", ".jpeg", ".webp"}
_NO_DAMAGE = re.compile(r"sans dommage|aucun dommage|intact", re.I)
MIN_VISION_CONF = float(os.environ.get("VERICLAIM_MIN_VISION_CONF", "0.65"))  # below this the model is guessing: human review # below this the model is guessing: human review # below this the model is guessing: treat the photo as unusable (human review)


def _raster(path: Path, eid: str, vision, registry, claim_id: str) -> list[Evidence]:
    attrs: dict = {}
    try:
        h = dhash(path)
        attrs["phash"] = f"{h:016x}"
        if registry is not None:
            others = registry.check_and_add(h, claim_id)
            if others:
                attrs["reused_in"] = others
    except Exception:
        pass  # unreadable image: handled below
    if vision is None:
        return [Evidence(evidence_id=eid, source_type="image", source_ref=path.name,
                         claim="Photo recue mais non analysee (aucun modele de vision disponible).",
                         confidence=0.2, attributes={**attrs, "error": "low_quality", "severity": "unknown"})]
    try:
        r = vision.predict(path)
    except Exception as exc:
        raise ExtractionError(f"Analyse de la photo impossible : {exc}") from exc
    types = f", types : {', '.join(r.classes)}" if r.classes else ""
    ev_attrs = {**attrs, "severity": r.severity, "damage_pct": r.damage_pct, "classes": r.classes, "model": r.backend}
    if r.confidence < MIN_VISION_CONF:
        ev_attrs["error"] = "low_quality"
    return [Evidence(evidence_id=eid, source_type="image", source_ref=path.name,
                     claim=f"Photo analysee : dommage de gravite '{r.severity}' (~{r.damage_pct:g} % de la surface{types}).",
                     confidence=r.confidence, attributes=ev_attrs)]


def extract_image(path: Path, vision=None, registry=None, claim_id: str = "") -> list[Evidence]:
    eid = f"ev-image-{slugify(path.stem)}"
    if path.suffix.lower() in RASTER:
        return _raster(path, eid, vision, registry, claim_id)
    try:
        root = ET.parse(path).getroot()
    except Exception as exc:
        raise ExtractionError(f"Image illisible: {exc}") from exc
    texts = [(el.text or "").strip() for el in root.iter() if el.tag.endswith(("title", "desc", "text"))]
    blob = " | ".join(t for t in texts if t)
    if not blob:
        raise ExtractionError("Image sans contenu exploitable")
    zone_m = re.search(r"(?:Zone a analyser|Pare-chocs avant|Carrosserie arriere)\s*:\s*(.+?)(?:\s*\||$)", blob)
    zone = zone_m.group(1).strip() if zone_m else "non precisee"
    if _NO_DAMAGE.search(blob):
        return [Evidence(evidence_id=eid, source_type="image", source_ref=path.name,
                         claim=f"Aucun dommage notable visible ({zone}).",
                         confidence=0.87, attributes={"zone": zone, "severity": "none"})]
    return [Evidence(evidence_id=eid, source_type="image", source_ref=path.name,
                     claim=f"Un dommage est visible sur la zone : {zone}.",
                     confidence=0.9, attributes={"zone": zone, "severity": "moderate"})]
