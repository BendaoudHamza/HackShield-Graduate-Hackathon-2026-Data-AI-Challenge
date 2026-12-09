"""Frozen Pydantic data contracts shared across all VeriClaim modules."""

from vericlaim.schemas.claim_input import (
    AttachmentRef,
    ClaimBundle,
    ErrorState,
    IncidentInfo,
    PolicyInfo,
)
from vericlaim.schemas.decision import (
    CitationValidationResult,
    CoverageDecision,
    DecisionOutput,
    FraudRiskLevel,
    HumanReviewRecord,
    PipelineResult,
    PolicyClause,
    RouteDecision,
    StageTelemetry,
)
from vericlaim.schemas.evidence_store import (
    ConsistencyAssessment,
    ConsistencyStatus,
    EvidenceItem,
    EvidenceStore,
    FraudAssessment,
    SourceType,
    validate_against_contract_schema,
)

__all__ = [
    "AttachmentRef",
    "CitationValidationResult",
    "ClaimBundle",
    "ConsistencyAssessment",
    "ConsistencyStatus",
    "CoverageDecision",
    "DecisionOutput",
    "ErrorState",
    "EvidenceItem",
    "EvidenceStore",
    "FraudAssessment",
    "FraudRiskLevel",
    "HumanReviewRecord",
    "IncidentInfo",
    "PipelineResult",
    "PolicyClause",
    "PolicyInfo",
    "RouteDecision",
    "SourceType",
    "StageTelemetry",
    "validate_against_contract_schema",
]
