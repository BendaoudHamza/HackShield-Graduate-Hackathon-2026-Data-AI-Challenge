"""Strict Pydantic v2 data contracts for the VeriClaim policy domain."""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.schemas.claim import NonNegativeAmount
from vericlaim.schemas.evidence import NonEmptyStr

PolicyResolutionStatus = Literal[
    "resolved",
    "not_found",
    "ambiguous_version",
]

PolicyValidityStatus = Literal[
    "in_force",
    "not_in_force",
    "unknown",
]

EvidenceBlockingTarget = Literal[
    "coverage",
    "payable_amount",
    "fraud_confidence",
]

EndorsementEffect = Literal[
    "extend_coverage",
    "override_exclusion",
    "modify_deductible",
    "add_condition",
]

ClauseId = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9]*-[A-Z0-9-]+$")]
Sha256Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def compute_text_sha256(text: str) -> str:
    """Return the lowercase hexadecimal SHA-256 digest of exact UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_bytes_sha256(raw: bytes) -> str:
    """Return the lowercase hexadecimal SHA-256 digest of exact raw bytes."""
    return hashlib.sha256(raw).hexdigest()


class PolicyCatalogueError(ValueError):
    """Explicit failure raised when a policy catalogue or contract source is invalid."""


class ClauseSource(BaseModel):
    """Verbatim contractual clause with exact provenance and content hash."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clause_id: ClauseId
    title: NonEmptyStr | None = None
    text: NonEmptyStr
    source_ref: NonEmptyStr
    sha256: Sha256Hex

    @model_validator(mode="after")
    def _verify_clause_hash(self) -> "ClauseSource":
        expected = compute_text_sha256(self.text)
        if self.sha256 != expected:
            raise ValueError(
                f"Clause {self.clause_id} SHA-256 mismatch: expected {expected}, got {self.sha256}."
            )
        return self


class DeclaredCoverage(BaseModel):
    """Coverage identifier declared in policy schedule data, distinct from grounded rules."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    raw_name: NonEmptyStr
    canonical_name: NonEmptyStr
    normalized_from_alias: bool = False
    has_grounded_contractual_rule: bool
    rule_gap_note: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _validate_rule_gap_consistency(self) -> "DeclaredCoverage":
        if not self.has_grounded_contractual_rule and self.rule_gap_note is None:
            raise ValueError(
                f"Declared coverage {self.canonical_name!r} without a grounded contractual rule "
                "must carry an explicit rule_gap_note."
            )
        return self


class CoveragePart(BaseModel):
    """Contractually grounded coverage grant backed by explicit policy clause(s)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    coverage_id: NonEmptyStr
    display_name: NonEmptyStr
    covered_incident_types: tuple[NonEmptyStr, ...] = Field(min_length=1)
    requires_in_force_policy: bool = True
    requires_consistent_damage: bool = True
    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)
    description: NonEmptyStr


class ExclusionRule(BaseModel):
    """Contractually grounded exclusion rule scoped strictly to its contractual wording."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    exclusion_id: NonEmptyStr
    applies_to_coverages: tuple[NonEmptyStr, ...] = Field(min_length=1)
    excluded_cause: NonEmptyStr
    requires_absence_of_insured_collision: bool = True
    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)
    description: NonEmptyStr


class EndorsementRule(BaseModel):
    """Explicit policy endorsement or exception grounded in policy data."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    endorsement_id: NonEmptyStr
    effect: EndorsementEffect
    target_coverages: tuple[NonEmptyStr, ...] = Field(min_length=1)
    overrides_exclusion_ids: tuple[NonEmptyStr, ...] = ()
    clause_ids: tuple[ClauseId, ...] = ()
    description: NonEmptyStr


class DeductibleRule(BaseModel):
    """Policy deductible rule grounded in policy schedule and clause C-05."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    deductible_eur: NonNegativeAmount
    applies_to_coverages: tuple[NonEmptyStr, ...] = Field(min_length=1)
    applies_only_when_covered: bool = True
    requires_established_eligible_amount: bool = True
    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)
    source_ref: NonEmptyStr


class EvidenceRequirement(BaseModel):
    """Policy-derived evidence requirement with acceptable alternatives and blocking scope."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement_id: NonEmptyStr
    evidence_kind: NonEmptyStr
    description: NonEmptyStr
    triggered_by: tuple[NonEmptyStr, ...] = Field(min_length=1)
    blocking_for: tuple[EvidenceBlockingTarget, ...] = Field(min_length=1)
    mandatory: bool = True
    acceptable_alternatives: tuple[NonEmptyStr, ...] = ()
    missing_is_not_fraud: bool = True
    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)


