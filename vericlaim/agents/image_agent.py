"""Agent image : controle qualite + analyse des dommages.

- SVG synthetiques du depot : lecture des metadonnees (<title>, <desc>, <text>).
  C'est assume et documente : ces illustrations ne sont pas des photos.
- Photos (jpg/png...) : controle qualite (resolution, exposition, nettete) puis
  modele de vision VehiDE s'il est configure (voir vision.py).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ..models import Attachment, ErrorState, Evidence, PipelineIssue
from ..text_utils import extract_zones, has_keyword, normalize, slug, view_zones
from ..vision import get_damage_model

# Lexique general du domaine (FR/EN), organise par familles. Recherche en mot entier
# (text_utils.find_keywords) ; "*" = racine declaree. Les negations sont testees EN PREMIER.
NO_DAMAGE = [
    "aucun dommage", "sans dommage", "pas de dommage", "aucune trace", "aucun choc", "sans defaut",
    "rien a signaler", "etat normal", "bon etat", "intact", "comme neuf",
    "no damage", "not damaged", "undamaged", "no visible damage", "no marks", "no dent", "no scratch",
    "good condition", "perfect condition", "pristine", "looks fine", "like new",
]
DAMAGE = [
    # FR
    "dommage", "endommag*", "enfonc*", "bosse", "bossel*", "rayure", "raye", "eraflure", "fissur*", "felure",
    "cass*", "brise", "deform*", "froiss*", "choc", "impact", "abim*", "arrach*", "dechir*", "defonc*", "ecras*",
    # EN
    "damage", "dent", "scratch", "scrape", "crack", "broken", "shatter*", "crumpl*", "crush*", "smash*",
    "bent", "torn", "collision mark",
]
SEVERE = ["severe", "major", "majeur", "important", "grave", "detruit", "destroyed", "crush*", "ecras*",
          "considerable*", "total*"]
MINOR = ["leger", "legere", "minor", "rayure", "scratch", "eraflure", "superficiel*", "superficial", "small",
         "petit*"]

MIN_SIDE_PX = 224
# Une zone issue de la vue DECLAREE n'est pas verifiee visuellement : confiance plafonnee.
DECLARED_VIEW_MAX_CONF = 0.75


def _svg_texts(path: Path) -> tuple[str, str]:
    root = ET.parse(path).getroot()
    texts = []
    title = ""
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in ("title", "desc", "text") and el.text:
            texts.append(el.text.strip())
            if tag == "title":
                title = el.text.strip()
    return title, " | ".join(texts)


def _analyse_svg(path: Path, eid: str, view: str | None = None) -> Evidence:
    title, content = _svg_texts(path)
    t = normalize(content)
    if has_keyword(t, NO_DAMAGE):
        severity, damaged = "none", False
    elif has_keyword(t, DAMAGE):
        severity = "severe" if has_keyword(t, SEVERE) else "minor" if has_keyword(t, MINOR) else "moderate"
        damaged = True
    else:
        severity, damaged = "unknown", None

    zones = sorted(extract_zones(content))
    zones_source = "image"
    if not zones and view_zones(view):
        zones, zones_source = sorted(view_zones(view)), "declared_view"
    if damaged:
        claim = f"L'image {path.name} montre un dommage ({severity}) zone(s) {zones or '?'} : {title}."
    elif damaged is False:
        claim = f"L'image {path.name} ne montre pas de dommage notable zone(s) {zones or '?'} : {title}."
    else:
        claim = f"L'image {path.name} ne permet pas de conclure sur un dommage."
    return Evidence(
        evidence_id=eid, source_type="image", source_ref=f"{path.name}#svg-metadata",
        claim=claim, confidence=0.85 if damaged is not None else 0.3,
        attributes={"kind": "image_damage", "damaged": damaged, "severity": severity, "zones": zones,
                    "method": "svg-metadata", "synthetic": "synthetique" in t, "zones_source": zones_source,
                    "declared_view": view},
    )


def _quality_check(path: Path) -> tuple[bool, str, dict]:
    import numpy as np
    from PIL import Image

    with Image.open(path) as img:
        img.load()
        w, h = img.size
        gray = np.asarray(img.convert("L").resize((min(w, 512), min(h, 512))), dtype=np.float32)
    brightness = float(gray.mean())
    # variance du laplacien : faible = image floue
    lap = (-4 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
    sharpness = float(lap.var())
    metrics = {"width": w, "height": h, "brightness": round(brightness, 1), "sharpness": round(sharpness, 1)}
    if min(w, h) < MIN_SIDE_PX:
        return False, f"resolution trop faible ({w}x{h})", metrics
    if brightness < 25 or brightness > 235:
        return False, f"exposition inutilisable (luminosite {brightness:.0f})", metrics
    if sharpness < 15:
        return False, f"image trop floue (nettete {sharpness:.1f})", metrics
    return True, "ok", metrics


def _analyse_photo(path: Path, eid: str, view: str | None = None) -> tuple[Evidence | None, PipelineIssue | None]:
    ok, reason, metrics = _quality_check(path)
    if not ok:
        return None, PipelineIssue(state=ErrorState.LOW_QUALITY, step="image_agent",
                                   message=f"Image inutilisable : {reason}.", source_ref=path.name)
    model = get_damage_model()
    if model is None:
        return Evidence(
            evidence_id=eid, source_type="image", source_ref=path.name,
            claim=f"L'image {path.name} est exploitable mais aucun modele de vision n'est disponible.",
            confidence=0.2,
            attributes={"kind": "image_damage", "damaged": None, "severity": "unknown", "zones": [],
                        "method": "quality-only", "quality": metrics},
        ), None
    pred = model.predict(str(path))
    state = "montre un dommage" if pred.damaged else "ne montre pas de dommage notable"
    zones, zones_source, conf = list(pred.zones), "image", pred.confidence
    declared = sorted(view_zones(view))
    if pred.zones:
        side = ""
    elif declared:
        # prise de vue guidee : le cote vient de la declaration de l'assure, pas de l'image
        zones, zones_source = declared, "declared_view"
        conf = min(conf, DECLARED_VIEW_MAX_CONF)
        side = f" ; vue declaree par l'assure : {view} -> zone(s) {declared}, non verifiee visuellement"
    else:
        side = " ; cote du vehicule non determinable sur la photo (aucune vue declaree)"
    return Evidence(
        evidence_id=eid, source_type="image", source_ref=f"{path.name}#{pred.model_name}",
        claim=f"L'image {path.name} {state} (modele VehiDE : {pred.severity}, "
              f"{', '.join(pred.labels) or 'aucune classe'}{side}).",
        confidence=round(conf, 3),
        attributes={"kind": "image_damage", "damaged": pred.damaged, "severity": pred.severity,
                    "zones": zones, "zones_source": zones_source, "declared_view": view,
                    "labels": pred.labels, "method": pred.model_name, "quality": metrics},
    ), None


def run(attachments: list[Attachment]) -> tuple[list[Evidence], list[PipelineIssue]]:
    evidences: list[Evidence] = []
    issues: list[PipelineIssue] = []
    for att in attachments:
        if att.kind != "image" or not att.exists:
            continue
        path = Path(att.path)
        eid = f"ev-image-{slug(path.stem)}"
        try:
            if path.suffix.lower() == ".svg":
                evidences.append(_analyse_svg(path, eid, att.view))
            else:
                ev, issue = _analyse_photo(path, eid, att.view)
                if ev:
                    evidences.append(ev)
                if issue:
                    issues.append(issue)
        except Exception as exc:  # fichier corrompu / format invalide
            issues.append(PipelineIssue(state=ErrorState.LOW_QUALITY, step="image_agent",
                                        message=f"Image illisible ({exc.__class__.__name__}).",
                                        source_ref=path.name))
    return evidences, issues
