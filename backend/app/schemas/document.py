"""Structured contracts for document extraction and its application metadata."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

from app.schemas.classification import SemanticCategory
from app.schemas.evidence import Evidence

ExtractionMethod = Literal["deterministic", "gemini", "hybrid"]
ExtractionStatus = Literal["success", "partial", "failed"]
GroundingStatus = Literal["verified", "model_reported"]
DocumentFieldName = Literal[
    "document_reference",
    "document_date",
    "total_amount",
    "currency",
    "amount_semantics",
    "supplier",
    "vehicle_information",
]


class FieldSource(BaseModel):
    """Excerpt and optional PDF page supporting one extracted business field."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    field: DocumentFieldName
    excerpt: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)


class RepairOperation(BaseModel):
    """One explicitly stated repair or billed operation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    description: str = Field(min_length=1)
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    source_excerpt: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)

    @field_validator("amount", mode="before")
    @classmethod
    def amount_must_be_finite_decimal(cls, value: object) -> object:
        return _finite_decimal(value, "operation amount")

    @field_validator("currency")
    @classmethod
    def currency_must_be_iso_code(cls, value: str | None) -> str | None:
        return _currency_code(value)


class DocumentFields(BaseModel):
    """Document facts returned by deterministic or Gemini extraction."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    document_reference: str | None = Field(default=None, min_length=1)
    document_date: date | None = None
    total_amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    amount_semantics: Literal["including_tax", "excluding_tax", "unspecified"] | None = None
    supplier: str | None = Field(default=None, min_length=1)
    vehicle_information: str | None = Field(default=None, min_length=1)
    operations: list[RepairOperation] = Field(default_factory=list)
    field_sources: list[FieldSource] = Field(default_factory=list)
    ambiguities: list[DocumentFieldName] = Field(default_factory=list)

    @field_validator("total_amount", mode="before")
    @classmethod
    def total_must_be_finite_decimal(cls, value: object) -> object:
        return _finite_decimal(value, "total amount")

    @field_validator("currency")
    @classmethod
    def currency_must_be_iso_code(cls, value: str | None) -> str | None:
        return _currency_code(value)

    @field_validator("ambiguities")
    @classmethod
    def ambiguities_must_be_unique(cls, values: list[DocumentFieldName]) -> list[DocumentFieldName]:
        if len(set(values)) != len(values):
            raise ValueError("ambiguous fields must not be repeated")
        return values

    @model_validator(mode="after")
    def require_source_for_each_extracted_field(self) -> "DocumentFields":
        supplied_sources = [source.field for source in self.field_sources]
        if len(set(supplied_sources)) != len(supplied_sources):
            raise ValueError("each field may have at most one supporting source excerpt")
        extracted_fields = (
            "document_reference",
            "document_date",
            "total_amount",
            "currency",
            "amount_semantics",
            "supplier",
            "vehicle_information",
        )
        missing_sources = [
            name for name in extracted_fields if getattr(self, name) is not None and name not in supplied_sources
        ]
        if missing_sources:
            raise ValueError(f"extracted fields require source excerpts: {', '.join(missing_sources)}")
        return self


class DocumentProcessingError(BaseModel):
    """Sanitized error attributed to one document processing stage."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    stage: str = Field(min_length=1)
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ProviderUsage(BaseModel):
    """Provider-reported token usage, when the client makes it available."""

    model_config = ConfigDict(extra="forbid")

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    thinking_tokens: int | None = Field(default=None, ge=0)


class DocumentExtractionResult(BaseModel):
    """Extracted fields and trusted application-owned processing metadata."""

    model_config = ConfigDict(extra="forbid")

    source_ref: str
    source_type: Literal["pdf", "image"]
    original_format: str
    category: SemanticCategory
    fields: DocumentFields
    status: ExtractionStatus
    method: ExtractionMethod
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    grounding: dict[str, GroundingStatus] = Field(default_factory=dict)
    errors: list[DocumentProcessingError] = Field(default_factory=list)
    latency_ms: FiniteFloat = Field(ge=0)
    timings_ms: dict[str, FiniteFloat] = Field(default_factory=dict)
    gemini_fallback_used: bool
    model: str | None = None
    provider_usage: ProviderUsage | None = None
    evidence: list[Evidence] = Field(default_factory=list)


def _finite_decimal(value: object, label: str) -> object:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite non-negative number")
    try:
        decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{label} must be a finite non-negative number") from None
    if not decimal_value.is_finite():
        raise ValueError(f"{label} must be finite")
    return decimal_value


def _currency_code(value: str | None) -> str | None:
    if value is not None and (len(value) != 3 or not value.isascii() or not value.isalpha() or value != value.upper()):
        raise ValueError("currency must be a three-letter uppercase currency code")
    return value
