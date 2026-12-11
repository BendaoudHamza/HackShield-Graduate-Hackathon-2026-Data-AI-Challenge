"""Strict immutable Pydantic v2 contracts for final decision assembly and routing (Milestone 3)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

from vericlaim.coverage.models import CoverageDecision, DeterminacyStatus, EvidenceId
from vericlaim.fraud.models import FraudAssessmentLevel, FraudRiskBand
from vericlaim.policy.models import (
    ClauseId,
    PolicyResolutionStatus,
    PolicyValidityStatus,
)
from vericlaim.schemas.claim import NonNegativeAmount
from vericlaim.schemas.evidence import NonEmptyStr

DecisionRoute = Literal["automatic", "human_review", "fraud_review"]
EvidenceAnalysisStatus = Literal[
    "analyzed",
    "partial",
    "failed",
    "not_analyzed_early_exit",
]
CoherenceSeverity = Literal["info", "warning", "critical"]


def _assert_unique(values: tuple[str, ...], *, label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate entries are not allowed in {label}: {values!r}")


class CoherenceCheckResult(BaseModel):
    """Result of one deterministic provenance or cross-component coherence check."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    check_id: NonEmptyStr
    passed: bool
    severity: CoherenceSeverity
    message: NonEmptyStr


class FinalDecision(BaseModel):
    """Immutable auditable decision produced by DecisionRouter (Stage S6)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    coverage_decision: CoverageDecision
    coverage_determinacy: DeterminacyStatus
    fraud_risk: FraudRiskBand
    fraud_assessment_level: FraudAssessmentLevel | None = None
    evidence_analysis_status: EvidenceAnalysisStatus
    final_route: DecisionRoute
    eligible_amount_eur: NonNegativeAmount | None = None
    deductible_eur: NonNegativeAmount | None = None
    policy_id: NonEmptyStr | None = None
    policy_source_revision: NonEmptyStr | None = None
    policy_catalogue_revision: NonEmptyStr | None = None
    policy_resolution_status: PolicyResolutionStatus | None = None
    policy_validity_status: PolicyValidityStatus | None = None
    coverage_clause_ids: tuple[ClauseId, ...] = ()
    fraud_clause_ids: tuple[ClauseId, ...] = ()
    all_clause_ids: tuple[ClauseId, ...] = ()
    evidence_ids: tuple[EvidenceId, ...] = ()
    fraud_signals: tuple[NonEmptyStr, ...] = ()
    coherence_checks: tuple[CoherenceCheckResult, ...] = ()
    coherence_passed: bool
    reason_codes: tuple[NonEmptyStr, ...] = ()
    limitations: tuple[NonEmptyStr, ...] = ()
    recommended_action: NonEmptyStr
    explanation: NonEmptyStr

    @model_validator(mode="after")
    def _validate_decision_invariants(self) -> "FinalDecision":
        _assert_unique(self.coverage_clause_ids, label="coverage_clause_ids")
        _assert_unique(self.fraud_clause_ids, label="fraud_clause_ids")
        _assert_unique(self.all_clause_ids, label="all_clause_ids")
        _assert_unique(self.evidence_ids, label="evidence_ids")
        _assert_unique(self.reason_codes, label="reason_codes")

        if self.eligible_amount_eur is not None and self.coverage_decision != "covered":
            raise ValueError(
                f"eligible_amount_eur is only permitted when coverage_decision='covered', "
                f"got {self.coverage_decision!r}."
            )

        if self.final_route == "automatic":
            if not self.coherence_passed:
                raise ValueError("final_route='automatic' requires coherence_passed=True.")
            if self.coverage_decision not in ("covered", "not_covered"):
                raise ValueError(
                    f"final_route='automatic' requires determinate covered/not_covered, "
                    f"got {self.coverage_decision!r}."
                )
            if self.coverage_determinacy != "determinate":
                raise ValueError("final_route='automatic' requires coverage_determinacy='determinate'.")
            if self.fraud_risk != "low":
                raise ValueError(
                    f"final_route='automatic' requires fraud_risk='low', got {self.fraud_risk!r}."
                )
            if self.policy_resolution_status != "resolved":
                raise ValueError("final_route='automatic' requires policy_resolution_status='resolved'.")
            if self.evidence_analysis_status == "failed":
                raise ValueError("final_route='automatic' is forbidden when evidence_analysis_status='failed'.")

        return self

    def to_evaluator_dict(self) -> dict[str, Any]:
        """Serialize into an evaluator-friendly dictionary aligned with RESULTS_EXPECTATIONS.md.

        Preserves exact verified fields without fabricating uncalibrated confidence or fraud scores.
        """
        return {
            "claim_id": self.claim_id,
            "decision": self.coverage_decision,
            "coverage_decision": self.coverage_decision,
            "route": self.final_route,
            "fraud_risk": self.fraud_risk,
            "fraud_signals": list(self.fraud_signals),
            "eligible_amount_eur": self.eligible_amount_eur,
            "citations": [*self.evidence_ids, *self.all_clause_ids],
            "needs_human_review": self.final_route != "automatic",
            "explanation": self.explanation,
        }
