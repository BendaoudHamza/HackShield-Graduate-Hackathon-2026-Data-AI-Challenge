"""Comprehensive unit and fixture tests for Milestone 3 (Fraud L1 & L2 Assessment)."""

from __future__ import annotations

import inspect
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.coverage import evaluate_evidence_sufficiency
from vericlaim.fraud import (
    ClaimFraudAssessment,
    FraudCheckRecord,
    FraudSignal,
    evaluate_fraud_l1,
    evaluate_fraud_l2,
)
from vericlaim.ingestion import build_evidence_store, load_sample_claim, load_synthetic_claim
from vericlaim.policy import PolicyService
from vericlaim.schemas.agent_contracts import (
    FinalAnalysisResult,
    GeneratorOutput,
    ReflectionOutput,
)
from vericlaim.schemas.analysis import AgentExecutionMetrics
from vericlaim.schemas.claim import AttachmentRef
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment as LegacyStoreFraudAssessment,
)
from vericlaim.schemas.multimodal_contracts import PDFAnalysisOutput

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"
SAMPLE_CLAIM_PATH = REPO_ROOT / "data" / "sample-claim" / "claim.json"


# ---------------------------------------------------------------------------
# 1. Fraud Level 1 — Basic deterministic screening
# ---------------------------------------------------------------------------


def test_l1_sample_claim_with_declared_at_and_missing_effective_dates():
    claim = load_sample_claim(SAMPLE_CLAIM_PATH)
    store = build_evidence_store(claim)
    res = evaluate_fraud_l1(claim, evidence_store=store)

    assert res.level == "basic"
    assert res.risk == "low"
    assert res.score is None
    assert res.signals == ()
    assert res.escalation_required is False
    checks_by_id = {c.check_id: c for c in res.checks}
    assert checks_by_id["l1_form_temporal_consistency"].status == "completed_clear"
    assert checks_by_id["l1_policy_temporal_proximity"].status == "unavailable_optional"
    assert any("effective_from" in lim for lim in res.limitations)


def test_l1_missing_optional_declared_at_does_not_force_unknown_or_high():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    assert claim.declared_at is None
    store = build_evidence_store(claim)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)

    res = evaluate_fraud_l1(claim, policy_package=pkg, evidence_store=store)
    assert res.risk == "low"
    assert res.unknown_reasons == ()
    assert any("declared_at" in lim for lim in res.limitations)


def test_l1_near_inception_and_declared_before_incident_and_reporting_delay():
    claim = load_sample_claim(SAMPLE_CLAIM_PATH)
    # 1. Declared before incident date -> form inconsistency signal (medium).
    impossible = claim.model_copy(
        update={"declared_at": datetime(2026, 11, 15, 9, 0, tzinfo=timezone.utc)}
    )
    res_before = evaluate_fraud_l1(impossible)
    assert res_before.risk == "medium"
    assert any(s.rule_id == "l1_declared_before_incident" for s in res_before.signals)

    # 2. Reporting delay above explicit threshold -> temporal anomaly.
    delayed = claim.model_copy(
        update={"declared_at": datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)}
    )
    res_delay = evaluate_fraud_l1(delayed, max_reporting_delay_days=10)
    assert res_delay.risk == "medium"
    assert any(s.rule_id == "l1_reporting_delay_exceeded" for s in res_delay.signals)

    # 3. Near policy inception (2 days after effective_from=2026-06-01).
    syn3 = load_synthetic_claim("CLM-SYN-003", CLAIMS_PATH, POLICIES_PATH)
    near_inception = syn3.model_copy(
        update={"incident": syn3.incident.model_copy(update={"incident_date": date(2026, 6, 3)})}
    )
    pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 6, 3))
    res_inc = evaluate_fraud_l1(near_inception, policy_package=pkg, inception_proximity_days=7)
    assert res_inc.risk == "medium"
    assert any(s.rule_id == "l1_incident_near_inception" for s in res_inc.signals)


