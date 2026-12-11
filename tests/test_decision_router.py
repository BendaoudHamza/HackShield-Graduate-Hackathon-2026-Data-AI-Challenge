"""Comprehensive unit and scenario tests for Milestone 3 (DecisionRouter & FinalDecision)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.coverage import CoverageAssessment, CoverageEngine, evaluate_evidence_sufficiency
from vericlaim.decision import (
    CoherenceCheckResult,
    DecisionRouter,
    FinalDecision,
)
from vericlaim.fraud import (
    ClaimFraudAssessment,
    FraudSignal,
    evaluate_fraud_l1,
    evaluate_fraud_l2,
)
from vericlaim.ingestion import build_evidence_store, load_synthetic_claim
from vericlaim.policy import PolicyService
from vericlaim.schemas.agent_contracts import (
    FinalAnalysisResult,
    GeneratorOutput,
    ReflectionOutput,
)
from vericlaim.schemas.analysis import AgentExecutionMetrics
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment as LegacyStoreFraudAssessment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"


def _run_synthetic_components(claim_id: str):
    claim = load_synthetic_claim(claim_id, CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    cov = CoverageEngine().evaluate(pkg, analysis.evidence_store, analysis)
    reqs = evaluate_evidence_sufficiency(pkg, analysis.evidence_store, analysis)
    l1 = evaluate_fraud_l1(claim, policy_package=pkg, evidence_store=analysis.evidence_store)
    fraud = evaluate_fraud_l2(
        analysis.evidence_store,
        analysis,
        evaluated_requirements=reqs,
        l1_assessment=l1,
        policy_package=pkg,
    )
    return claim, pkg, cov, fraud, analysis.evidence_store, analysis


def _make_not_covered_collision_only_case():
    """Determinate not_covered case (POL-SYN-AUTO-003 mechanical failure without collision)."""
    store = EvidenceStore(
        claim_id="CLM-NC-001",
        domain="auto",
        evidences=[
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claims.json#date",
                claim="Incident date 2026-11-20.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-20"},
            ),
            Evidence(
                evidence_id="ev-form-incident-description",
                source_type="form",
                source_ref="claims.json#desc",
                claim="Engine failure without a collision.",
                confidence=1.0,
                attributes={
                    "incident_type": "mechanical_failure",
                    "description": "Engine failure without a collision.",
                },
            ),
            Evidence(
                evidence_id="ev-form-declared-amount",
                source_type="form",
                source_ref="claims.json#amt",
                claim="Declared 3100 EUR.",
                confidence=1.0,
                attributes={"declared_amount_eur": 3100.0},
            ),
            Evidence(
                evidence_id="ev-policy-coverage",
                source_type="contract",
                source_ref="policies.json#POL-SYN-AUTO-003",
                claim="Policy POL-SYN-AUTO-003 collision_damage.",
                confidence=1.0,
                attributes={
                    "policy_id": "POL-SYN-AUTO-003",
                    "coverages": ["collision_damage"],
                    "deductible_eur": 750.0,
                },
            ),
        ],
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 20))
    cov = CoverageEngine().evaluate(pkg, analysis.evidence_store, analysis)
    fraud = evaluate_fraud_l2(analysis.evidence_store, analysis, policy_package=pkg)
    return pkg, cov, fraud, analysis.evidence_store


# ---------------------------------------------------------------------------
# 1. Official Synthetic Scenarios (CLM-SYN-001..004)
# ---------------------------------------------------------------------------


def test_router_syn_001_covered_low_routes_automatic():
    claim, pkg, cov, fraud, store, _ = _run_synthetic_components("CLM-SYN-001")
    decision = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )

    assert decision.coverage_decision == "covered"
    assert decision.fraud_risk == "low"
    assert decision.final_route == "automatic"
    assert decision.coherence_passed is True
    assert decision.eligible_amount_eur == 1550.0
    assert decision.deductible_eur == 300.0
    assert "C-01" in decision.all_clause_ids
    assert "C-05" in decision.all_clause_ids

    eval_dict = decision.to_evaluator_dict()
    assert eval_dict["claim_id"] == "CLM-SYN-001"
    assert eval_dict["coverage_decision"] == "covered"
    assert eval_dict["route"] == "automatic"
    assert eval_dict["fraud_risk"] == "low"
    assert eval_dict["eligible_amount_eur"] == 1550.0
    assert eval_dict["needs_human_review"] is False
    assert "C-01" in eval_dict["citations"]
    assert "C-05" in eval_dict["citations"]


def test_router_syn_002_undetermined_unknown_routes_human_review():
    claim, pkg, cov, fraud, store, _ = _run_synthetic_components("CLM-SYN-002")
    decision = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )

    assert decision.coverage_decision == "undetermined"
    assert decision.fraud_risk == "unknown"
    assert decision.final_route == "human_review"
    assert decision.coherence_passed is True
    assert decision.eligible_amount_eur is None
    assert "C-03" in decision.all_clause_ids


def test_router_syn_003_undetermined_high_routes_fraud_review_preserving_coverage():
    claim, pkg, cov, fraud, store, _ = _run_synthetic_components("CLM-SYN-003")
    decision = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )

    assert decision.coverage_decision == "undetermined"
    assert decision.fraud_risk == "high"
    assert decision.final_route == "fraud_review"
    assert decision.coherence_passed is True
    assert "C-01" in decision.all_clause_ids
    assert "C-04" in decision.all_clause_ids
    assert decision.fraud_signals


def test_router_syn_004_preserves_documented_source_discrepancy_and_routes_human_review():
    """Per M2/M3: CLM-SYN-004 remains coverage=undetermined + fraud=low -> human_review
    until the POL-SYN-AUTO-004 (third_party_liability) vs C-02 scope decision is approved."""
    claim, pkg, cov, fraud, store, _ = _run_synthetic_components("CLM-SYN-004")
    decision = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )

    assert decision.coverage_decision == "undetermined"
    assert decision.fraud_risk == "low"
    assert decision.final_route == "human_review"
    assert decision.coherence_passed is True
    assert "unsupported_declared_coverage_rule" in decision.reason_codes


# ---------------------------------------------------------------------------
# 2. Full Routing Matrix (coverage x fraud combinations)
# ---------------------------------------------------------------------------


def test_router_not_covered_low_routes_automatic():
    pkg, cov, fraud, store = _make_not_covered_collision_only_case()
    assert cov.decision == "not_covered"
    assert fraud.risk == "low"

    decision = DecisionRouter().assemble_and_route(
        claim_id="CLM-NC-001",
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )
    assert decision.coverage_decision == "not_covered"
    assert decision.fraud_risk == "low"
    assert decision.final_route == "automatic"
    assert decision.eligible_amount_eur is None
    assert "C-02" in decision.all_clause_ids


def test_router_not_covered_high_routes_fraud_review_preserving_not_covered():
    pkg, cov, _, store = _make_not_covered_collision_only_case()
    high_fraud = ClaimFraudAssessment(
        claim_id="CLM-NC-001",
        level="full",
        risk="high",
        signals=(
            FraudSignal(
                signal_id="fs-verified-1",
                rule_id="l2-c04-date-contradiction",
                kind="material_contradiction",
                severity="high",
                description="Verified material contradiction (indicator, not proof of fraud).",
                clause_ids=("C-04",),
                evidence_ids=("ev-form-incident-date",),
                source_refs=("claims.json#date",),
            ),
        ),
        applicable_clause_ids=("C-04",),
        supporting_evidence_ids=("ev-form-incident-date",),
        investigation_recommended=True,
        escalation_required=True,
        explanation="Verified high fraud signal.",
    )
    decision = DecisionRouter().assemble_and_route(
        claim_id="CLM-NC-001",
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=high_fraud,
        evidence_store=store,
    )
    assert decision.final_route == "fraud_review"
    assert decision.coverage_decision == "not_covered"
    assert decision.fraud_risk == "high"
    assert decision.recommended_action == "hold_denial_and_refer_to_fraud_review"


def test_router_covered_high_routes_fraud_review_preserving_covered():
    claim, pkg, cov, _, store, _ = _run_synthetic_components("CLM-SYN-001")
    high_fraud = ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="full",
        risk="high",
        signals=(
            FraudSignal(
                signal_id="fs-verified-2",
                rule_id="l2-c04-amount-contradiction",
                kind="material_contradiction",
                severity="high",
                description="Verified material contradiction on covered claim.",
                clause_ids=("C-04",),
                evidence_ids=("ev-form-declared-amount", "ev-pdf-estimate-amount"),
            ),
        ),
        applicable_clause_ids=("C-04",),
        supporting_evidence_ids=("ev-form-declared-amount", "ev-pdf-estimate-amount"),
        investigation_recommended=True,
        escalation_required=True,
        explanation="Verified high fraud signal on covered claim.",
    )
    decision = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=high_fraud,
        evidence_store=store,
    )
    assert decision.final_route == "fraud_review"
    assert decision.coverage_decision == "covered"
    assert decision.fraud_risk == "high"
    assert decision.recommended_action == "hold_payment_and_refer_to_fraud_review"


def test_router_covered_medium_and_covered_unknown_route_human_review():
    claim, pkg, cov, _, store, _ = _run_synthetic_components("CLM-SYN-001")

    med_fraud = ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="full",
        risk="medium",
        signals=(
            FraudSignal(
                signal_id="fs-med-1",
                rule_id="l1_incident_near_inception",
                kind="temporal_anomaly",
                severity="medium",
                description="Near policy inception indicator.",
                evidence_ids=("ev-form-incident-date",),
            ),
        ),
        supporting_evidence_ids=("ev-form-incident-date",),
        investigation_recommended=True,
        escalation_required=True,
        explanation="Medium risk indicator.",
    )
    res_med = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=med_fraud,
        evidence_store=store,
    )
    assert res_med.coverage_decision == "covered"
    assert res_med.fraud_risk == "medium"
    assert res_med.final_route == "human_review"
    assert "fraud_risk_medium" in res_med.reason_codes

    unk_fraud = ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="full",
        risk="unknown",
        unknown_reasons=("Corroborating check blocked.",),
        investigation_recommended=False,
        escalation_required=True,
        explanation="Unknown fraud risk.",
    )
    res_unk = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=unk_fraud,
        evidence_store=store,
    )
    assert res_unk.coverage_decision == "covered"
    assert res_unk.fraud_risk == "unknown"
    assert res_unk.final_route == "human_review"
    assert "fraud_risk_unknown" in res_unk.reason_codes


# ---------------------------------------------------------------------------
# 3. Priority 1 Fail-Closed Provenance & Coherence Checks
# ---------------------------------------------------------------------------


def test_router_fails_closed_on_invalid_coverage_evidence_clause_or_policy_mismatch():
    claim, pkg, cov, fraud, store, _ = _run_synthetic_components("CLM-SYN-001")
    router = DecisionRouter()

    # Invalid evidence ID in CoverageAssessment -> human_review.
    bad_ev_cov = CoverageAssessment(
        **{**cov.model_dump(), "supporting_evidence_ids": ("ev-nonexistent",)}
    )
    res_bad_ev = router.assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=bad_ev_cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )
    assert res_bad_ev.final_route == "human_review"
    assert res_bad_ev.coherence_passed is False
    assert "coverage_provenance_invalid" in res_bad_ev.reason_codes
    assert "ev-nonexistent" not in res_bad_ev.evidence_ids

    # Invalid clause ID in CoverageAssessment -> human_review.
    bad_clause_cov = CoverageAssessment(
        **{**cov.model_dump(), "applicable_clause_ids": ("C-99",)}
    )
    res_bad_clause = router.assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=bad_clause_cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )
    assert res_bad_clause.final_route == "human_review"
    assert res_bad_clause.coherence_passed is False
    assert "C-99" not in res_bad_clause.all_clause_ids

    # Policy ID / revision mismatch -> human_review.
    mismatched_cov = CoverageAssessment(
        **{
            **cov.model_dump(),
            "policy_id": "POL-OTHER-999",
            "policy_source_revision": "src-sha256:0000000000000000",
        }
    )
    res_mismatch = router.assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=mismatched_cov,
        fraud_assessment=fraud,
        evidence_store=store,
    )
    assert res_mismatch.final_route == "human_review"
    assert res_mismatch.coherence_passed is False
    assert "policy_provenance_mismatch" in res_mismatch.reason_codes


def test_router_does_not_trust_unverified_high_fraud_signal_with_bad_provenance():
    claim, pkg, cov, _, store, _ = _run_synthetic_components("CLM-SYN-001")
    bad_high_fraud = ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="full",
        risk="high",
        signals=(
            FraudSignal(
                signal_id="fs-hallucinated",
                rule_id="l2-c04-date-contradiction",
                kind="material_contradiction",
                severity="high",
                description="Hallucinated citation must NOT trigger fraud_review.",
                clause_ids=("C-99",),
                evidence_ids=("ev-ghost-id",),
            ),
        ),
        applicable_clause_ids=("C-99",),
        supporting_evidence_ids=("ev-ghost-id",),
        investigation_recommended=True,
        escalation_required=True,
        explanation="Unverified high fraud.",
    )
    decision = DecisionRouter().assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=bad_high_fraud,
        evidence_store=store,
    )
    # Priority 1 overrides Priority 2 when high fraud provenance is invalid!
    assert decision.final_route == "human_review"
    assert decision.coherence_passed is False
    assert "fraud_provenance_invalid" in decision.reason_codes
    assert "ev-ghost-id" not in decision.evidence_ids
    assert "C-99" not in decision.all_clause_ids


def test_router_fails_closed_on_missing_assessments_and_failed_validation():
    claim, pkg, cov, fraud, store, analysis = _run_synthetic_components("CLM-SYN-001")
    router = DecisionRouter()

    for kwargs in (
        {"policy_package": None, "coverage_assessment": cov, "fraud_assessment": fraud, "evidence_store": store},
        {"policy_package": pkg, "coverage_assessment": None, "fraud_assessment": fraud, "evidence_store": store},
        {"policy_package": pkg, "coverage_assessment": cov, "fraud_assessment": None, "evidence_store": store},
        {"policy_package": pkg, "coverage_assessment": cov, "fraud_assessment": fraud, "evidence_store": None},
    ):
        res = router.assemble_and_route(claim_id=claim.claim_id, **kwargs)
        assert res.final_route == "human_review"
        assert res.coherence_passed is False
        assert "missing_required_assessment" in res.reason_codes

    # Failed FinalAnalysisResult -> Priority 1 human_review even if caller passed status="analyzed".
    failed_final = FinalAnalysisResult(
        claim_id=claim.claim_id,
        analysis=analysis,
        generator_output=GeneratorOutput(
            claim_id=claim.claim_id,
            incident_category=analysis.incident_category,
            relevance_assessments=analysis.relevance,
            consistency_findings=analysis.findings,
        ),
        reflection_output=ReflectionOutput(
            claim_id=claim.claim_id,
            decision="rejected",
            justification="Validation failed.",
            rejection_reason="Validation failed.",
            requires_human_review=True,
        ),
        reflection_decision="rejected",
        requires_human_review=True,
        validation_passed=False,
        validation_errors=["Validation failed."],
        total_metrics=AgentExecutionMetrics(),
    )
    res_fail = router.assemble_and_route(
        claim_id=claim.claim_id,
        policy_package=pkg,
        coverage_assessment=cov,
        fraud_assessment=fraud,
        evidence_store=store,
        final_analysis=failed_final,
        evidence_analysis_status="analyzed",
    )
    assert res_fail.final_route == "human_review"
    assert res_fail.evidence_analysis_status == "failed"
    assert res_fail.coherence_passed is False


def test_final_decision_model_immutability_extra_forbid_and_automatic_guards():
    with pytest.raises(ValidationError):
        CoherenceCheckResult(
            check_id="c1",
            passed=True,
            severity="info",
            message="ok",
            bogus=1,  # type: ignore[call-arg]
        )

    # Automatic route with fraud_risk != 'low' is structurally rejected.
    with pytest.raises(ValidationError, match="fraud_risk='low'"):
        FinalDecision(
            claim_id="CLM-1",
            coverage_decision="covered",
            coverage_determinacy="determinate",
            fraud_risk="unknown",
            fraud_assessment_level="full",
            evidence_analysis_status="analyzed",
            final_route="automatic",
            policy_id="POL-1",
            policy_source_revision="src-sha256:0123456789abcdef",
            policy_catalogue_revision="cat-1",
            policy_resolution_status="resolved",
            policy_validity_status="in_force",
            coherence_passed=True,
            recommended_action="approve",
            explanation="Invalid automatic with unknown fraud.",
        )

    # Automatic route with coherence_passed=False is structurally rejected.
    with pytest.raises(ValidationError, match="coherence_passed=True"):
        FinalDecision(
            claim_id="CLM-1",
            coverage_decision="covered",
            coverage_determinacy="determinate",
            fraud_risk="low",
            fraud_assessment_level="full",
            evidence_analysis_status="analyzed",
            final_route="automatic",
            policy_id="POL-1",
            policy_source_revision="src-sha256:0123456789abcdef",
            policy_catalogue_revision="cat-1",
            policy_resolution_status="resolved",
            policy_validity_status="in_force",
            coherence_passed=False,
            recommended_action="approve",
            explanation="Invalid automatic with failed coherence.",
        )
