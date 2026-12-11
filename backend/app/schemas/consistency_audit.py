from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.contract_reasoning import ContractReasoningResult
from app.schemas.fraud_analysis import FraudAnalysisResult


class ConsistencyAuditInput(BaseModel):
    evidence_store: ClaimEvidenceInput
    contract_reasoning: ContractReasoningResult
    fraud_analysis: FraudAnalysisResult

    @model_validator(mode="after")
    def validate_claim_ids(self) -> "ConsistencyAuditInput":
        claim_id = self.evidence_store.claim_id
        if claim_id != self.contract_reasoning.claim_id or claim_id != self.fraud_analysis.claim_id:
            raise ValueError("The evidence and agent results must belong to the same claim")
        return self


class AuditIssue(BaseModel):
    code: str
    severity: Literal["ambiguity", "contradiction"]
    description: str
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_quotes: dict[str, str] = Field(default_factory=dict)
    source: Literal["rule", "fraud_agent", "groq"] = "rule"


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]


class ConsistencyAuditResult(BaseModel):
    claim_id: str
    consistency: Consistency
    issue_details: list[AuditIssue]
    requires_review: bool
    llm_status: Literal["disabled", "skipped", "unavailable", "rejected", "applied"]
