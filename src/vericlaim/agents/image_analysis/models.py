"""Configuration locale et ré-exports des contrats image (propriété Salim)."""

from pydantic import BaseModel, ConfigDict

from vericlaim.schemas.evidence import UnitScore
from vericlaim.schemas.multimodal_contracts import (
    BoundingBox,
    ImageAnalysisOutput,
    ImageAnalysisStatus,
)


class ImageAnalysisConfig(BaseModel):
    """Paramètres d'exécution de l'ImageAnalysisAgent."""

    model_config = ConfigDict(extra="forbid")

    low_confidence_threshold: UnitScore = 0.5
    allow_svg_fixtures: bool = True


__all__ = [
    "BoundingBox",
    "ImageAnalysisConfig",
    "ImageAnalysisOutput",
    "ImageAnalysisStatus",
]