class ClausePrecedence(BaseModel):
    """Explicit rule/clause override relationship grounded in policy data."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    higher_priority_id: NonEmptyStr
    lower_priority_id: NonEmptyStr
    scope: NonEmptyStr
    rationale: NonEmptyStr

    @model_validator(mode="after")
    def _validate_distinct_targets(self) -> "ClausePrecedence":
        if self.higher_priority_id == self.lower_priority_id:
            raise ValueError("higher_priority_id and lower_priority_id must differ.")
        return self


class PolicyProvenance(BaseModel):
    """Separated provenance tracking source version, catalogue revision, and source hashes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_source_ref: NonEmptyStr
    policy_source_sha256: Sha256Hex | None = None
    contract_source_ref: NonEmptyStr
    contract_source_sha256: Sha256Hex
    source_policy_version: NonEmptyStr | None = None
    source_revision_id: NonEmptyStr
    catalogue_revision: NonEmptyStr


class PolicyCatalogEntry(BaseModel):
    """One policy schedule entry in the catalogue (multiple date-ranged versions allowed)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_id: NonEmptyStr
    product: NonEmptyStr | None = None
    source_policy_version: NonEmptyStr | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    raw_coverages: tuple[NonEmptyStr, ...] = Field(min_length=1)
    deductible_eur: NonNegativeAmount
    source_ref: NonEmptyStr
    endorsements: tuple[EndorsementRule, ...] = ()
    precedence_rules: tuple[ClausePrecedence, ...] = ()

    @model_validator(mode="after")
    def _validate_effective_window(self) -> "PolicyCatalogEntry":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_from > self.effective_to
        ):
            raise ValueError(
                f"Policy {self.policy_id}: effective_from ({self.effective_from}) "
                f"must not be after effective_to ({self.effective_to})."
            )
        return self


class PolicyPackage(BaseModel):
    """Complete deterministic policy context returned by PolicyService.resolve()."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    resolution_status: PolicyResolutionStatus
    validity_status: PolicyValidityStatus
    policy_id: NonEmptyStr
    incident_date: date
    product: NonEmptyStr | None = None
    source_policy_version: NonEmptyStr | None = None
    source_revision_id: NonEmptyStr
    catalogue_revision: NonEmptyStr
    effective_from: date | None = None
    effective_to: date | None = None
    declared_coverages: tuple[DeclaredCoverage, ...] = ()
    coverage_parts: tuple[CoveragePart, ...] = ()
    exclusions: tuple[ExclusionRule, ...] = ()
    endorsements: tuple[EndorsementRule, ...] = ()
    deductible: DeductibleRule | None = None
    evidence_requirements: tuple[EvidenceRequirement, ...] = ()
    precedence_rules: tuple[ClausePrecedence, ...] = ()
    clauses: dict[str, ClauseSource] = Field(default_factory=dict)
    provenance: PolicyProvenance
    resolution_notes: tuple[NonEmptyStr, ...] = ()
    candidate_revisions: tuple[NonEmptyStr, ...] = ()

    @model_validator(mode="after")
    def _validate_package_invariants(self) -> "PolicyPackage":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_from > self.effective_to
        ):
            raise ValueError("effective_from must not be after effective_to.")

        if self.resolution_status in ("not_found", "ambiguous_version"):
            if self.validity_status != "unknown":
                raise ValueError(
                    f"resolution_status={self.resolution_status!r} requires validity_status='unknown'."
                )

        if self.source_policy_version != self.provenance.source_policy_version:
            raise ValueError(
                "PolicyPackage.source_policy_version must match provenance.source_policy_version."
            )
        if self.source_revision_id != self.provenance.source_revision_id:
            raise ValueError(
                "PolicyPackage.source_revision_id must match provenance.source_revision_id."
            )
        if self.catalogue_revision != self.provenance.catalogue_revision:
            raise ValueError(
                "PolicyPackage.catalogue_revision must match provenance.catalogue_revision."
            )

        for key, clause in self.clauses.items():
            if key != clause.clause_id:
                raise ValueError(
                    f"Clause dictionary key {key!r} does not match clause_id {clause.clause_id!r}."
                )

        known_clauses = set(self.clauses.keys())
        referenced: list[tuple[str, str]] = []
        for part in self.coverage_parts:
            referenced.extend((f"coverage_part:{part.coverage_id}", cid) for cid in part.clause_ids)
        for excl in self.exclusions:
            referenced.extend((f"exclusion:{excl.exclusion_id}", cid) for cid in excl.clause_ids)
        for end in self.endorsements:
            referenced.extend((f"endorsement:{end.endorsement_id}", cid) for cid in end.clause_ids)
        if self.deductible is not None:
            referenced.extend(("deductible", cid) for cid in self.deductible.clause_ids)
        for req in self.evidence_requirements:
            referenced.extend((f"requirement:{req.requirement_id}", cid) for cid in req.clause_ids)

        missing = [(owner, cid) for owner, cid in referenced if cid not in known_clauses]
        if missing:
            raise ValueError(
                f"PolicyPackage references clause IDs absent from clauses: {missing}"
            )

        return self
