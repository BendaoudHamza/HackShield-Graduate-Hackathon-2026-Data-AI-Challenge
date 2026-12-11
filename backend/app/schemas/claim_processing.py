"""Result of the complete claim workflow."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

from app.schemas.arbitration import ArbitrationResult
from app.schemas.classification import SemanticCategory
from app.schemas.consistency_audit import Consistency, ConsistencyAuditResult
from app.schemas.contract_reasoning import ContractReasoningResult
from app.schemas.evidence import Evidence
from app.schemas.fraud_analysis import FraudAnalysisResult
from app.schemas.output_letter import OutputLetter

ProcessingStatus = Literal["success", "partial", "failed"]
ItemStatus = Literal["success", "partial", "failed", "skipped"]


class ProcessingError(BaseModel):
    stage: str
    code: str
    message: str
    source_ref: str | None = None
    recoverable: bool


class AttachmentProcessingResult(BaseModel):
    source_ref: str | None
    technical_format: str | None = None
    category: SemanticCategory | None = None
    classification_method: Literal["gemini", "local"] | None = None
    routing: Literal["document", "vision", "review", "skipped"] = "review"
    status: ItemStatus
    evidence_ids: list[str] = Field(default_factory=list)
    detection_count: int | None = Field(default=None, ge=0)


class AgentProcessingResult(BaseModel):
    agent: str
    source_ref: str | None = None
    status: ItemStatus
    evidence_ids: list[str] = Field(default_factory=list)


class EvidenceStoreFraud(BaseModel):
    score: FiniteFloat | None = Field(ge=0, le=1)
    signals: list[str]


class EvidenceStoreResponse(BaseModel):
    claim_id: str
    domain: Literal["auto"]
    evidences: list[Evidence]
    fraud: EvidenceStoreFraud
    consistency: Consistency


class ClaimProcessingResponse(BaseModel):
    claim_id: str | None = None
    status: ProcessingStatus
    evidence: list[Evidence] = Field(default_factory=list)
    attachments: list[AttachmentProcessingResult] = Field(default_factory=list)
    agents: list[AgentProcessingResult] = Field(default_factory=list)
    contract_reasoning: ContractReasoningResult | None = None
    consistency: ConsistencyAuditResult | None = None
    fraud: FraudAnalysisResult | None = None
    evidence_store: EvidenceStoreResponse | None = None
    decision: ArbitrationResult | None = None
    letter: OutputLetter | None = None
    errors: list[ProcessingError] = Field(default_factory=list)
    processing_ms: FiniteFloat = Field(default=0, ge=0)
    created_at: datetime
