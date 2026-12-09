"""Normalisation des zones de dommage pour le recoupement inter-documents.

Les formulations diffèrent selon la source (« aile avant gauche » dans un
devis, « flanc gauche » via l'analyse d'image) : chaque zone est projetée
dans un ensemble de facettes canoniques {front, rear, left, right, roof,
glass, wheel}. Le recoupement exige un chevauchement de facettes, pas une
égalité de chaînes — sinon chaque synonyme deviendrait une « contradiction ».
"""
from __future__ import annotations

from typing import Any

FACET_KEYWORDS: dict[str, tuple[str, ...]] = {
    "front": ("avant", "front", "pare-choc", "pare choc", "bouclier", "capot", "nez"),
    "rear": ("arriere", "arrière", "rear", "coffre", "posterieur", "postérieur"),
    "left": ("gauche", "left", "conducteur-fr", "cote conducteur"),
    "right": ("droite", "right", "passager"),
    "roof": ("toit", "roof", "pavillon"),
    "glass": ("vitre", "pare-brise", "pare brise", "glass", "windshield"),
    "wheel": ("pneu", "roue", "jante", "wheel", "tire"),
    "side": ("flanc", "portiere", "portière", "aile", "door", "fender", "wing", "panneau"),
}


def canonical_zone(value: Any) -> set[str]:
    """Projette une formulation libre en facettes canoniques."""
    text = str(value or "").lower()
    facets: set[str] = set()
    for facet, keywords in FACET_KEYWORDS.items():
        if any(k in text for k in keywords):
            facets.add(facet)
    return facets


def zones_overlap(declared: set[str], observed: set[str]) -> bool:
    """Chevauchement strict de facettes (au moins une commune)."""
    return bool(declared & observed)


def describe_zones(zones: set[str]) -> str:
    return ", ".join(sorted(zones)) or "aucune"
