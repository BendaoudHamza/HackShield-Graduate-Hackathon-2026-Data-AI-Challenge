"""Strict immutable Pydantic v2 contracts for deterministic coverage evaluation."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.coverage.logic import TriBool
from vericlaim.policy.models import (
    ClauseId,
    EvidenceBlockingTarget,
    PolicyPackage,
    PolicyResolutionStatus,
    PolicyValidityStatus,
)
from vericlaim.schemas.claim import NonNegativeAmount
from vericlaim.schemas.evidence import EvidenceStore, NonEmptyStr

CoverageStage = Literal["preliminary", "final"]
CoverageDecision = Literal["covered", "not_covered", "undetermined"]
DeterminacyStatus = Literal["determinate", "indeterminate"]
FactBasis = Literal["declared", "validated"]

RuleType = Literal[
    "policy_validity",
    "coverage_grant",
    "exclusion",
    "endorsement",
    "evidence_requirement",
    "deductible",
    "ungrounded_coverage",
]

RuleEvaluationStatus = Literal[
    "satisfied",
    "not_satisfied",
    "triggered",
    "not_triggered",
    "unknown",
    "unsupported",
]

RequirementStatus = Literal[
    "present",
    "missing",
    "unusable",
    "not_triggered",
    "satisfied",
    "satisfied_by_alternative",
]

EvidenceId = Annotated[str, Field(pattern=r"^ev-[a-z0-9-]+$")]


class CoverageValidationError(ValueError):
    """Raised when a CoverageAssessment violates provenance or contract invariants."""


def _assert_no_duplicates(values: tuple[str, ...], *, label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate entries are not allowed in {label}: {values!r}")


class RuleEvaluationTrace(BaseModel):
    """Traceable evaluation record for a single policy rule or contractual condition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: NonEmptyStr
    rule_type: RuleType
    clause_ids: tuple[ClauseId, ...] = ()
    clause_source_refs: tuple[NonEmptyStr, ...] = ()
    predicates: dict[str, TriBool] = Field(default_factory=dict)
    result: TriBool
    status: RuleEvaluationStatus
    supporting_evidence_ids: tuple[EvidenceId, ...] = ()
    explanation: NonEmptyStr

    @model_validator(mode="after")
    def _validate_trace_ids(self) -> "RuleEvaluationTrace":
        _assert_no_duplicates(self.clause_ids, label="rule_trace.clause_ids")
        _assert_no_duplicates(self.clause_source_refs, label="rule_trace.clause_source_refs")
        _assert_no_duplicates(
            self.supporting_evidence_ids, label="rule_trace.supporting_evidence_ids"
        )
        return self


class BlockingUnknown(BaseModel):
    """Explicit description of an outcome-sensitive unknown blocking a determinate decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    predicate_name: NonEmptyStr
    reason: NonEmptyStr
    blocking_for: tuple[EvidenceBlockingTarget, ...] = ("coverage",)
    clause_ids: tuple[ClauseId, ...] = ()
    related_evidence_ids: tuple[EvidenceId, ...] = ()
    resolvable_by: tuple[NonEmptyStr, ...] = ()

    @model_validator(mode="after")
    def _validate_unknown_refs(self) -> "BlockingUnknown":
        if not self.blocking_for:
            raise ValueError("BlockingUnknown.blocking_for must not be empty.")
        _assert_no_duplicates(self.clause_ids, label="blocking_unknown.clause_ids")
        _assert_no_duplicates(
            self.related_evidence_ids, label="blocking_unknown.related_evidence_ids"
        )
        return self


class EvaluatedRequirement(BaseModel):
    """Policy-aware evaluation of a single M1 EvidenceRequirement against claim evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement_id: NonEmptyStr
    evidence_kind: NonEmptyStr
    status: RequirementStatus
    triggered: bool
    blocking_for: tuple[EvidenceBlockingTarget, ...] = Field(min_length=1)
    blocks_decision: bool
    satisfied_by_alternative_kind: NonEmptyStr | None = None
    supporting_evidence_ids: tuple[EvidenceId, ...] = ()
    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)
    reason: NonEmptyStr

    @model_validator(mode="after")
    def _validate_requirement_coherence(self) -> "EvaluatedRequirement":
        _assert_no_duplicates(self.clause_ids, label="evaluated_requirement.clause_ids")
        _assert_no_duplicates(
            self.supporting_evidence_ids, label="evaluated_requirement.supporting_evidence_ids"
        )
        if self.status == "not_triggered":
            if self.triggered or self.blocks_decision:
                raise ValueError(
                    "status='not_triggered' requires triggered=False and blocks_decision=False."
                )
        elif not self.triggered:
            raise ValueError(f"status={self.status!r} requires triggered=True.")

        if self.status == "satisfied_by_alternative":
            if self.satisfied_by_alternative_kind is None:
                raise ValueError(
                    "status='satisfied_by_alternative' requires satisfied_by_alternative_kind."
                )
            if not self.supporting_evidence_ids:
                raise ValueError(
                    "status='satisfied_by_alternative' requires at least one supporting_evidence_id."
                )
            if self.blocks_decision:
                raise ValueError("Satisfied alternative requirement must not set blocks_decision=True.")

        if self.status == "satisfied":
            if not self.supporting_evidence_ids:
                raise ValueError(
                    "status='satisfied' requires at least one supporting_evidence_id."
                )
            if self.blocks_decision:
                raise ValueError("Satisfied requirement must not set blocks_decision=True.")

        return self


