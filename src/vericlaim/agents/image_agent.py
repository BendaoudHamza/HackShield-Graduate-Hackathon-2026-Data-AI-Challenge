"""Agent Image (CODE pur pour l'instant) : lit les annotations des SVG synthetiques.

Un SVG est du XML : on lit `<title>`, `<desc>` et les `<text>`. Ce n'est PAS de la vision :
la confiance est donc plus basse que celle d'un champ de formulaire. Les photos reelles
(.png/.jpg) necessitent un modele avec vision : non implemente, l'agent leve `ExtractionError`.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..interfaces import ClaimContext, ExtractionError
from ..schemas import Evidence

_NS = {"s": "http://www.w3.org/2000/svg"}
_NO_DAMAGE = re.compile(r"sans dommage|aucun dommage|intact", re.IGNORECASE)
_ZONE_TO_ANALYSE = re.compile(r"zone a analyser\s*:\s*(.+)", re.IGNORECASE)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def read_svg_annotations(path: Path) -> tuple[str, str, list[str]]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ExtractionError(f"{path.name}: SVG illisible ({exc})", "low_quality") from exc
    title = (root.findtext("s:title", default="", namespaces=_NS) or "").strip()
    desc = (root.findtext("s:desc", default="", namespaces=_NS) or "").strip()
    texts = [(t.text or "").strip() for t in root.iterfind(".//s:text", _NS) if (t.text or "").strip()]
    return title, desc, texts


def _zone(title: str, texts: list[str]) -> str:
    for t in texts:
        m = _ZONE_TO_ANALYSE.match(t)
        if m:
            return m.group(1).strip()
    for t in texts:
        if ":" in t and not t.upper().startswith("DONNEE SYNTHETIQUE"):
            return t.split(":", 1)[0].strip()
    return title or "zone inconnue"


def parse_svg(path: Path) -> Evidence:
    title, desc, texts = read_svg_annotations(path)
    if not (title or desc or texts):
        raise ExtractionError(f"{path.name}: aucune annotation exploitable", "low_quality")
    combined = " ".join([title, desc, *texts])
    damage_visible = not _NO_DAMAGE.search(combined)
    zone = _zone(title, texts)
    verdict = "montre un dommage" if damage_visible else "ne montre pas de dommage notable"
    return Evidence(
        evidence_id=f"ev-image-{_slug(path.stem)}",
        source_type="image",
        source_ref=f"{path.name}#annotations",
        claim=f"D'apres les annotations de l'image synthetique, la vue {verdict} (zone : {zone}).",
        confidence=0.85,
        attributes={
            "zone": zone,
            "damage_visible": damage_visible,
            "severity": "unspecified" if damage_visible else "none",
            "title": title,
        },
    )


def image_agent(ctx: ClaimContext) -> list[Evidence]:
    evidences: list[Evidence] = []
    for att in ctx.attachments:
        if not att.exists:
            continue
        if att.suffix == ".svg":
            evidences.append(parse_svg(att.path))
        elif att.suffix in {".png", ".jpg", ".jpeg"}:
            raise ExtractionError(
                f"{att.path.name}: photo reelle, analyse par modele de vision non implementee", "extraction_failed"
            )
    return evidences