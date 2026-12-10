from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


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


class Evidence(BaseModel):
    evidence_id: str = Field(
        pattern=r"^ev-[a-z0-9-]+$"
    )

    source_type: EvidenceSource
    source_ref: str = ""
    claim: str

    confidence: float = Field(
        ge=0.0,
        le=1.0,
    )

    attributes: dict[str, Any] = Field(
        default_factory=dict
    )


class FraudAssessment(BaseModel):
    score: float = Field(
        ge=0.0,
        le=1.0,
    )

    signals: list[str]


class ConsistencyReport(BaseModel):
    status: ConsistencyStatus
    issues: list[str]


class EvidenceStore(BaseModel):
    claim_id: str

    domain: Literal["auto"]

    evidences: list[Evidence]

    fraud: FraudAssessment

    consistency: ConsistencyReport

    @model_validator(mode="after")
    def validate_unique_evidence_ids(self):
        evidence_ids = [
            evidence.evidence_id
            for evidence in self.evidences
        ]

        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError(
                "Evidence IDs must be unique."
            )

        return self