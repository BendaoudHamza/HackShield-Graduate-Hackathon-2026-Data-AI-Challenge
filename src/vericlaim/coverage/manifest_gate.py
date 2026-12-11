"""Policy-aware pre-analysis ManifestGate and deterministic Early-Exit Guards (Stage S3).

ManifestGate checks ONLY attachment presence and basic metadata prior to multimodal extraction.
It never claims a submitted attachment is readable, valid, or ``satisfied`` (nor ``unusable``):
extraction quality and satisfaction belong strictly to S4 ``evaluate_evidence_sufficiency``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.coverage.models import CoverageAssessment, EvidenceId
from vericlaim.fraud.models import ClaimFraudAssessment
from vericlaim.policy.models import (
    ClauseId,
    EvidenceBlockingTarget,
    EvidenceRequirement,
    PolicyPackage,
)
from vericlaim.schemas.claim import AttachmentRef, NormalizedClaim
from vericlaim.schemas.evidence import NonEmptyStr

if TYPE_CHECKING:
    from vericlaim.orchestration.basic_facts import BasicClaimFacts

ManifestRequirementStatus = Literal["present", "missing", "not_triggered"]

_ACCEPTABLE_EXCLUSION_PROVENANCE_TIERS = frozenset(
    {"declared_structured", "document_parsed", "validated"}
)


def _ordered_unique(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


class ManifestRequirementResult(BaseModel):
    """Pre-analysis manifest status for one PolicyPackage EvidenceRequirement."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement_id: NonEmptyStr
    evidence_kind: NonEmptyStr
    status: ManifestRequirementStatus
    triggered: bool
    mandatory: bool
    blocking_for: tuple[EvidenceBlockingTarget, ...] = Field(min_length=1)
    blocks_preliminary_path: bool
    present_attachment_refs: tuple[NonEmptyStr, ...] = ()
    present_evidence_ids: tuple[EvidenceId, ...] = ()
    matched_categories: tuple[NonEmptyStr, ...] = ()
    clause_ids: tuple[ClauseId, ...] = Field(min_length=1)
    reason: NonEmptyStr

    @model_validator(mode="after")
    def _validate_manifest_status_invariants(self) -> "ManifestRequirementResult":
        if self.status == "not_triggered":
            if self.triggered or self.blocks_preliminary_path:
                raise ValueError(
                    "status='not_triggered' requires triggered=False and blocks_preliminary_path=False."
                )
        elif not self.triggered:
            raise ValueError(f"status={self.status!r} requires triggered=True.")

        if self.status == "present":
            if not self.present_attachment_refs and not self.present_evidence_ids:
                raise ValueError(
                    "status='present' requires at least one present_attachment_ref or present_evidence_id."
                )
            if self.blocks_preliminary_path:
                raise ValueError("status='present' must not set blocks_preliminary_path=True.")

        if self.status == "missing":
            if self.present_attachment_refs or self.present_evidence_ids:
                raise ValueError(
                    "status='missing' must not list present_attachment_refs or present_evidence_ids."
                )

        return self


class ManifestAssessment(BaseModel):
    """Aggregate pre-analysis manifest result across all policy-defined evidence requirements."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    policy_id: NonEmptyStr
    requirements: tuple[ManifestRequirementResult, ...] = ()
    has_blocking_missing_requirement: bool
    submitted_attachment_count: int = Field(ge=0)
    existing_attachment_count: int = Field(ge=0)
    missing_referenced_attachments: tuple[NonEmptyStr, ...] = ()
    limitations: tuple[NonEmptyStr, ...] = ()


class EarlyExitGuardResult(BaseModel):
    """Observable result of a single deterministic early-exit safety guard."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    guard_id: NonEmptyStr
    passed: bool
    reason: NonEmptyStr
    clause_ids: tuple[ClauseId, ...] = ()
    evidence_ids: tuple[EvidenceId, ...] = ()
    fact_keys: tuple[NonEmptyStr, ...] = ()


