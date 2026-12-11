from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.consistency_audit import AuditIssue, Consistency, ConsistencyAuditResult
from app.schemas.contract_reasoning import ContractReasoningResult
from app.schemas.fraud_analysis import FraudAnalysisResult, FraudSignal

Decision = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]


class ArbitrationFraud(BaseModel):
    score: float | None = Field(ge=0, le=1)
    signals: list[str]
    risk_level: Literal["low", "moderate", "high", "unknown"]
    signal_details: list[FraudSignal]


class ArbitrationConsistency(Consistency):
    issue_details: list[AuditIssue]
    requires_review: bool


class ArbitrationEvidenceStore(ClaimEvidenceInput):
    """Validated structured handoff. No attachments or file arguments."""

    model_config = ConfigDict(extra="forbid")

    contract_reasoning: ContractReasoningResult
    fraud: ArbitrationFraud
    consistency: ArbitrationConsistency

    @model_validator(mode="after")
    def check_claim_id(self) -> Self:
        if self.claim_id != self.contract_reasoning.claim_id:
            raise ValueError("The contract result belongs to a different claim")
        return self

    @classmethod
    def from_steps(
        cls, evidence: ClaimEvidenceInput, contract: ContractReasoningResult,
        fraud: FraudAnalysisResult, audit: ConsistencyAuditResult,
    ) -> Self:
        if not evidence.claim_id == contract.claim_id == fraud.claim_id == audit.claim_id:
            raise ValueError("All agent results must belong to the same claim")
        return cls(
            claim_id=evidence.claim_id,
            domain=evidence.domain,
            evidences=evidence.evidences,
            contract_reasoning=contract,
            fraud=ArbitrationFraud(
                score=fraud.score,
                signals=[item.explanation for item in fraud.signals],
                risk_level=fraud.risk_level,
                signal_details=fraud.signals,
            ),
            consistency=ArbitrationConsistency(
                status=audit.consistency.status,
                issues=audit.consistency.issues,
                issue_details=audit.issue_details,
                requires_review=audit.requires_review,
            ),
        )


class ArbitrationResult(BaseModel):
    claim_id: str
    decision: Decision
    route: Route
    fraud_score: float | None
    fraud_signals: list[str]
    eligible_amount_eur: Decimal | None
    citations: list[str]
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    llm_status: Literal["disabled", "skipped", "accepted", "unavailable", "rejected"]
