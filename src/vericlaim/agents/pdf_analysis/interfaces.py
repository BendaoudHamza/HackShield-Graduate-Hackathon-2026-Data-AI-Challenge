"""Interfaces abstraites pour les backends d'extraction PDF et OCR (propriété Salim)."""

from pathlib import Path
from typing import Protocol

from vericlaim.schemas.multimodal_contracts import PDFAnalysisOutput, PDFPageReference


class OCRBackend(Protocol):
    """Contrat interchangeable d'un moteur OCR pour PDF scannés."""

    ocr_name: str
    ocr_version: str

    def extract_text(self, pdf_path: Path) -> tuple[str, list[PDFPageReference], float]:
        """Retourne (texte_ocr, references_pages, confiance) pour un PDF scanné."""
        ...


class PDFAnalysisBackend(Protocol):
    """Contrat d'un backend d'intelligence documentaire (PDF / devis texte)."""

    parser_name: str
    parser_version: str

    def supports_extension(self, extension: str) -> bool:
        """Retourne True si l'extension (.pdf, .txt, ...) est prise en charge."""
        ...

    def analyze(
        self,
        document_path: Path,
        *,
        source_ref: str,
        ocr_backend: OCRBackend | None = None,
    ) -> PDFAnalysisOutput:
        """Extrait champs, tableaux et provenance sans prendre de décision métier."""
        ...
