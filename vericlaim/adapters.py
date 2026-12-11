"""Adaptateur de formats de dossier.

Le kit fournit deux formats :
- data/synthetic-dataset/claims.json : format "plat" (policy_id, incident.type, estimated_amount_eur,
  attachments = liste de chemins) - format natif de VeriClaim ;
- data/sample-claim/claim.json : police integree au dossier, montant dans incident, pieces sous forme
  d'objets {type, path}, pas de type de sinistre ni de dates de police.

`normalize_claim` convertit le second format vers le premier SANS rien inventer :
- le type de sinistre est deduit de la description (mots-cles) et marque `type_inferred` ;
- les dates de police absentes restent absentes (la periode sera "non verifiable") ;
- la police integree est renvoyee pour etre ajoutee aux polices connues.
"""
from __future__ import annotations

import re

COVERAGE_ALIASES = {
    "dommages collision": "collision_damage", "collision": "collision_damage", "collision_damage": "collision_damage",
    "vol": "theft", "theft": "theft",
    "bris de glace": "glass", "glass": "glass",
    "responsabilite civile": "third_party_liability", "third_party_liability": "third_party_liability",
}
TYPE_KEYWORDS = [  # ordre = priorite
    ("mechanical_failure", ["panne", "moteur", "engine", "mechanical", "sans collision", "without a collision"]),
    ("theft", ["vol ", "vole", "volee", "theft", "stolen"]),
    ("glass", ["pare-brise", "vitre", "bris de glace", "windshield", "glass"]),
    ("collision", ["choc", "collision", "impact", "accroch", "heurt", "percut", "manoeuvre", "stationnement"]),
]


def infer_incident_type(description: str) -> str | None:
    t = f" {description.lower()} "
    for typ, words in TYPE_KEYWORDS:
        if any(w in t for w in words):
            return typ
    return None


def _coverage_list(value) -> list[str]:
    items = value if isinstance(value, list) else re.split(r"[,;]", str(value or ""))
    out = []
    for it in items:
        key = str(it).strip().lower()
        if key:
            out.append(COVERAGE_ALIASES.get(key, key.replace(" ", "_")))
    return out


def normalize_claim(raw: dict) -> tuple[dict, list[dict]]:
    """Renvoie (dossier au format natif, polices supplementaires). Dossier natif : renvoye tel quel."""
    if not isinstance(raw, dict) or not isinstance(raw.get("policy"), dict):
        return raw, []
    pol = raw["policy"]
    inc = dict(raw.get("incident") or {})
    claim = {
        "claim_id": raw.get("claim_id"),
        "policy_id": pol.get("policy_id"),
        "incident": {
            "date": inc.get("date"),
            "type": inc.get("type") or infer_incident_type(inc.get("description", "")) or "unknown",
            "description": inc.get("description", ""),
            "type_inferred": not inc.get("type"),
        },
        "estimated_amount_eur": raw.get("estimated_amount_eur", inc.get("estimated_amount_eur")),
        "attachments": [a.get("path") if isinstance(a, dict) else a for a in raw.get("attachments", [])],
        "reported_by": raw.get("reported_by", "policyholder"),
    }
    policy = {
        "policy_id": pol.get("policy_id"),
        "product": pol.get("product", "non precise"),
        "effective_from": pol.get("effective_from"),
        "effective_to": pol.get("effective_to"),
        "coverage": _coverage_list(pol.get("coverage")),
        "deductible_eur": pol.get("deductible_eur", 0),
    }
    return claim, [policy]