class EarlyExitEvaluation(BaseModel):
    """Aggregate result of all 7 early-exit guards (evaluated in shadow mode during M5)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    early_exit_eligible: bool
    guards: tuple[EarlyExitGuardResult, ...] = Field(min_length=7, max_length=7)
    failed_guard_ids: tuple[NonEmptyStr, ...] = ()
    summary: NonEmptyStr

    @model_validator(mode="after")
    def _validate_guard_aggregation(self) -> "EarlyExitEvaluation":
        expected_failed = tuple(g.guard_id for g in self.guards if not g.passed)
        expected_eligible = len(expected_failed) == 0
        if self.failed_guard_ids != expected_failed:
            raise ValueError(
                f"failed_guard_ids mismatch: expected {expected_failed!r}, got {self.failed_guard_ids!r}."
            )
        if self.early_exit_eligible != expected_eligible:
            raise ValueError(
                f"early_exit_eligible mismatch: expected {expected_eligible}, got {self.early_exit_eligible}."
            )
        return self


def _preliminary_trigger_tags(
    policy_package: PolicyPackage,
    basic_facts: BasicClaimFacts,
) -> set[str]:
    cat = str(basic_facts.declared_incident_category.value or "unknown")
    coll_val = basic_facts.declared_collision_involvement.value
    declared_names = {cov.canonical_name for cov in policy_package.declared_coverages}

    tags: set[str] = {"all_claims", cat}
    if "collision_damage" in declared_names:
        if cat in ("collision", "other", "unknown") or coll_val is not False:
            tags.add("collision_damage")
            tags.add("damage_claim")

    if cat == "collision":
        tags.add("damage_claim")

    for name in declared_names:
        if name == "collision_damage":
            continue
        if cat in ("other", "unknown"):
            tags.add(name)
            if name in ("theft", "glass"):
                tags.add("damage_claim")

    return tags


def _match_damage_attachments(
    req: EvidenceRequirement,
    existing_attachments: Sequence[AttachmentRef],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Map submitted existing attachments to potentially acceptable C-03 damage categories."""
    matched_refs: list[str] = []
    matched_cats: list[str] = []
    alts = set(req.acceptable_alternatives)

    for att in existing_attachments:
        if att.attachment_type == "pdf":
            if "repair_estimate" in alts:
                matched_refs.append(att.filename)
                matched_cats.append("repair_estimate")
            elif "other_damage_documentation" in alts:
                matched_refs.append(att.filename)
                matched_cats.append("other_damage_documentation")
        elif att.attachment_type == "image":
            if "corroborating_damage_image" in alts:
                matched_refs.append(att.filename)
                matched_cats.append("corroborating_damage_image")
        elif att.attachment_type in ("document", "audio"):
            if "other_damage_documentation" in alts:
                matched_refs.append(att.filename)
                matched_cats.append("other_damage_documentation")

    return _ordered_unique(matched_refs), _ordered_unique(matched_cats)