class DeductibleComputation(BaseModel):
    """Deterministic, traceable C-05 deductible calculation for a covered claim."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)
    deductible_eur: NonNegativeAmount
    eligible_repair_amount_eur: NonNegativeAmount
    deductible_applied_eur: NonNegativeAmount
    payable_amount_eur: NonNegativeAmount
    raw_net_eur: float = Field(allow_inf_nan=False)
    amount_below_or_equal_deductible: bool
    supporting_evidence_ids: tuple[EvidenceId, ...] = Field(min_length=1)
    formula: NonEmptyStr

    @model_validator(mode="after")
    def _validate_arithmetic(self) -> "DeductibleComputation":
        _assert_no_duplicates(self.clause_ids, label="deductible.clause_ids")
        _assert_no_duplicates(
            self.supporting_evidence_ids, label="deductible.supporting_evidence_ids"
        )
        expected_raw = round(self.eligible_repair_amount_eur - self.deductible_eur, 2)
        expected_payable = round(max(0.0, expected_raw), 2)
        expected_applied = round(min(self.eligible_repair_amount_eur, self.deductible_eur), 2)
        expected_below_or_eq = self.eligible_repair_amount_eur <= self.deductible_eur

        if round(self.raw_net_eur, 2) != expected_raw:
            raise ValueError(
                f"Deductible raw_net_eur mismatch: expected {expected_raw}, got {self.raw_net_eur}."
            )
        if round(self.payable_amount_eur, 2) != expected_payable:
            raise ValueError(
                f"Deductible payable_amount_eur mismatch: expected {expected_payable}, "
                f"got {self.payable_amount_eur}."
            )
        if round(self.deductible_applied_eur, 2) != expected_applied:
            raise ValueError(
                f"Deductible deductible_applied_eur mismatch: expected {expected_applied}, "
                f"got {self.deductible_applied_eur}."
            )
        if self.amount_below_or_equal_deductible != expected_below_or_eq:
            raise ValueError(
                "amount_below_or_equal_deductible does not match eligible_repair_amount_eur <= deductible_eur."
            )
        return self


class CoverageAssessment(BaseModel):
    """Unified deterministic coverage assessment contract (reusable across preliminary and final)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: CoverageStage
    decision: CoverageDecision
    determinacy: DeterminacyStatus
    policy_id: NonEmptyStr
    policy_source_revision: NonEmptyStr
    policy_catalogue_revision: NonEmptyStr
    policy_resolution_status: PolicyResolutionStatus
    policy_validity_status: PolicyValidityStatus
    fact_basis: FactBasis
    applicable_clause_ids: tuple[ClauseId, ...] = ()
    supporting_evidence_ids: tuple[EvidenceId, ...] = ()
    rule_trace: tuple[RuleEvaluationTrace, ...] = ()
    blocking_unknowns: tuple[BlockingUnknown, ...] = ()
    evaluated_requirements: tuple[EvaluatedRequirement, ...] = ()
    deductible: DeductibleComputation | None = None
    limitations: tuple[NonEmptyStr, ...] = ()
    reason_codes: tuple[NonEmptyStr, ...] = ()
    explanation: NonEmptyStr

    @model_validator(mode="after")
    def _validate_assessment_coherence(self) -> "CoverageAssessment":
        _assert_no_duplicates(self.applicable_clause_ids, label="applicable_clause_ids")
        _assert_no_duplicates(self.supporting_evidence_ids, label="supporting_evidence_ids")
        _assert_no_duplicates(self.reason_codes, label="reason_codes")

        if self.decision in ("covered", "not_covered") and self.determinacy != "determinate":
            raise ValueError(
                f"decision={self.decision!r} requires determinacy='determinate', "
                f"got {self.determinacy!r}."
            )
        if self.decision == "undetermined" and self.determinacy != "indeterminate":
            raise ValueError(
                f"decision='undetermined' requires determinacy='indeterminate', "
                f"got {self.determinacy!r}."
            )
        if self.deductible is not None and self.decision != "covered":
            raise ValueError(
                f"DeductibleComputation is only permitted when decision='covered', "
                f"got decision={self.decision!r}."
            )
        return self


