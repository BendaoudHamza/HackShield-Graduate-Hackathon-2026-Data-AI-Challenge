from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.claim_evidence import ClaimEvidenceInput

ContractReasoningInput = ClaimEvidenceInput


class Policy(BaseModel):
    policy_id: str = Field(min_length=1)
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: Decimal = Field(ge=0, decimal_places=2)

    @model_validator(mode="after")
    def validate_effective_period(self) -> "Policy":
        if self.effective_from > self.effective_to:
            raise ValueError("Policy effective dates are out of order")
        return self


class ClauseCitation(BaseModel):
    clause_id: str
    source_ref: str
    quote: str
    evidence_ids: list[str]


class ContractReasoningResult(BaseModel):
    claim_id: str
    coverage_decision: Literal["covered", "not_covered", "undetermined"]
    reason: str
    explanation: str
    explanation_source: Literal["local", "groq"] = "local"
    policy_id: str | None = None
    eligible_amount_eur: Decimal | None = None
    citations: list[ClauseCitation] = Field(default_factory=list)
