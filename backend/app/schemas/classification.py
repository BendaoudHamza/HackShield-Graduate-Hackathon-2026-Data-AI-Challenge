from dataclasses import dataclass
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator


class SemanticCategory(str, Enum):
    """Business content classes used to route prepared claim attachments."""

    VEHICLE_PHOTO = "VEHICLE_PHOTO"
    REPAIR_ESTIMATE = "REPAIR_ESTIMATE"
    INVOICE = "INVOICE"
    INSURANCE_CONTRACT = "INSURANCE_CONTRACT"
    ACCIDENT_REPORT = "ACCIDENT_REPORT"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class SemanticClassification(BaseModel):
    """Gemini's structured semantic label; confidence is model-reported only."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: SemanticCategory
    confidence: FiniteFloat = Field(ge=0, le=1)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("confidence", mode="before")
    @classmethod
    def confidence_must_be_numeric(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("confidence must be a JSON number")
        return value


@dataclass(frozen=True)
class ClassificationResult:
    """Application result associated with the trusted prepared source reference."""

    source_ref: str
    status: Literal["success", "failed"]
    category: SemanticCategory | None = None
    confidence: float | None = None
    reason: str | None = None
    error_code: str | None = None
    error_message: str | None = None
