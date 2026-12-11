from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ClaimEvidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    claim: str
    confidence: float = Field(ge=0, le=1)
    source_ref: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class ClaimEvidenceInput(BaseModel):
    claim_id: str = Field(min_length=1)
    domain: Literal["auto"]
    evidences: list[ClaimEvidence]

    @model_validator(mode="after")
    def validate_unique_evidence_ids(self) -> "ClaimEvidenceInput":
        if len({item.evidence_id for item in self.evidences}) != len(self.evidences):
            raise ValueError("Evidence identifiers must be unique within a claim")
        return self
