"""Public exports for the deterministic VeriClaim CoverageEngine (Milestone 2)."""

from vericlaim.coverage.engine import CoverageEngine
from vericlaim.coverage.logic import (
    DEFAULT_MAX_UNKNOWN_PREDICATES,
    OutcomeInvarianceResult,
    TriBool,
    check_outcome_invariance,
    from_optional_bool,
    tri_and,
    tri_not,
    tri_or,
)
from vericlaim.coverage.models import (
    BlockingUnknown,
    CoverageAssessment,
    CoverageDecision,
    CoverageStage,
    CoverageValidationError,
    DeductibleComputation,
    DeterminacyStatus,
    EvaluatedRequirement,
    EvidenceId,
    FactBasis,
    RequirementStatus,
    RuleEvaluationStatus,
    RuleEvaluationTrace,
    RuleType,
    validate_assessment_provenance,
)
from vericlaim.coverage.sufficiency import evaluate_evidence_sufficiency

__all__ = [
    "BlockingUnknown",
    "CoverageAssessment",
    "CoverageDecision",
    "CoverageEngine",
    "CoverageStage",
    "CoverageValidationError",
    "DEFAULT_MAX_UNKNOWN_PREDICATES",
    "DeductibleComputation",
    "DeterminacyStatus",
    "EvaluatedRequirement",
    "EvidenceId",
    "FactBasis",
    "OutcomeInvarianceResult",
    "RequirementStatus",
    "RuleEvaluationStatus",
    "RuleEvaluationTrace",
    "RuleType",
    "TriBool",
    "check_outcome_invariance",
    "evaluate_evidence_sufficiency",
    "from_optional_bool",
    "tri_and",
    "tri_not",
    "tri_or",
    "validate_assessment_provenance",
]