def test_l1_duplicate_artifact_hashes_detected(tmp_path: Path):
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    # A. Explicit hash map with duplicate digest across two attachments.
    res_map = evaluate_fraud_l1(
        claim,
        artifact_hashes={"img-1.svg": "a" * 64, "img-2.svg": "a" * 64},
    )
    assert res_map.risk == "medium"
    assert any(s.kind == "duplicate_artifact" for s in res_map.signals)

    # B. Actual identical files on disk.
    f1 = tmp_path / "photo-a.svg"
    f2 = tmp_path / "photo-b.svg"
    f1.write_text("<svg><text>same</text></svg>", encoding="utf-8")
    f2.write_text("<svg><text>same</text></svg>", encoding="utf-8")
    dup_claim = claim.model_copy(
        update={
            "attachments": [
                AttachmentRef(
                    attachment_type="image",
                    original_path="photo-a.svg",
                    resolved_path=f1,
                    exists=True,
                    filename="photo-a.svg",
                ),
                AttachmentRef(
                    attachment_type="image",
                    original_path="photo-b.svg",
                    resolved_path=f2,
                    exists=True,
                    filename="photo-b.svg",
                ),
            ]
        }
    )
    res_disk = evaluate_fraud_l1(dup_claim)
    assert res_disk.risk == "medium"
    assert any(s.rule_id == "l1_duplicate_artifact_hash" for s in res_disk.signals)


def test_l1_form_internal_anomalies_detected():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    # Type says collision while description explicitly negates collision.
    conflict_claim = claim.model_copy(
        update={
            "incident": claim.incident.model_copy(
                update={"incident_type": "collision", "description": "Engine breakdown without a collision."}
            )
        }
    )
    res_conflict = evaluate_fraud_l1(conflict_claim)
    assert res_conflict.risk == "medium"
    assert any(s.rule_id == "l1_form_type_vs_description_conflict" for s in res_conflict.signals)

    # 0 EUR declared while description reports major damage.
    zero_major = claim.model_copy(
        update={
            "declared_amount_eur": 0.0,
            "incident": claim.incident.model_copy(
                update={"description": "Major structural collision damage to left side."}
            ),
        }
    )
    res_zero = evaluate_fraud_l1(zero_major)
    assert res_zero.risk == "medium"
    assert any(s.rule_id == "l1_zero_amount_with_major_damage_description" for s in res_zero.signals)


# ---------------------------------------------------------------------------
# 2. Fraud Level 2 — Synthetic scenarios (CLM-SYN-001..004) & semantics
# ---------------------------------------------------------------------------


def test_l2_syn_001_clean_collision_is_low_risk():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    reqs = evaluate_evidence_sufficiency(pkg, analysis.evidence_store, analysis)
    l1 = evaluate_fraud_l1(claim, policy_package=pkg, evidence_store=analysis.evidence_store)

    l2 = evaluate_fraud_l2(
        analysis.evidence_store,
        analysis,
        evaluated_requirements=reqs,
        l1_assessment=l1,
        policy_package=pkg,
    )
    assert l2.level == "full"
    assert l2.risk == "low"
    assert l2.signals == ()
    assert l2.unknown_reasons == ()
    assert l2.escalation_required is False


