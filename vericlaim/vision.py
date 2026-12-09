"""Point d'extension du modele de vision (entraine/evalue sur VehiDE en phase 4).

Le prototype fonctionne sans modele : les images SVG synthetiques du depot sont
analysees via leurs metadonnees, et une photo sans modele configure produit une
preuve a faible confiance (donc une revue humaine plutot qu'une conclusion inventee).
"""

from __future__ import annotations

import os
from pathlib import Path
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


DEFAULT_MODEL = Path(__file__).resolve().parent.parent / "models" / "vehide_head"
LOAD_ERROR: str | None = None  # raison observable si le modele n'a pas pu etre charge


def get_damage_model() -> DamageModel | None:
    """Charge paresseusement le modele de vision.

    Ordre : VERICLAIM_VISION=off -> aucun modele ; VERICLAIM_VISION_MODEL=<chemin> ;
    sinon models/vehide_head.* s'il existe. Sans torch/torchvision, retourne None
    (le pipeline renvoie alors les photos en revue humaine).
    """
    global _MODEL, _LOADED, LOAD_ERROR
    if _LOADED:
        return _MODEL
    _LOADED = True
    if os.getenv("VERICLAIM_VISION", "").lower() in ("off", "0", "false"):
        LOAD_ERROR = "desactive (VERICLAIM_VISION=off)"
        return None
    path = Path(os.getenv("VERICLAIM_VISION_MODEL") or DEFAULT_MODEL)
    if not path.with_suffix(".npz").exists():
        LOAD_ERROR = f"modele absent ({path.with_suffix('.npz').name})"
        return None
    try:
        from .vision_vehide import load_model

        _MODEL = load_model(path)
    except Exception as exc:  # torch absent, fichier corrompu...
        LOAD_ERROR = f"{exc.__class__.__name__}: {exc}"
        _MODEL = None
    return _MODEL


def set_damage_model(model: DamageModel | None) -> None:
    """Injection pour les tests."""
    global _MODEL, _LOADED
    _MODEL, _LOADED = model, True
