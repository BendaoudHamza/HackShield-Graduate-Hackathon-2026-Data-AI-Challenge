from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)


EvidenceSource = Literal[
    "form",
    "image",
    "pdf",
    "audio",
    "contract",
]

ConsistencyStatus = Literal[
    "consistent",
    "ambiguous",
    "inconsistent",
]


def _non_empty_str(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Value must not be empty.")
    return stripped


def _reject_bool_and_non_numbers(value: Any) -> Any:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Value must be a JSON number (int or float), not a bool or string.")
    return value


NonEmptyStr = Annotated[str, AfterValidator(_non_empty_str)]

UnitScore = Annotated[
    float,
    BeforeValidator(_reject_bool_and_non_numbers),
    Field(ge=0.0, le=1.0, allow_inf_nan=False),
]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: EvidenceSource
    source_ref: str = ""
    claim: NonEmptyStr
    confidence: UnitScore
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: UnitScore
    signals: list[str]


class ConsistencyReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ConsistencyStatus
    issues: list[str]


class EvidenceStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    domain: Literal["auto"]
    evidences: list[Evidence]
    fraud: FraudAssessment
    consistency: ConsistencyReport

    @model_validator(mode="after")
    def validate_unique_evidence_ids(self):
        evidence_ids = [evidence.evidence_id for evidence in self.evidences]

        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("Evidence IDs must be unique.")

        return self
