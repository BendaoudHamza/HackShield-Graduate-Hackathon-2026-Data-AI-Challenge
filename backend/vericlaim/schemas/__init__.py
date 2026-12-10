"""Pydantic models shared by all modules (claim, EvidenceStore, decisions, traces)."""

from vericlaim.schemas.agent import AgentOutput, ClassifiedFile, FileKind
from vericlaim.schemas.analysis import Contradiction, FraudSignal, Severity
from vericlaim.schemas.claim import (
    Attachment,
    Claim,
    Incident,
    Policy,
    RawSampleClaim,
    RawSyntheticClaim,
)
from vericlaim.schemas.common import (
    CLAUSE_ID_PATTERN,
    EVIDENCE_ID_PATTERN,
    AttachmentType,
    ClauseId,
    ConsistencyStatus,
    CoverageDecision,
    ErrorState,
    EvidenceId,
    FraudRisk,
    RawModel,
    Route,
    SourceType,
    StrictModel,
)
from vericlaim.schemas.contract import ContractViolationError, assert_conforms, contract_errors
from vericlaim.schemas.decision import Decision, ExpectedResult, Letter, Statement
from vericlaim.schemas.evidence import (
    ConsistencyAssessment,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)
from vericlaim.schemas.result import ClaimResult, ErrorRecord
from vericlaim.schemas.trace import ClaimTrace, LLMUsage, StepStatus, TraceStep

__all__ = [
    "CLAUSE_ID_PATTERN",
    "EVIDENCE_ID_PATTERN",
    "AgentOutput",
    "Attachment",
    "AttachmentType",
    "Claim",
    "ClaimResult",
    "ClaimTrace",
    "ClassifiedFile",
    "ClauseId",
    "ConsistencyAssessment",
    "ConsistencyStatus",
    "ContractViolationError",
    "Contradiction",
    "CoverageDecision",
    "Decision",
    "ErrorRecord",
    "ErrorState",
    "Evidence",
    "EvidenceId",
    "EvidenceStore",
    "ExpectedResult",
    "FileKind",
    "FraudAssessment",
    "FraudRisk",
    "FraudSignal",
    "Incident",
    "LLMUsage",
    "Letter",
    "Policy",
    "RawModel",
    "RawSampleClaim",
    "RawSyntheticClaim",
    "Route",
    "Severity",
    "SourceType",
    "Statement",
    "StepStatus",
    "StrictModel",
    "TraceStep",
    "assert_conforms",
    "contract_errors",
]
