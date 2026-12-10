"""Zero-shot routing of the claim domain (auto / habitation / responsabilite civile / sante).

VeriClaim only knows how to decide AUTO claims (one synthetic auto contract). Any claim that
reads like another domain must not be decided automatically: it is routed to a human.

Backends, in order:
  1. a local zero-shot NLI model (facebook/bart-large-mnli or a multilingual mDeBERTa-xnli)
     in models/zeroshot/  (scripts/download_models.py --zeroshot). Never downloaded at runtime.
  2. a transparent keyword fallback (FR + EN), always available.
The result is written into the EvidenceStore as `ev-form-claim-domain` (cited, auditable).
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from .config import ROOT

# These sentences are the NLI "hypotheses": the model scores "Ce sinistre concerne <label>."
# against the claim text, so each label is a short description with typical examples rather
# than one bare word: the NLI model needs something it can entail from the claim text.
DOMAINS = {
    "auto": "accident de voiture ou dommage sur un vehicule",
    "habitation": "sinistre habitation : maison, appartement, degat des eaux, incendie, cambriolage",
    "responsabilite_civile": "responsabilite civile : dommage cause a un tiers ou a ses biens, hors vehicule",
    "sante": "sante : maladie, hospitalisation, frais medicaux",
}
# Fallback when the NLI model is not installed. FR + EN because the kit claims mix both.
# Words like "front"/"rear"/"impact" are counted for auto because they appear in almost every
# car declaration and almost never in home or health claims.
KEYWORDS = {
    "auto": r"voiture|vehicule|véhicule|auto\b|automobile|car\b|vehicle|bumper|pare.?choc|portiere|porti[eè]re|"
            r"capot|hood|aile|fender|phare|headlight|retroviseur|rétroviseur|mirror|pneu|tire|tyre|moteur|engine|"
            r"collision|accroch|stationnement|parking|parked|carrosserie|rayure|scratch|dent\b|impact|choc|"
            r"rear.?ended|crash|garage|constat|immatriculation|plaque|windshield|pare.?brise|front|rear|lateral",
    "habitation": r"maison|appartement|logement|house|home\b|flat\b|apartment|degat des eaux|dégât des eaux|"
                  r"water (?:leak|damage)|fuite|plafond|ceiling|toiture|roof (?:leak|tile)|cambriol|burglar|"
                  r"incendie (?:de la|du) (?:maison|cuisine|salon)|kitchen fire|inondation|flood(?:ed)? (?:house|basement)",
    "responsabilite_civile": r"tiers bless|voisin|neighbou?r|third.?party (?:injur|propert)|liability|"
                             r"responsabilit[eé] civile|chute d.un client|slip and fall",
    "sante": r"hopital|hôpital|hospital|medecin|médecin|doctor|maladie|illness|ordonnance|prescription|"
             r"chirurgie|surgery|soins|medical|médical|pharmacie|pharmacy",
}
# Incident types from the structured form that only exist for vehicles.
AUTO_TYPES = {"collision", "mechanical_failure", "breakdown", "theft", "vandalism", "glass", "wear", "fire"}
ZS_DIR = Path(os.environ.get("VERICLAIM_ZEROSHOT_DIR", ROOT / "models" / "zeroshot"))


@lru_cache(maxsize=1)  # loading the NLI model is the slow part: do it once per process
def _zs():
    if os.environ.get("VERICLAIM_ZEROSHOT", "on").lower() == "off" or not (ZS_DIR / "config.json").exists():
        return None
    try:
        from transformers import pipeline
        return pipeline("zero-shot-classification", model=str(ZS_DIR), device=-1)
    except Exception:  # noqa: BLE001 - optional backend
        return None


def keyword_scores(text: str) -> dict[str, int]:
    t = text.lower()
    return {d: len(re.findall(p, t)) for d, p in KEYWORDS.items()}


def classify(description: str, incident_type: str = "") -> dict:
    text = f"{incident_type.replace('_', ' ')}. {description}".strip()
    zs = _zs()
    if zs is not None:
        r = zs(text, list(DOMAINS.values()), hypothesis_template="Ce sinistre concerne {}.", multi_label=False)
        back = {v: k for k, v in DOMAINS.items()}
        scores = {back[l]: round(float(s), 3) for l, s in zip(r["labels"], r["scores"])}
        dom = max(scores, key=scores.get)
        if incident_type in AUTO_TYPES and dom != "auto" and scores[dom] < 0.6:
            dom = "auto"  # weak NLI signal never overrides a structured auto incident type
        return {"domain": dom, "scores": scores, "confidence": scores[dom], "method": "zero-shot-nli"}
    # Keyword fallback: another domain wins only if it has strictly more hits than auto.
    # Ties go to auto because the form itself is an auto form; a wrong "auto" is still caught
    # later by the arbiter (unknown policy coverage), while a wrong "other" blocks a real claim.
    kw = keyword_scores(text)
    other = max((d for d in kw if d != "auto"), key=kw.get)
    if kw[other] > 0 and kw[other] > kw["auto"]:
        dom, conf = other, round(min(0.55 + 0.1 * (kw[other] - kw["auto"]), 0.9), 2)
    else:
        dom, conf = "auto", (0.9 if kw["auto"] or incident_type in AUTO_TYPES else 0.6)
    return {"domain": dom, "scores": kw, "confidence": conf, "method": "keywords"}


def status() -> str:
    return "zero-shot-nli" if _zs() is not None else "keywords"
