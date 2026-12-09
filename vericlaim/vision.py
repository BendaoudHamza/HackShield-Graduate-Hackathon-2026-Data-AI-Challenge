"""Point d'extension du modele de vision (entraine/evalue sur VehiDE en phase 4).

Le prototype fonctionne sans modele : les images SVG synthetiques du depot sont
analysees via leurs metadonnees, et une photo sans modele configure produit une
preuve a faible confiance (donc une revue humaine plutot qu'une conclusion inventee).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class DamagePrediction:
    damaged: bool
    severity: str  # none | minor | moderate | severe
    zones: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)  # classes VehiDE detectees
    confidence: float = 0.0
    model_name: str = "unknown"


class DamageModel(Protocol):
    name: str

    def predict(self, image_path: str) -> DamagePrediction: ...


_MODEL: DamageModel | None = None
_LOADED = False


def get_damage_model() -> DamageModel | None:
    """Charge paresseusement le modele designe par VERICLAIM_VISION_MODEL, sinon None."""
    global _MODEL, _LOADED
    if _LOADED:
        return _MODEL
    _LOADED = True
    path = os.getenv("VERICLAIM_VISION_MODEL")
    if not path:
        return None
    try:  # implementation fournie en phase 4
        from .vision_vehide import load_model

        _MODEL = load_model(path)
    except Exception:
        _MODEL = None
    return _MODEL


def set_damage_model(model: DamageModel | None) -> None:
    """Injection pour les tests."""
    global _MODEL, _LOADED
    _MODEL, _LOADED = model, True
