"""Interfaces abstraites pour permettre le remplacement du modèle de vision (propriété Salim)."""

from pathlib import Path
from typing import Protocol

from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput


class ImageAnalysisBackend(Protocol):
    """Contrat d'un backend de vision par ordinateur ou d'analyse de fixture."""

    model_name: str
    model_version: str

    def supports_extension(self, extension: str) -> bool:
        """Retourne True si ce backend sait inférer sur cette extension (ex. '.jpg', '.svg')."""
        ...

    def analyze(self, image_path: Path, *, source_ref: str) -> ImageAnalysisOutput:
        """Analyse un fichier image et retourne un ImageAnalysisOutput structuré."""
        ...
