"""Configuration locale et ré-exports des contrats documentaires (propriété Salim)."""

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.schemas.multimodal_contracts import (
    PDFAnalysisOutput,
    PDFDocumentType,
    PDFExtractedField,
    PDFExtractionStatus,
    PDFPageReference,
    PDFTable,
)


class PDFAnalysisConfig(BaseModel):
    """Paramètres d'exécution du PDFAnalysisAgent."""

    model_config = ConfigDict(extra="forbid")

    enable_ocr_fallback: bool = True
    min_text_chars_for_native_pdf: int = Field(default=20, ge=1)


__all__ = [
    "PDFAnalysisConfig",
    "PDFAnalysisOutput",
    "PDFDocumentType",
    "PDFExtractedField",
    "PDFExtractionStatus",
    "PDFPageReference",
    "PDFTable",
]
