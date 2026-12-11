"""Deterministic DecisionRouter combining Policy, Evidence, Coverage, and Fraud (Stage S6)."""

from __future__ import annotations

from collections.abc import Sequence

from vericlaim.coverage.models import (
    CoverageAssessment,
    CoverageDecision,
    CoverageValidationError,
    DeterminacyStatus,
    validate_assessment_provenance,
)
from vericlaim.decision.models import (
    CoherenceCheckResult,
    DecisionRoute,
    EvidenceAnalysisStatus,
    FinalDecision,
)
from vericlaim.fraud.models import ClaimFraudAssessment, FraudRiskBand
from vericlaim.policy.models import PolicyPackage
from vericlaim.schemas.agent_contracts import FinalAnalysisResult
from vericlaim.schemas.evidence import EvidenceStore


def _ordered_unique(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _resolve_evidence_analysis_status(
    *,
    explicit_status: EvidenceAnalysisStatus | None,
    evidence_store: EvidenceStore | None,
    final_analysis: FinalAnalysisResult | None,
) -> tuple[EvidenceAnalysisStatus, CoherenceCheckResult]:
    if final_analysis is not None and not final_analysis.validation_passed:
        if explicit_status == "analyzed":
            return (
                "failed",
                CoherenceCheckResult(
                    check_id="evidence_analysis_integrity",
                    passed=False,
                    severity="critical",
                    message=(
                        "Incompatible status: evidence_analysis_status='analyzed' cannot be "
                        "claimed when FinalAnalysisResult.validation_passed is False."
                    ),
                ),
            )
        return (
            "failed",
            CoherenceCheckResult(
                check_id="evidence_analysis_integrity",
                passed=False,
                severity="critical",
                message=(
                    "Upstream evidence analysis failed deterministic validation: "
                    + ("; ".join(final_analysis.validation_errors) or "validation_passed=False")
                ),
            ),
        )

    if explicit_status is not None:
        if explicit_status == "failed":
            return (
                "failed",
                CoherenceCheckResult(
                    check_id="evidence_analysis_integrity",
                    passed=False,
                    severity="critical",
                    message="Evidence analysis reported status='failed'; cannot trust downstream automated routing.",
                ),
            )
        return (
            explicit_status,
            CoherenceCheckResult(
                check_id="evidence_analysis_integrity",
                passed=True,
                severity="info",
                message=f"Evidence analysis status explicitly recorded as {explicit_status!r}.",
            ),
        )

    if final_analysis is not None:
        if (
            final_analysis.requires_human_review
            or final_analysis.analysis.evidence_store.consistency.status == "ambiguous"
        ):
            status: EvidenceAnalysisStatus = "partial"
        else:
            status = "analyzed"
        return (
            status,
            CoherenceCheckResult(
                check_id="evidence_analysis_integrity",
                passed=True,
                severity="info",
                message=f"Evidence analysis validated with derived status {status!r}.",
            ),
        )

    if evidence_store is None:
        return (
            "failed",
            CoherenceCheckResult(
                check_id="evidence_analysis_integrity",
                passed=False,
                severity="critical",
                message="EvidenceStore is missing; evidence analysis cannot be verified.",
            ),
        )

    inferred: EvidenceAnalysisStatus = (
        "partial" if evidence_store.consistency.status == "ambiguous" else "analyzed"
    )
    return (
        inferred,
        CoherenceCheckResult(
            check_id="evidence_analysis_integrity",
            passed=True,
            severity="info",
            message=f"EvidenceStore consistency status is {evidence_store.consistency.status!r}.",
        ),
    )


def _check_fraud_provenance(
    *,
    fraud_assessment: ClaimFraudAssessment,
    policy_package: PolicyPackage,
    evidence_store: EvidenceStore,
) -> CoherenceCheckResult:
    valid_eids = {ev.evidence_id for ev in evidence_store.evidences}
    valid_clauses = set(policy_package.clauses.keys())

    bad_eids: list[str] = [
        eid for eid in fraud_assessment.supporting_evidence_ids if eid not in valid_eids
    ]
    bad_clauses: list[str] = [
        cid for cid in fraud_assessment.applicable_clause_ids if cid not in valid_clauses
    ]
    for sig in fraud_assessment.signals:
        bad_eids.extend(eid for eid in sig.evidence_ids if eid not in valid_eids)
        bad_clauses.extend(cid for cid in sig.clause_ids if cid not in valid_clauses)
    for chk in fraud_assessment.checks:
        bad_eids.extend(eid for eid in chk.evidence_ids if eid not in valid_eids)

    if bad_eids or bad_clauses:
        parts: list[str] = []
        if bad_eids:
            parts.append(f"unknown evidence_ids={list(dict.fromkeys(bad_eids))}")
        if bad_clauses:
            parts.append(f"unknown clause_ids={list(dict.fromkeys(bad_clauses))}")
        return CoherenceCheckResult(
            check_id="fraud_provenance_validation",
            passed=False,
            severity="critical",
            message=f"Fraud assessment contains unresolved references: {'; '.join(parts)}.",
        )

    if fraud_assessment.risk == "high":
        high_signals = [s for s in fraud_assessment.signals if s.severity == "high"]
        if not high_signals or not any(s.evidence_ids or s.source_refs for s in high_signals):
            return CoherenceCheckResult(
                check_id="fraud_provenance_validation",
                passed=False,
                severity="critical",
                message="High fraud risk lacks a verified high-severity signal with provenance.",
            )

    return CoherenceCheckResult(
        check_id="fraud_provenance_validation",
        passed=True,
        severity="info",
        message="All fraud signal evidence and clause references resolved against EvidenceStore and PolicyPackage.",
    )


class DecisionRouter:
    """Single deterministic component combining Policy, Evidence, Coverage, and Fraud (Stage S6)."""

    def assemble_and_route(
        self,
        *,
        claim_id: str,
        policy_package: PolicyPackage | None,
        coverage_assessment: CoverageAssessment | None,
        fraud_assessment: ClaimFraudAssessment | None,
        evidence_store: EvidenceStore | None,
        final_analysis: FinalAnalysisResult | None = None,
        evidence_analysis_status: EvidenceAnalysisStatus | None = None,
    ) -> FinalDecision:
        """Validate provenance/coherence and deterministically route the claim.

        Routing precedence (MVP):
        1. Critical processing / provenance / coherence failure -> ``human_review``
        2. Verified high fraud risk -> ``fraud_review`` (preserving original coverage decision)
        3. Unresolved coverage, unresolved policy, or unknown/medium fraud -> ``human_review``
        4. Determinate covered/not_covered + resolved policy + low fraud + valid provenance -> ``automatic``
        """
        if not isinstance(claim_id, str) or not claim_id.strip():
            raise ValueError("claim_id must be a non-empty string.")
        cid = claim_id.strip()

        checks: list[CoherenceCheckResult] = []
        reason_codes: list[str] = []
        limitations: list[str] = []

        # 1. Required assessments presence
        missing_components: list[str] = []
        if policy_package is None:
            missing_components.append("policy_package")
        if coverage_assessment is None:
            missing_components.append("coverage_assessment")
        if fraud_assessment is None:
            missing_components.append("fraud_assessment")
        if evidence_store is None:
            missing_components.append("evidence_store")

        if missing_components:
            checks.append(
                CoherenceCheckResult(
                    check_id="required_assessments_present",
                    passed=False,
                    severity="critical",
                    message=f"Missing required assessment component(s): {', '.join(missing_components)}.",
                )
            )
            reason_codes.append("missing_required_assessment")
        else:
            checks.append(
                CoherenceCheckResult(
                    check_id="required_assessments_present",
                    passed=True,
                    severity="info",
                    message="All required policy, evidence, coverage, and fraud inputs are present.",
                )
            )

        # 2. Evidence analysis status check
        resolved_ev_status, ev_status_check = _resolve_evidence_analysis_status(
            explicit_status=evidence_analysis_status,
            evidence_store=evidence_store,
            final_analysis=final_analysis,
        )
        checks.append(ev_status_check)

        # 3. Claim identity alignment
        mismatched_claim_ids: list[str] = []
        if evidence_store is not None and evidence_store.claim_id != cid:
            mismatched_claim_ids.append(f"evidence_store={evidence_store.claim_id}")
        if fraud_assessment is not None and fraud_assessment.claim_id != cid:
            mismatched_claim_ids.append(f"fraud_assessment={fraud_assessment.claim_id}")
        if final_analysis is not None and final_analysis.claim_id != cid:
            mismatched_claim_ids.append(f"final_analysis={final_analysis.claim_id}")

        if mismatched_claim_ids:
            checks.append(
                CoherenceCheckResult(
                    check_id="claim_identity_alignment",
                    passed=False,
                    severity="critical",
                    message=(
                        f"Claim ID mismatch against {cid!r}: {', '.join(mismatched_claim_ids)}."
                    ),
                )
            )
            reason_codes.append("claim_id_mismatch")
        else:
            checks.append(
                CoherenceCheckResult(
                    check_id="claim_identity_alignment",
                    passed=True,
                    severity="info",
                    message=f"All supplied components reference claim {cid}.",
                )
            )

        # 4. Policy provenance & coverage provenance validation
        if policy_package is not None and coverage_assessment is not None:
            policy_mismatches: list[str] = []
            if coverage_assessment.policy_id != policy_package.policy_id:
                policy_mismatches.append(
                    f"policy_id ({coverage_assessment.policy_id} != {policy_package.policy_id})"
                )
            if coverage_assessment.policy_source_revision != policy_package.source_revision_id:
                policy_mismatches.append(
                    f"source_revision ({coverage_assessment.policy_source_revision} != {policy_package.source_revision_id})"
                )
            if coverage_assessment.policy_catalogue_revision != policy_package.catalogue_revision:
                policy_mismatches.append(
                    f"catalogue_revision ({coverage_assessment.policy_catalogue_revision} != {policy_package.catalogue_revision})"
                )
            if coverage_assessment.policy_resolution_status != policy_package.resolution_status:
                policy_mismatches.append(
                    f"resolution_status ({coverage_assessment.policy_resolution_status} != {policy_package.resolution_status})"
                )
            if coverage_assessment.policy_validity_status != policy_package.validity_status:
                policy_mismatches.append(
                    f"validity_status ({coverage_assessment.policy_validity_status} != {policy_package.validity_status})"
                )

            if policy_mismatches:
                checks.append(
                    CoherenceCheckResult(
                        check_id="policy_provenance_alignment",
                        passed=False,
                        severity="critical",
                        message=f"Policy provenance mismatch: {'; '.join(policy_mismatches)}.",
                    )
                )
                reason_codes.append("policy_provenance_mismatch")
            else:
                checks.append(
                    CoherenceCheckResult(
                        check_id="policy_provenance_alignment",
                        passed=True,
                        severity="info",
                        message=(
                            f"Policy {policy_package.policy_id} ({policy_package.source_revision_id}) "
                            "aligned between PolicyPackage and CoverageAssessment."
                        ),
                    )
                )

            if evidence_store is not None:
                try:
                    validate_assessment_provenance(
                        coverage_assessment,
                        policy_package=policy_package,
                        evidence_store=evidence_store,
                    )
                except CoverageValidationError as exc:
                    checks.append(
                        CoherenceCheckResult(
                            check_id="coverage_provenance_validation",
                            passed=False,
                            severity="critical",
                            message=str(exc),
                        )
                    )
                    reason_codes.append("coverage_provenance_invalid")
                else:
                    checks.append(
                        CoherenceCheckResult(
                            check_id="coverage_provenance_validation",
                            passed=True,
                            severity="info",
                            message="All coverage clause and evidence references resolved.",
                        )
                    )

        # 5. Fraud provenance validation
        if (
            fraud_assessment is not None
            and policy_package is not None
            and evidence_store is not None
        ):
            fraud_check = _check_fraud_provenance(
                fraud_assessment=fraud_assessment,
                policy_package=policy_package,
                evidence_store=evidence_store,
            )
            checks.append(fraud_check)
            if not fraud_check.passed:
                reason_codes.append("fraud_provenance_invalid")

        coherence_passed = not any(
            not chk.passed and chk.severity == "critical" for chk in checks
        )

        # Gather verified citations only (never emit unresolved clause/evidence IDs).
        valid_eids = {ev.evidence_id for ev in evidence_store.evidences} if evidence_store else set()
        valid_clauses = set(policy_package.clauses.keys()) if policy_package else set()

        cov_clauses = (
            _ordered_unique(
                [c for c in coverage_assessment.applicable_clause_ids if c in valid_clauses]
            )
            if coverage_assessment is not None
            else ()
        )
        fraud_clauses = (
            _ordered_unique(
                [c for c in fraud_assessment.applicable_clause_ids if c in valid_clauses]
            )
            if fraud_assessment is not None
            else ()
        )
        all_clauses = _ordered_unique([*cov_clauses, *fraud_clauses])

        cov_eids = (
            [e for e in coverage_assessment.supporting_evidence_ids if e in valid_eids]
            if coverage_assessment is not None
            else []
        )
        fraud_eids = (
            [e for e in fraud_assessment.supporting_evidence_ids if e in valid_eids]
            if fraud_assessment is not None
            else []
        )
        all_eids = _ordered_unique([*cov_eids, *fraud_eids])

        if coverage_assessment is not None:
            limitations.extend(coverage_assessment.limitations)
        if fraud_assessment is not None:
            limitations.extend(fraud_assessment.limitations)
            limitations.extend(fraud_assessment.unknown_reasons)

        coverage_decision: CoverageDecision = (
            coverage_assessment.decision if coverage_assessment is not None else "undetermined"
        )
        coverage_determinacy: DeterminacyStatus = (
            coverage_assessment.determinacy if coverage_assessment is not None else "indeterminate"
        )
        fraud_risk: FraudRiskBand = (
            fraud_assessment.risk if fraud_assessment is not None else "unknown"
        )
        fraud_signals = (
            tuple(sig.description for sig in fraud_assessment.signals)
            if fraud_assessment is not None
            else ()
        )

        eligible_amount = (
            coverage_assessment.deductible.payable_amount_eur
            if coverage_assessment is not None
            and coverage_assessment.decision == "covered"
            and coverage_assessment.deductible is not None
            else None
        )
        deductible_eur = (
            coverage_assessment.deductible.deductible_eur
            if coverage_assessment is not None
            and coverage_assessment.decision == "covered"
            and coverage_assessment.deductible is not None
            else None
        )

        # 6. Apply deterministic MVP routing precedence (Section 5.4)
        final_route: DecisionRoute
        recommended_action: str
        explanation: str

        if not coherence_passed:
            # Priority 1: Critical processing / provenance / coherence failure -> human_review
            final_route = "human_review"
            reason_codes.append("processing_or_coherence_failure")
            failed_msgs = [c.message for c in checks if not c.passed and c.severity == "critical"]
            recommended_action = "escalate_processing_or_coherence_failure"
            explanation = (
                f"Routed to human_review due to critical provenance/coherence validation failure(s): "
                f"{'; '.join(failed_msgs)}"
            )
        elif fraud_risk == "high":
            # Priority 2: Verified high fraud -> fraud_review (preserving original coverage decision!)
            final_route = "fraud_review"
            reason_codes.append("verified_high_fraud_risk")
            if coverage_decision == "covered":
                recommended_action = "hold_payment_and_refer_to_fraud_review"
            elif coverage_decision == "not_covered":
                recommended_action = "hold_denial_and_refer_to_fraud_review"
            else:
                recommended_action = "refer_to_fraud_review"
            explanation = (
                f"Routed to fraud_review based on verified high fraud indicator(s) while preserving "
                f"coverage_decision={coverage_decision!r}. Fraud signals warrant investigation and "
                "do not constitute proof of fraud."
            )
        elif (
            coverage_decision == "undetermined"
            or coverage_determinacy != "determinate"
            or (policy_package is not None and policy_package.resolution_status != "resolved")
            or fraud_risk in ("unknown", "medium")
        ):
            # Priority 3: Unresolved coverage, unresolved policy, or unknown/medium fraud -> human_review
            final_route = "human_review"
            if coverage_decision == "undetermined":
                reason_codes.append("coverage_undetermined")
            if policy_package is not None and policy_package.resolution_status != "resolved":
                reason_codes.append("policy_unresolved")
            if fraud_risk == "unknown":
                reason_codes.append("fraud_risk_unknown")
            if fraud_risk == "medium":
                reason_codes.append("fraud_risk_medium")
            recommended_action = "assign_human_adjuster_review"
            explanation = (
                f"Routed to human_review (coverage_decision={coverage_decision!r}, "
                f"fraud_risk={fraud_risk!r}) because an outcome-sensitive decision dimension "
                "requires human verification."
            )
        else:
            # Priority 4: Determinate covered/not_covered + resolved policy + low fraud + valid provenance
            final_route = "automatic"
            reason_codes.append("automatic_processing_eligible")
            if coverage_decision == "covered":
                recommended_action = (
                    "approve_covered_claim_with_deductible"
                    if eligible_amount is not None
                    else "approve_coverage_pending_repair_amount"
                )
            else:
                recommended_action = "issue_not_covered_determination"
            explanation = (
                f"Routed to automatic processing: determinate coverage_decision={coverage_decision!r} "
                f"with verified provenance and fraud_risk='low'."
            )

        if coverage_assessment is not None:
            reason_codes.extend(coverage_assessment.reason_codes)

        return FinalDecision(
            claim_id=cid,
            coverage_decision=coverage_decision,
            coverage_determinacy=coverage_determinacy,
            fraud_risk=fraud_risk,
            fraud_assessment_level=(
                fraud_assessment.level if fraud_assessment is not None else None
            ),
            evidence_analysis_status=resolved_ev_status,
            final_route=final_route,
            eligible_amount_eur=eligible_amount,
            deductible_eur=deductible_eur,
            policy_id=policy_package.policy_id if policy_package is not None else None,
            policy_source_revision=(
                policy_package.source_revision_id if policy_package is not None else None
            ),
            policy_catalogue_revision=(
                policy_package.catalogue_revision if policy_package is not None else None
            ),
            policy_resolution_status=(
                policy_package.resolution_status if policy_package is not None else None
            ),
            policy_validity_status=(
                policy_package.validity_status if policy_package is not None else None
            ),
            coverage_clause_ids=cov_clauses,
            fraud_clause_ids=fraud_clauses,
            all_clause_ids=all_clauses,
            evidence_ids=all_eids,
            fraud_signals=fraud_signals,
            coherence_checks=tuple(checks),
            coherence_passed=coherence_passed,
            reason_codes=_ordered_unique(reason_codes),
            limitations=_ordered_unique(limitations),
            recommended_action=recommended_action,
            explanation=explanation,
        )