def test_l2_syn_002_missing_and_uncorroborated_evidence_is_unknown_not_fraud():
    claim = load_synthetic_claim("CLM-SYN-002", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    reqs = evaluate_evidence_sufficiency(pkg, analysis.evidence_store, analysis)

    l2 = evaluate_fraud_l2(
        analysis.evidence_store,
        analysis,
        evaluated_requirements=reqs,
        policy_package=pkg,
    )
    assert l2.risk == "unknown"
    assert l2.signals == ()
    assert l2.unknown_reasons
    assert l2.investigation_recommended is False
    # Standalone call without evaluated_requirements also yields unknown (never high, never low).
    l2_standalone = evaluate_fraud_l2(analysis.evidence_store, analysis, policy_package=pkg)
    assert l2_standalone.risk == "unknown"


def test_l2_syn_003_verified_material_contradictions_is_high_risk_citing_c04():
    claim = load_synthetic_claim("CLM-SYN-003", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    reqs = evaluate_evidence_sufficiency(pkg, analysis.evidence_store, analysis)

    l2 = evaluate_fraud_l2(
        analysis.evidence_store,
        analysis,
        evaluated_requirements=reqs,
        policy_package=pkg,
    )
    assert l2.risk == "high"
    assert l2.escalation_required is True
    assert l2.investigation_recommended is True
    assert "C-04" in l2.applicable_clause_ids
    rule_ids = {s.rule_id for s in l2.signals}
    assert "l2-c04-date-contradiction" in rule_ids
    assert "l2-c04-amount-contradiction" in rule_ids
    for sig in l2.signals:
        assert sig.evidence_ids
        assert "not proof of fraud" in sig.description.lower()


def test_l2_syn_004_not_applicable_bodywork_estimate_does_not_create_signals_and_risk_is_low():
    claim = load_synthetic_claim("CLM-SYN-004", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    reqs = evaluate_evidence_sufficiency(pkg, analysis.evidence_store, analysis)
    l1 = evaluate_fraud_l1(claim, policy_package=pkg, evidence_store=analysis.evidence_store)

    l2 = evaluate_fraud_l2(
        analysis.evidence_store,
        analysis,
        evaluated_requirements=reqs,
        l1_assessment=l1,
        policy_package=pkg,
    )
    assert l2.risk == "low"
    assert l2.signals == ()
    assert l2.unknown_reasons == ()
    assert l2.escalation_required is False


def test_l2_moderate_amount_gap_is_medium_non_material_not_high():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    # 2400 vs 1850 EUR -> ~29.7% gap (between 20% and 50% -> ambiguous moderate gap).
    mod_claim = claim.model_copy(update={"declared_amount_eur": 2400.0})
    store = build_evidence_store(mod_claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(mod_claim.policy.policy_id, mod_claim.incident.incident_date)

    l2 = evaluate_fraud_l2(analysis.evidence_store, analysis, policy_package=pkg)
    assert l2.risk == "medium"
    assert any(s.kind == "non_material_inconsistency" for s in l2.signals)
    assert all(s.severity != "high" for s in l2.signals)


def test_l2_uncertain_evidence_and_failed_validation_preserve_unknown_not_fraud():
    store = EvidenceStore(
        claim_id="CLM-UNC",
        domain="auto",
        evidences=[
            Evidence(
                evidence_id="ev-form-incident-description",
                source_type="form",
                source_ref="claims.json#desc",
                claim="Collision reported.",
                confidence=1.0,
                attributes={"incident_type": "collision", "description": "Impact on door."},
            ),
            Evidence(
                evidence_id="ev-image-blurry",
                source_type="image",
                source_ref="blurry.svg#unknown",
                claim="Blurry unreadable zone.",
                confidence=0.4,
                attributes={"zone": "zone non identifiee", "damage_detected": None, "severity": "unknown"},
            ),
        ],
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )
    analysis = analyze_evidence_consistency(store)
    l2_unc = evaluate_fraud_l2(analysis.evidence_store, analysis)
    assert l2_unc.risk == "unknown"
    assert l2_unc.signals == ()

    # Failed upstream validation -> unknown (technical failure is not fraud).
    failed_final = FinalAnalysisResult(
        claim_id="CLM-UNC",
        analysis=analysis,
        generator_output=GeneratorOutput(
            claim_id="CLM-UNC",
            incident_category=analysis.incident_category,
            relevance_assessments=analysis.relevance,
            consistency_findings=analysis.findings,
        ),
        reflection_output=ReflectionOutput(
            claim_id="CLM-UNC",
            decision="rejected",
            justification="Rejected due to structural defect.",
            rejection_reason="Rejected due to structural defect.",
            requires_human_review=True,
        ),
        reflection_decision="rejected",
        requires_human_review=True,
        validation_passed=False,
        validation_errors=["Rejected due to structural defect."],
        total_metrics=AgentExecutionMetrics(),
    )
    l2_fail = evaluate_fraud_l2(analysis.evidence_store, analysis, final_analysis=failed_final)
    assert l2_fail.risk == "unknown"
    assert l2_fail.signals == ()


def test_l2_document_manipulation_metadata_raises_signal():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)

    tampered_pdf = PDFAnalysisOutput(
        source_ref="repair-estimate.pdf",
        document_type="repair_estimate",
        confidence=0.95,
        status="extracted",
        parser_name="forensic-parser",
        parser_version="1.0.0",
        extraction_metadata={
            "manipulation_detected": True,
            "forensic_flags": ["modified_amount_layer"],
        },
    )
    l2 = evaluate_fraud_l2(
        analysis.evidence_store,
        analysis,
        policy_package=pkg,
        pdf_outputs=[tampered_pdf],
    )
    assert l2.risk == "high"
    assert any(s.kind == "document_manipulation" for s in l2.signals)


# ---------------------------------------------------------------------------
# 3. Independence from CoverageAssessment & contract integrity
# ---------------------------------------------------------------------------


def test_fraud_engine_cannot_accept_coverage_assessment_and_flags_contradictory_mechanical_claim():
    # Structural API proof: neither L1 nor L2 accepts CoverageAssessment.
    assert "coverage_assessment" not in inspect.signature(evaluate_fraud_l1).parameters
    assert "coverage_assessment" not in inspect.signature(evaluate_fraud_l2).parameters

    # Behavioral proof: a non-covered mechanical failure WITH a RELEVANT contradictory
    # mechanical repair estimate still produces high fraud risk!
    store = EvidenceStore(
        claim_id="CLM-MECH-FRAUD",
        domain="auto",
        evidences=[
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claims.json#date",
                claim="Incident date 2026-11-25.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-25"},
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
                claim="Declared 6000 EUR.",
                confidence=1.0,
                attributes={"declared_amount_eur": 6000.0},
            ),
            Evidence(
                evidence_id="ev-pdf-estimate-zone",
                source_type="pdf",
                source_ref="mech-estimate.txt#Zone",
                claim="Engine block replacement.",
                confidence=0.99,
                attributes={"damaged_zone": "moteur et transmission"},
            ),
            Evidence(
                evidence_id="ev-pdf-estimate-date",
                source_type="pdf",
                source_ref="mech-estimate.txt#Date",
                claim="Estimate dated 2026-11-10.",
                confidence=0.99,
                attributes={"estimate_date": "2026-11-10"},
            ),
            Evidence(
                evidence_id="ev-pdf-estimate-amount",
                source_type="pdf",
                source_ref="mech-estimate.txt#Amount",
                claim="Estimate 1500 EUR.",
                confidence=0.99,
                attributes={"amount_eur": 1500.0},
            ),
        ],
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )
    analysis = analyze_evidence_consistency(store)
    l2 = evaluate_fraud_l2(analysis.evidence_store, analysis)
    assert l2.risk == "high"
    assert "C-04" in l2.applicable_clause_ids


def test_legacy_projection_and_strict_model_invariants():
    claim = load_synthetic_claim("CLM-SYN-002", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    l2 = evaluate_fraud_l2(analysis.evidence_store, analysis)

    projected = l2.to_store_fraud_assessment()
    assert isinstance(projected, LegacyStoreFraudAssessment)
    assert projected.score == 0.0
    assert any("unknown" in s.lower() for s in projected.signals)

    # Immutability & extra="forbid".
    with pytest.raises(ValidationError):
        l2.risk = "low"  # type: ignore[misc]

    with pytest.raises(ValidationError):
        FraudSignal(
            signal_id="fs-test",
            rule_id="r1",
            kind="material_contradiction",
            severity="high",
            description="Missing evidence IDs must fail.",
            evidence_ids=(),
        )

    with pytest.raises(ValidationError):
        FraudCheckRecord(
            check_id="c1",
            status="completed_clear",
            mandatory=True,
            detail="ok",
            unexpected="no",  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError, match="high-severity"):
        ClaimFraudAssessment(
            claim_id="CLM-1",
            level="full",
            risk="high",
            signals=(),
            investigation_recommended=True,
            escalation_required=True,
            explanation="Invalid high without signal.",
        )
