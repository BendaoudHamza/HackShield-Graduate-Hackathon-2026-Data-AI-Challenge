"""Image extractor (owner: AI).

Step 1: synthetic SVG (title/desc/text). Raster photos (VehiDE) are handled by the
vision baseline planned for step 3; until then they yield a low_quality evidence.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..schemas import Evidence
from .estimate import ExtractionError, slugify

RASTER = {".png", ".jpg", ".jpeg", ".webp"}
_NO_DAMAGE = re.compile(r"sans dommage|aucun dommage|intact", re.I)


def extract_image(path: Path) -> list[Evidence]:
    eid = f"ev-image-{slugify(path.stem)}"
    if path.suffix.lower() in RASTER:
        return [Evidence(evidence_id=eid, source_type="image", source_ref=path.name,
                         claim="Photo recue mais non analysee (analyseur raster indisponible).",
                         confidence=0.2, attributes={"error": "low_quality", "severity": "unknown"})]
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
