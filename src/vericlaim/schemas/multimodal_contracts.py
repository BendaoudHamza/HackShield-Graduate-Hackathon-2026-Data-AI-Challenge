"""Contrats Pydantic partagés et gelés pour les sorties multimodales (Salim <-> Yassir)."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.schemas.claim import DamageSeverity
from vericlaim.schemas.evidence import NonEmptyStr, UnitScore

ImageAnalysisStatus = Literal[
    "analyzed",
    "no_damage_detected",
    "uncertain",
    "unsupported",
    "failed",
]

PDFDocumentType = Literal[
    "repair_estimate",
    "invoice",
    "police_report",
    "claim_declaration",
    "insurance_policy",
    "other",
    "unknown",
]

PDFExtractionStatus = Literal[
    "extracted",
    "partial",
    "scanned_ocr_required",
    "ocr_extracted",
    "empty",
    "unsupported",
    "failed",
]


class BoundingBox(BaseModel):
    """Boîte englobante normalisée ou en pixels produite par un modèle de vision."""

    model_config = ConfigDict(extra="forbid")

    x_min: float = Field(ge=0.0, allow_inf_nan=False)
    y_min: float = Field(ge=0.0, allow_inf_nan=False)
    x_max: float = Field(ge=0.0, allow_inf_nan=False)
    y_max: float = Field(ge=0.0, allow_inf_nan=False)
    label: NonEmptyStr
    confidence: UnitScore

    @model_validator(mode="after")
    def _validate_coordinates(self) -> "BoundingBox":
        if self.x_min > self.x_max or self.y_min > self.y_max:
            raise ValueError("Coordonnées BoundingBox invalides : min doit être <= max.")
        return self


class ImageAnalysisOutput(BaseModel):
    """Contrat structuré produit par ImageAnalysisAgent avant adaptation dans EvidenceStore."""

    model_config = ConfigDict(extra="forbid")

    source_ref: NonEmptyStr
    source_type: Literal["image"] = "image"
    detected_damage: bool | None = None
    damage_type: str | None = None
    vehicle_zone: NonEmptyStr = "zone non identifiee"
    severity: DamageSeverity = "unknown"
    confidence: UnitScore
    bounding_boxes: list[BoundingBox] = Field(default_factory=list)
    status: ImageAnalysisStatus
    is_synthetic_fixture: bool = False
    model_name: NonEmptyStr
    model_version: NonEmptyStr
    summary: NonEmptyStr
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    extraction_metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_status_coherence(self) -> "ImageAnalysisOutput":
        if self.status == "no_damage_detected" and self.detected_damage is not False:
            raise ValueError("status='no_damage_detected' exige detected_damage=False.")
        if self.status == "analyzed" and self.detected_damage is not True:
            raise ValueError("status='analyzed' exige detected_damage=True.")
        if self.status in ("unsupported", "failed"):
            if self.detected_damage is not None:
                raise ValueError(f"status={self.status!r} exige detected_damage=None.")
            if self.bounding_boxes:
                raise ValueError(f"status={self.status!r} exige bounding_boxes=[].")
        return self


class PDFPageReference(BaseModel):
    """Référence de provenance par numéro de page dans un document."""

    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    section: str | None = None
    source_ref: NonEmptyStr


class PDFTable(BaseModel):
    """Tableau structuré extrait d'une page de document."""

    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    caption: str | None = None


class PDFExtractedField(BaseModel):
    """Champ extrait d'un document avec niveau de confiance et provenance exacte."""

    model_config = ConfigDict(extra="forbid")

    field_name: NonEmptyStr
    value: str | int | float | bool
    confidence: UnitScore
    page_number: int | None = Field(default=None, ge=1)
    source_ref: NonEmptyStr
    raw_text: str | None = None


class PDFAnalysisOutput(BaseModel):
    """Contrat structuré produit par PDFAnalysisAgent avant adaptation dans EvidenceStore."""

    model_config = ConfigDict(extra="forbid")

    source_ref: NonEmptyStr
    document_type: PDFDocumentType = "unknown"
    extracted_fields: list[PDFExtractedField] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    tables: list[PDFTable] = Field(default_factory=list)
    page_references: list[PDFPageReference] = Field(default_factory=list)
    is_scanned: bool = False
    ocr_applied: bool = False
    confidence: UnitScore
    status: PDFExtractionStatus
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    parser_name: NonEmptyStr
    parser_version: NonEmptyStr
    extraction_metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_status_coherence(self) -> "PDFAnalysisOutput":
        if self.status in ("failed", "unsupported", "empty") and self.extracted_fields:
            raise ValueError(f"status={self.status!r} exige extracted_fields=[].")
        return self