def _match_generic_attachments(
    req: EvidenceRequirement,
    existing_attachments: Sequence[AttachmentRef],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    matched_refs: list[str] = []
    matched_cats: list[str] = []
    accepted = (req.evidence_kind, *req.acceptable_alternatives)

    for att in existing_attachments:
        stem_norm = att.filename.lower().replace("-", "_")
        for candidate in accepted:
            cand_norm = candidate.lower().replace("-", "_")
            if att.attachment_type == cand_norm or cand_norm in stem_norm:
                matched_refs.append(att.filename)
                matched_cats.append(candidate)
                break

    return _ordered_unique(matched_refs), _ordered_unique(matched_cats)


def evaluate_manifest(
    policy_package: PolicyPackage,
    claim: NormalizedClaim,
    basic_facts: BasicClaimFacts,
) -> ManifestAssessment:
    """Deterministically check attachment presence against PolicyPackage.evidence_requirements.

    Never reads or parses attachment contents and never marks an unextracted attachment
    as ``satisfied`` or ``unusable``: submitted existing artifacts are strictly ``present``.
    """
    if not isinstance(policy_package, PolicyPackage):
        raise TypeError("policy_package must be a PolicyPackage instance.")
    if not isinstance(claim, NormalizedClaim):
        raise TypeError("claim must be a NormalizedClaim instance.")
    if claim.claim_id != basic_facts.claim_id:
        raise ValueError(
            f"claim_id mismatch: claim={claim.claim_id!r}, basic_facts={basic_facts.claim_id!r}."
        )

    existing_atts = [att for att in claim.attachments if att.exists]
    missing_refs = tuple(att.original_path for att in claim.attachments if not att.exists)
    active_tags = _preliminary_trigger_tags(policy_package, basic_facts)

    results: list[ManifestRequirementResult] = []
    limitations: list[str] = [
        "ManifestGate checks submission/presence only; readability, extraction validity, "
        "and evidential sufficiency are verified during full S4 evidence analysis."
    ]
    if missing_refs:
        limitations.append(
            f"Referenced attachment(s) not found on disk: {', '.join(missing_refs)}."
        )

    for req in policy_package.evidence_requirements:
        triggered = any(tag in active_tags for tag in req.triggered_by)
        if not triggered:
            results.append(
                ManifestRequirementResult(
                    requirement_id=req.requirement_id,
                    evidence_kind=req.evidence_kind,
                    status="not_triggered",
                    triggered=False,
                    mandatory=req.mandatory,
                    blocking_for=req.blocking_for,
                    blocks_preliminary_path=False,
                    clause_ids=req.clause_ids,
                    reason=(
                        f"Requirement '{req.requirement_id}' is not triggered in the preliminary "
                        f"policy/claim context (triggered_by={list(req.triggered_by)})."
                    ),
                )
            )
            continue

        if req.evidence_kind == "incident_description":
            desc_fact = basic_facts.incident_description
            if desc_fact.status == "established":
                present_eids = (desc_fact.evidence_id,) if desc_fact.evidence_id else ()
                present_refs = (desc_fact.source_ref,) if (not present_eids and desc_fact.source_ref) else ()
                results.append(
                    ManifestRequirementResult(
                        requirement_id=req.requirement_id,
                        evidence_kind=req.evidence_kind,
                        status="present",
                        triggered=True,
                        mandatory=req.mandatory,
                        blocking_for=req.blocking_for,
                        blocks_preliminary_path=False,
                        present_attachment_refs=present_refs,
                        present_evidence_ids=present_eids,
                        matched_categories=("structured_claim_form",),
                        clause_ids=req.clause_ids,
                        reason="Incident description is present in the submitted claim declaration.",
                    )
                )
            else:
                results.append(
                    ManifestRequirementResult(
                        requirement_id=req.requirement_id,
                        evidence_kind=req.evidence_kind,
                        status="missing",
                        triggered=True,
                        mandatory=req.mandatory,
                        blocking_for=req.blocking_for,
                        blocks_preliminary_path=req.mandatory,
                        clause_ids=req.clause_ids,
                        reason="Incident description is missing from submitted claim facts.",
                    )
                )
            continue

        if req.evidence_kind == "reasonable_damage_evidence":
            matched_refs, matched_cats = _match_damage_attachments(req, existing_atts)
            if matched_refs:
                results.append(
                    ManifestRequirementResult(
                        requirement_id=req.requirement_id,
                        evidence_kind=req.evidence_kind,
                        status="present",
                        triggered=True,
                        mandatory=req.mandatory,
                        blocking_for=req.blocking_for,
                        blocks_preliminary_path=False,
                        present_attachment_refs=matched_refs,
                        matched_categories=matched_cats,
                        clause_ids=req.clause_ids,
                        reason=(
                            f"Potentially acceptable damage artifact(s) present ({', '.join(matched_refs)}) "
                            f"matching categories {list(matched_cats)}; readability and content remain "
                            "unverified prior to S4 extraction."
                        ),
                    )
                )
            else:
                results.append(
                    ManifestRequirementResult(
                        requirement_id=req.requirement_id,
                        evidence_kind=req.evidence_kind,
                        status="missing",
                        triggered=True,
                        mandatory=req.mandatory,
                        blocking_for=req.blocking_for,
                        blocks_preliminary_path=req.mandatory,
                        clause_ids=req.clause_ids,
                        reason=(
                            "No potentially acceptable damage artifact (repair estimate, damage image, "
                            "or other damage documentation) was submitted."
                        ),
                    )
                )
            continue

        # Generic / custom requirement category
        matched_refs, matched_cats = _match_generic_attachments(req, existing_atts)
        if matched_refs:
            results.append(
                ManifestRequirementResult(
                    requirement_id=req.requirement_id,
                    evidence_kind=req.evidence_kind,
                    status="present",
                    triggered=True,
                    mandatory=req.mandatory,
                    blocking_for=req.blocking_for,
                    blocks_preliminary_path=False,
                    present_attachment_refs=matched_refs,
                    matched_categories=matched_cats,
                    clause_ids=req.clause_ids,
                    reason=(
                        f"Submitted attachment(s) present for '{req.evidence_kind}' "
                        f"({', '.join(matched_refs)}); unverified prior to extraction."
                    ),
                )
            )
        else:
            results.append(
                ManifestRequirementResult(
                    requirement_id=req.requirement_id,
                    evidence_kind=req.evidence_kind,
                    status="missing",
                    triggered=True,
                    mandatory=req.mandatory,
                    blocking_for=req.blocking_for,
                    blocks_preliminary_path=req.mandatory,
                    clause_ids=req.clause_ids,
                    reason=(
                        f"No submitted attachment matches '{req.evidence_kind}'"
                        + (" (optional; non-blocking)." if not req.mandatory else ".")
                    ),
                )
            )

    has_blocking_missing = any(r.blocks_preliminary_path for r in results)

    return ManifestAssessment(
        claim_id=claim.claim_id,
        policy_id=policy_package.policy_id,
        requirements=tuple(results),
        has_blocking_missing_requirement=has_blocking_missing,
        submitted_attachment_count=len(claim.attachments),
        existing_attachment_count=len(existing_atts),
        missing_referenced_attachments=missing_refs,
        limitations=tuple(limitations),
    )


def evaluate_early_exit_guards(
    policy_package: PolicyPackage,
    basic_facts: BasicClaimFacts,
    preliminary_coverage: CoverageAssessment,
    fraud_l1: ClaimFraudAssessment,
    manifest_result: ManifestAssessment,
    *,
    claim: NormalizedClaim | None = None,
) -> EarlyExitEvaluation:
    """Evaluate all 7 mandatory deterministic early-exit safety guards (shadow mode in M5).

    Every guard must pass for ``early_exit_eligible`` to be True; any failed or unknown
    guard cancels early exit and preserves full S4 analysis.
    """
    if preliminary_coverage.stage != "preliminary":
        raise ValueError(
            f"evaluate_early_exit_guards requires preliminary_coverage.stage='preliminary', "
            f"got {preliminary_coverage.stage!r}."
        )

    guards: list[EarlyExitGuardResult] = []

    # Guard 1: Policy resolved, revision-pinned, and in force on incident date
    g1_passed = (
        policy_package.resolution_status == "resolved"
        and policy_package.validity_status == "in_force"
        and bool(policy_package.source_revision_id)
    )
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_1_policy_resolved_and_in_force",
            passed=g1_passed,
            reason=(
                f"Policy {policy_package.policy_id} ({policy_package.source_revision_id}) is "
                "resolved and in force on the incident date."
                if g1_passed
                else (
                    f"Policy resolution/validity not established in force "
                    f"(resolution_status={policy_package.resolution_status!r}, "
                    f"validity_status={policy_package.validity_status!r})."
                )
            ),
            fact_keys=("policy_id", "incident_date"),
        )
    )

    # Guard 2: Preliminary coverage is determinate not_covered across all parts (outcome-invariant)
    g2_passed = (
        preliminary_coverage.decision == "not_covered"
        and preliminary_coverage.determinacy == "determinate"
        and not preliminary_coverage.blocking_unknowns
    )
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_2_determinate_not_covered_all_parts",
            passed=g2_passed,
            reason=(
                "Preliminary coverage is outcome-invariant 'not_covered' across all evaluated parts."
                if g2_passed
                else (
                    f"Preliminary coverage is not determinate 'not_covered' "
                    f"(decision={preliminary_coverage.decision!r}, "
                    f"determinacy={preliminary_coverage.determinacy!r})."
                )
            ),
            clause_ids=preliminary_coverage.applicable_clause_ids,
        )
    )

    # Guard 3: Exclusion-triggering facts have acceptable provenance (never model_inferred only)
    exclusion_facts = (
        basic_facts.declared_incident_category,
        basic_facts.declared_mechanical_failure,
        basic_facts.declared_collision_involvement,
    )
    bad_prov_facts = [
        f
        for f in exclusion_facts
        if f.status != "established"
        or f.provenance_tier not in _ACCEPTABLE_EXCLUSION_PROVENANCE_TIERS
    ]
    g3_passed = len(bad_prov_facts) == 0
    g3_eids = _ordered_unique([f.evidence_id for f in exclusion_facts if f.evidence_id])
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_3_exclusion_fact_provenance_acceptable",
            passed=g3_passed,
            reason=(
                "Exclusion-triggering facts are established with acceptable structured provenance."
                if g3_passed
                else (
                    "Exclusion-triggering facts lack established non-model-inferred provenance: "
                    + ", ".join(
                        f"{f.key}(status={f.status}, tier={f.provenance_tier})"
                        for f in bad_prov_facts
                    )
                    + "."
                )
            ),
            evidence_ids=g3_eids,
            fact_keys=tuple(f.key for f in exclusion_facts),
        )
    )

    # Guard 4: No conflict between available preliminary sources or attached-document indicators
    conflict_reasons: list[str] = list(basic_facts.cheap_source_conflict_reasons)
    if manifest_result.missing_referenced_attachments:
        conflict_reasons.append(
            f"Missing referenced attachment(s): {', '.join(manifest_result.missing_referenced_attachments)}."
        )
    if (
        claim is not None
        and basic_facts.declared_mechanical_failure.value is True
        and basic_facts.declared_collision_involvement.value is False
    ):
        visual_atts = [att.filename for att in claim.image_attachments if att.exists]
        if visual_atts:
            conflict_reasons.append(
                f"Unanalyzed damage image attachment(s) ({', '.join(visual_atts)}) could contradict "
                "declared non-collision mechanical failure."
            )
    g4_passed = len(conflict_reasons) == 0
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_4_no_preliminary_source_conflict",
            passed=g4_passed,
            reason=(
                "No preliminary source conflicts or contradictory attachment indicators detected."
                if g4_passed
                else "Preliminary source conflict(s): " + "; ".join(conflict_reasons)
            ),
            fact_keys=("declared_incident_type", "incident_description"),
        )
    )

    # Guard 5: All declared coverages have grounded rules and no overriding endorsement applies
    ungrounded = [
        cov.canonical_name
        for cov in policy_package.declared_coverages
        if not cov.has_grounded_contractual_rule
    ]
    overriding_ends = [
        end.endorsement_id
        for end in policy_package.endorsements
        if end.effect == "override_exclusion"
    ]
    g5_issues: list[str] = []
    if not policy_package.declared_coverages:
        g5_issues.append("No declared coverages resolved on PolicyPackage.")
    if ungrounded:
        g5_issues.append(
            f"Declared coverage(s) lack grounded contractual rules: {', '.join(ungrounded)}."
        )
    if overriding_ends:
        g5_issues.append(
            f"Exclusion-overriding endorsement(s) present: {', '.join(overriding_ends)}."
        )
    g5_passed = len(g5_issues) == 0
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_5_all_coverages_and_endorsements_considered",
            passed=g5_passed,
            reason=(
                "All declared coverages have grounded contractual rules and no overriding endorsement applies."
                if g5_passed
                else " ".join(g5_issues)
            ),
        )
    )

    # Guard 6: Policy clause and revision provenance valid
    missing_clauses = [
        cid for cid in preliminary_coverage.applicable_clause_ids if cid not in policy_package.clauses
    ]
    g6_passed = (
        preliminary_coverage.policy_id == policy_package.policy_id
        and preliminary_coverage.policy_source_revision == policy_package.source_revision_id
        and preliminary_coverage.policy_catalogue_revision == policy_package.catalogue_revision
        and bool(preliminary_coverage.applicable_clause_ids)
        and not missing_clauses
    )
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_6_clause_and_policy_provenance_valid",
            passed=g6_passed,
            reason=(
                f"Policy revision ({policy_package.source_revision_id}) and cited clauses "
                f"{list(preliminary_coverage.applicable_clause_ids)} verified."
                if g6_passed
                else (
                    "Policy or clause provenance incomplete/unverified for early exit "
                    f"(missing_clauses={missing_clauses}, cited={list(preliminary_coverage.applicable_clause_ids)})."
                )
            ),
            clause_ids=tuple(
                cid for cid in preliminary_coverage.applicable_clause_ids if cid in policy_package.clauses
            ),
        )
    )

    # Guard 7: Fraud L1 is sufficiently assessable and not elevated
    g7_passed = fraud_l1.risk == "low" and not fraud_l1.escalation_required
    guards.append(
        EarlyExitGuardResult(
            guard_id="guard_7_fraud_l1_clear",
            passed=g7_passed,
            reason=(
                "Fraud L1 basic screening is 'low' with no escalation required."
                if g7_passed
                else (
                    f"Fraud L1 cancels early exit (risk={fraud_l1.risk!r}, "
                    f"escalation_required={fraud_l1.escalation_required})."
                )
            ),
            evidence_ids=fraud_l1.supporting_evidence_ids,
        )
    )

    failed_ids = tuple(g.guard_id for g in guards if not g.passed)
    eligible = len(failed_ids) == 0
    summary = (
        "All 7 early-exit guards passed (shadow evaluation only — early exit NOT executed in M5)."
        if eligible
        else (
            f"Early exit ineligible ({len(failed_ids)}/7 guard(s) failed: {', '.join(failed_ids)}); "
            "full S4 evidence analysis required."
        )
    )

    return EarlyExitEvaluation(
        early_exit_eligible=eligible,
        guards=tuple(guards),
        failed_guard_ids=failed_ids,
        summary=summary,
    )
