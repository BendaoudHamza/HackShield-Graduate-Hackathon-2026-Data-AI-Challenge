"""Normalized claim models shared by both official claim input formats."""

from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from vericlaim.schemas.evidence import NonEmptyStr, UnitScore, _reject_bool_and_non_numbers

ErrorCode = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]

AttachmentType = Literal["image", "pdf", "audio", "document", "unknown"]

DamageSeverity = Literal["none", "minor", "moderate", "severe", "unknown"]


class IngestionError(Exception):
    """Explicit, observable ingestion failure carrying an architecture error code."""

    def __init__(
        self,
        error_code: ErrorCode,
        message: str,
        source_ref: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.error_code: ErrorCode = error_code
        self.message = message
        self.source_ref = source_ref
        self.details: dict[str, Any] = details or {}
        super().__init__(str(self))

    def __str__(self) -> str:
        text = f"[{self.error_code}] {self.message}"
        if self.source_ref:
            text += f" ({self.source_ref})"
        return text


NonNegativeAmount = Annotated[
    float,
    BeforeValidator(_reject_bool_and_non_numbers),
    Field(ge=0.0, allow_inf_nan=False),
]

PositiveAmount = Annotated[
    float,
    BeforeValidator(_reject_bool_and_non_numbers),
    Field(gt=0.0, allow_inf_nan=False),
]


def _non_empty_str_list(values: list[str]) -> list[str]:
    if not values:
        raise ValueError("List must not be empty.")
    cleaned = [v.strip() for v in values]
    if any(not v for v in cleaned):
        raise ValueError("List items must not be empty.")
    return cleaned


class AttachmentRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attachment_type: AttachmentType
    original_path: NonEmptyStr
    resolved_path: Path
    exists: bool
    filename: NonEmptyStr


class PolicyInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: NonEmptyStr
    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverages: Annotated[list[str], AfterValidator(_non_empty_str_list)]
    deductible_eur: NonNegativeAmount
    source_ref: NonEmptyStr

    @model_validator(mode="after")
    def validate_effective_window(self):
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_from > self.effective_to
        ):
            raise ValueError("effective_from must not be after effective_to.")
        return self


class IncidentInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_date: date
    incident_type: str | None = None
    location: str | None = None
    description: NonEmptyStr


class NormalizedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    domain: Literal["auto"] = "auto"
    declared_at: datetime | None = None
    reported_by: str | None = None
    incident: IncidentInfo
    declared_amount_eur: NonNegativeAmount
    declared_amount_source_ref: NonEmptyStr
    source_format: Literal["sample_claim", "synthetic_dataset"]
    source_file: NonEmptyStr
    policy: PolicyInfo
    attachments: list[AttachmentRef] = Field(default_factory=list)

    @property
    def missing_attachments(self) -> list[AttachmentRef]:
        return [a for a in self.attachments if not a.exists]

    @property
    def repair_estimate_attachments(self) -> list[AttachmentRef]:
        return [a for a in self.attachments if a.attachment_type == "pdf"]

    @property
    def image_attachments(self) -> list[AttachmentRef]:
        return [a for a in self.attachments if a.attachment_type == "image"]


class ImageAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ref: NonEmptyStr
    image_format: Literal["svg", "raster"] = "svg"
    zone: NonEmptyStr
    damage_detected: bool | None
    severity: DamageSeverity
    confidence: UnitScore
    summary: NonEmptyStr
    visual_cues: list[str] = Field(default_factory=list)


class RepairEstimateData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ref: NonEmptyStr
    reference: NonEmptyStr
    vehicle_model: str | None = None
    damaged_zone: NonEmptyStr
    amount_eur: PositiveAmount
    estimate_date: date