def validate_assessment_provenance(
    assessment: CoverageAssessment,
    *,
    policy_package: PolicyPackage,
    evidence_store: EvidenceStore,
) -> None:
    """Strictly verify every policy, clause, and evidence reference in a CoverageAssessment."""
    if assessment.policy_id != policy_package.policy_id:
        raise CoverageValidationError(
            f"CoverageAssessment policy_id {assessment.policy_id!r} does not match "
            f"PolicyPackage policy_id {policy_package.policy_id!r}."
        )
    if assessment.policy_source_revision != policy_package.source_revision_id:
        raise CoverageValidationError(
            f"CoverageAssessment policy_source_revision {assessment.policy_source_revision!r} "
            f"does not match PolicyPackage source_revision_id {policy_package.source_revision_id!r}."
        )
    if assessment.policy_catalogue_revision != policy_package.catalogue_revision:
        raise CoverageValidationError(
            f"CoverageAssessment policy_catalogue_revision {assessment.policy_catalogue_revision!r} "
            f"does not match PolicyPackage catalogue_revision {policy_package.catalogue_revision!r}."
        )

    valid_clauses = set(policy_package.clauses.keys())
    valid_evidences = {ev.evidence_id for ev in evidence_store.evidences}

    def _check_clauses(cids: tuple[str, ...], where: str) -> None:
        unknown = [cid for cid in cids if cid not in valid_clauses]
        if unknown:
            raise CoverageValidationError(
                f"Unknown clause ID(s) in {where}: {unknown} (valid: {sorted(valid_clauses)})."
            )

    def _check_evidences(eids: tuple[str, ...], where: str) -> None:
        unknown = [eid for eid in eids if eid not in valid_evidences]
        if unknown:
            raise CoverageValidationError(
                f"Unknown evidence ID(s) in {where}: {unknown}."
            )

    _check_clauses(assessment.applicable_clause_ids, "applicable_clause_ids")
    _check_evidences(assessment.supporting_evidence_ids, "supporting_evidence_ids")

    for trace in assessment.rule_trace:
        _check_clauses(trace.clause_ids, f"rule_trace[{trace.rule_id}].clause_ids")
        _check_evidences(
            trace.supporting_evidence_ids,
            f"rule_trace[{trace.rule_id}].supporting_evidence_ids",
        )
    for unk in assessment.blocking_unknowns:
        _check_clauses(unk.clause_ids, f"blocking_unknowns[{unk.predicate_name}].clause_ids")
        _check_evidences(
            unk.related_evidence_ids,
            f"blocking_unknowns[{unk.predicate_name}].related_evidence_ids",
        )
    for req in assessment.evaluated_requirements:
        _check_clauses(req.clause_ids, f"evaluated_requirements[{req.requirement_id}].clause_ids")
        _check_evidences(
            req.supporting_evidence_ids,
            f"evaluated_requirements[{req.requirement_id}].supporting_evidence_ids",
        )
    if assessment.deductible is not None:
        _check_clauses(assessment.deductible.clause_ids, "deductible.clause_ids")
        _check_evidences(
            assessment.deductible.supporting_evidence_ids,
            "deductible.supporting_evidence_ids",
        )
