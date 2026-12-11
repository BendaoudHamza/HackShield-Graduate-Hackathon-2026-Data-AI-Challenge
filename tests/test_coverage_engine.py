"""Comprehensive unit and fixture tests for Milestone 2 (Deterministic CoverageEngine)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.coverage import (
    BlockingUnknown,
    CoverageAssessment,
    CoverageEngine,
    CoverageValidationError,
    DeductibleComputation,
    EvaluatedRequirement,
    RuleEvaluationTrace,
    TriBool,
    check_outcome_invariance,
    evaluate_evidence_sufficiency,
    from_optional_bool,
    tri_and,
    tri_not,
    tri_or,
    validate_assessment_provenance,
)
from vericlaim.ingestion import build_evidence_store, load_sample_claim, load_synthetic_claim
from vericlaim.policy import (
    CATALOGUE_REVISION,
    DEFAULT_CONTRACT_PATH,
    DEFAULT_POLICIES_PATH,
    EndorsementRule,
    EvidenceRequirement,
    PolicyCatalogEntry,
    PolicyCatalogue,
    PolicyService,
    parse_policy_contract,
)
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
    FraudAssessment,
)
from vericlaim.schemas.multimodal_contracts import PDFAnalysisOutput

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"
SAMPLE_CLAIM_PATH = REPO_ROOT / "data" / "sample-claim" / "claim.json"


def _make_store(
    *,
    claim_id: str = "CLM-TEST-001",
    evidences: list[Evidence],
    issues: list[str] | None = None,
) -> EvidenceStore:
    issue_list = list(issues or [])
    return EvidenceStore(
        claim_id=claim_id,
        domain="auto",
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(
            status="ambiguous" if issue_list else "consistent",
            issues=issue_list,
        ),
    )


def _form_evidences(
    *,
    incident_date: str = "2026-11-17",
    incident_type: str | None = "collision",
    description: str = "Lateral impact on left side while parking.",
    declared_amount_eur: float = 1850.0,
    policy_id: str = "POL-SYN-AUTO-003",
    coverages: list[str] | None = None,
    deductible_eur: float = 750.0,
    extra_desc_attrs: dict | None = None,
) -> list[Evidence]:
    desc_attrs: dict = {"description": description}
    if incident_type is not None:
        desc_attrs["incident_type"] = incident_type
    if extra_desc_attrs:
        desc_attrs.update(extra_desc_attrs)
    return [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref="claims.json#incident/date",
            claim=f"Incident date declared as {incident_date}.",
            confidence=1.0,
            attributes={"incident_date": incident_date},
        ),
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref="claims.json#incident/description",
            claim=f"Incident description: {description}",
            confidence=1.0,
            attributes=desc_attrs,
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref="claims.json#estimated_amount_eur",
            claim=f"Declared amount is {declared_amount_eur:g} EUR.",
            confidence=1.0,
            attributes={"declared_amount_eur": declared_amount_eur},
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=f"policies.json#{policy_id}",
            claim=f"Policy {policy_id} coverages.",
            confidence=1.0,
            attributes={
                "policy_id": policy_id,
                "coverages": coverages or ["collision_damage"],
                "deductible_eur": deductible_eur,
            },
        ),
    ]


def _estimate_evidences(
    *,
    amount_eur: float = 1850.0,
    estimate_date: str = "2026-11-18",
    damaged_zone: str = "aile avant gauche et portiere avant gauche",
    reference: str = "DEV-001",
) -> list[Evidence]:
    return [
        Evidence(
            evidence_id="ev-pdf-estimate-reference",
            source_type="pdf",
            source_ref="repair-estimate.txt#Reference",
            claim=f"Estimate ref {reference}.",
            confidence=0.99,
            attributes={"reference": reference, "document_format": "text"},
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-zone",
            source_type="pdf",
            source_ref="repair-estimate.txt#Zone",
            claim=f"Damaged zone: {damaged_zone}.",
            confidence=0.99,
            attributes={"damaged_zone": damaged_zone, "document_format": "text"},
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            source_ref="repair-estimate.txt#Montant total TTC",
            claim=f"Estimate total {amount_eur:g} EUR.",
            confidence=0.99,
            attributes={"amount_eur": amount_eur, "document_format": "text"},
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-date",
            source_type="pdf",
            source_ref="repair-estimate.txt#Date du devis",
            claim=f"Estimate date {estimate_date}.",
            confidence=0.99,
            attributes={"estimate_date": estimate_date, "document_format": "text"},
        ),
    ]


# ---------------------------------------------------------------------------
# 1. Kleene three-valued logic & outcome invariance
# ---------------------------------------------------------------------------


def test_kleene_three_valued_logic_truth_tables():
    T, F, U = TriBool.TRUE, TriBool.FALSE, TriBool.UNKNOWN

    assert tri_and(T, T) is T
    assert tri_and(T, U) is U
    assert tri_and(U, T) is U
    assert tri_and(F, U) is F
    assert tri_and(U, F) is F
    assert tri_and(F, T) is F
    assert tri_and(U, U) is U

    assert tri_or(T, U) is T
    assert tri_or(U, T) is T
    assert tri_or(F, U) is U
    assert tri_or(U, F) is U
    assert tri_or(F, F) is F
    assert tri_or(U, U) is U

    assert tri_not(T) is F
    assert tri_not(F) is T
    assert tri_not(U) is U

    assert from_optional_bool(True) is T
    assert from_optional_bool(False) is F
    assert from_optional_bool(None) is U


def test_outcome_invariance_and_sensitivity():
    # Policy not in force dominates unknown damage consistency -> invariant not_covered.
    inv = check_outcome_invariance(
        {"policy_in_force": TriBool.FALSE, "damage_consistent": TriBool.UNKNOWN},
        lambda a: "covered" if (a["policy_in_force"] and a["damage_consistent"]) else "not_covered",
    )
    assert inv.is_invariant is True
    assert inv.invariant_outcome == "not_covered"
    assert inv.possible_outcomes == ("not_covered",)
    assert inv.unknown_predicates == ("damage_consistent",)
    assert inv.sensitive_predicates == ()
    assert inv.assignments_evaluated == 2
    assert inv.exhaustive is True

    # Policy in force + unknown damage consistency -> outcome-sensitive.
    sens = check_outcome_invariance(
        {"policy_in_force": TriBool.TRUE, "damage_consistent": TriBool.UNKNOWN},
        lambda a: "covered" if (a["policy_in_force"] and a["damage_consistent"]) else "not_covered",
    )
    assert sens.is_invariant is False
    assert sens.invariant_outcome is None
    assert sens.possible_outcomes == ("covered", "not_covered")
    assert sens.sensitive_predicates == ("damage_consistent",)

    # Exceeding max_unknown_predicates fails safely to non-invariant, non-exhaustive.
    capped = check_outcome_invariance(
        {f"p{i}": TriBool.UNKNOWN for i in range(4)},
        lambda a: "not_covered",
        max_unknown_predicates=2,
    )
    assert capped.is_invariant is False
    assert capped.exhaustive is False
    assert capped.assignments_evaluated == 0


# ---------------------------------------------------------------------------
# 2. C-01 — Collision damage coverage
# ---------------------------------------------------------------------------


def test_c01_covered_collision_within_dates_and_consistent_damage_syn_001():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)

    policy_pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    engine = CoverageEngine()
    assessment = engine.evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.stage == "final"
    assert assessment.decision == "covered"
    assert assessment.determinacy == "determinate"
    assert assessment.policy_id == "POL-SYN-AUTO-001"
    assert assessment.policy_validity_status == "in_force"
    assert "C-01" in assessment.applicable_clause_ids
    assert "C-05" in assessment.applicable_clause_ids
    assert assessment.blocking_unknowns == ()
    assert assessment.deductible is not None
    assert assessment.deductible.eligible_repair_amount_eur == 1850.0
    assert assessment.deductible.deductible_eur == 300.0
    assert assessment.deductible.payable_amount_eur == 1550.0
    assert assessment.deductible.supporting_evidence_ids == ("ev-pdf-estimate-amount",)
    # Ungrounded coverages (theft, glass) do not block outcome-invariant C-01 covered,
    # and remain transparently recorded in limitations.
    assert any("theft" in lim for lim in assessment.limitations)
    assert any("glass" in lim for lim in assessment.limitations)


def test_c01_collision_outside_policy_dates_is_not_covered_even_with_unknown_damage():
    store = _make_store(
        claim_id="CLM-OOD-001",
        evidences=_form_evidences(
            incident_date="2026-05-01",
            policy_id="POL-SYN-AUTO-003",
        ),
        issues=["No repair estimate attachment provided."],
    )
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 5, 1))
    assert policy_pkg.validity_status == "not_in_force"

    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)
    assert assessment.decision == "not_covered"
    assert assessment.determinacy == "determinate"
    assert assessment.deductible is None
    assert "outside_policy_effective_dates" in assessment.reason_codes
    assert "C-01" in assessment.applicable_clause_ids


def test_c01_material_contradiction_yields_undetermined_not_exclusion_syn_003():
    claim = load_synthetic_claim("CLM-SYN-003", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    assert analysis.evidence_store.consistency.status == "inconsistent"

    policy_pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert assessment.determinacy == "indeterminate"
    assert assessment.deductible is None
    assert "C-01" in assessment.applicable_clause_ids
    assert "C-04" in assessment.applicable_clause_ids
    assert "material_contradiction_prevents_c01_consistency" in assessment.reason_codes
    assert any(u.predicate_name == "reported_damage_consistent" for u in assessment.blocking_unknowns)


def test_c01_uncertain_damage_evidence_yields_undetermined():
    store = _make_store(
        claim_id="CLM-UNC-001",
        evidences=[
            *_form_evidences(policy_id="POL-SYN-AUTO-003"),
            Evidence(
                evidence_id="ev-image-blurry",
                source_type="image",
                source_ref="blurry.svg#unknown",
                claim="Ambiguous visual image with unidentifiable zone.",
                confidence=0.45,
                attributes={"zone": "zone non identifiee", "damage_detected": None, "severity": "unknown"},
            ),
        ],
    )
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 17))
    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert assessment.determinacy == "indeterminate"
    assert assessment.deductible is None


def test_c01_missing_or_uncorroborated_damage_evidence_syn_002():
    claim = load_synthetic_claim("CLM-SYN-002", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)

    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert assessment.determinacy == "indeterminate"
    assert assessment.deductible is None
    assert "C-03" in assessment.applicable_clause_ids
    reqs = {r.requirement_id: r for r in assessment.evaluated_requirements}
    # Front bumper SVG was submitted with damage_detected=False -> 'present', NOT 'missing' or 'unusable'.
    assert reqs["req-c03-reasonable-damage-evidence"].status == "present"
    assert reqs["req-c03-reasonable-damage-evidence"].blocks_decision is True


def test_c01_missing_policy_validity_dates_sample_claim_yields_undetermined():
    claim = load_sample_claim(SAMPLE_CLAIM_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve(
        claim.policy.policy_id,
        claim.incident.incident_date,
        inline_policy=claim.policy,
    )
    assert policy_pkg.validity_status == "unknown"

    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert assessment.determinacy == "indeterminate"
    assert assessment.policy_validity_status == "unknown"
    assert assessment.deductible is None
    assert "policy_validity_unknown" in assessment.reason_codes
    assert any(u.predicate_name == "policy_in_force" for u in assessment.blocking_unknowns)


def test_unresolved_policy_and_failed_upstream_validation_yield_undetermined():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    engine = CoverageEngine()

    not_found_pkg = PolicyService().resolve("POL-UNKNOWN", claim.incident.incident_date)
    res_nf = engine.evaluate(not_found_pkg, analysis.evidence_store, analysis)
    assert res_nf.decision == "undetermined"
    assert "policy_not_found" in res_nf.reason_codes

    valid_pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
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
            justification="Structural defect detected.",
            rejection_reason="Structural defect detected.",
            requires_human_review=True,
        ),
        reflection_decision="rejected",
        requires_human_review=True,
        validation_passed=False,
        validation_errors=["Structural defect detected."],
        total_metrics=AgentExecutionMetrics(),
    )
    res_failed = engine.evaluate(
        valid_pkg, analysis.evidence_store, analysis, final_analysis=failed_final
    )
    assert res_failed.decision == "undetermined"
    assert "evidence_validation_failed" in res_failed.reason_codes

    with pytest.raises(NotImplementedError):
        engine.evaluate(valid_pkg, analysis.evidence_store, analysis, stage="preliminary")


# ---------------------------------------------------------------------------
# 3. C-02 — Mechanical failure exclusion (exact scope & causation)
# ---------------------------------------------------------------------------


def test_c02_mechanical_failure_without_insured_collision_under_collision_only_policy():
    store = _make_store(
        claim_id="CLM-MECH-NO-COLL",
        evidences=_form_evidences(
            incident_date="2026-11-20",
            incident_type="mechanical_failure",
            description="Engine failure without a collision.",
            policy_id="POL-SYN-AUTO-003",
            coverages=["collision_damage"],
            deductible_eur=750.0,
        ),
    )
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 20))

    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "not_covered"
    assert assessment.determinacy == "determinate"
    assert assessment.deductible is None
    assert "C-02" in assessment.applicable_clause_ids
    assert "excluded_mechanical_failure_without_collision" in assessment.reason_codes
    excl_traces = [t for t in assessment.rule_trace if t.rule_type == "exclusion"]
    assert len(excl_traces) == 1
    assert excl_traces[0].result is TriBool.TRUE
    assert excl_traces[0].status == "triggered"


def test_c02_mechanical_failure_caused_by_insured_collision_is_not_excluded():
    store = _make_store(
        claim_id="CLM-MECH-FROM-COLL",
        evidences=[
            *_form_evidences(
                incident_date="2026-11-20",
                incident_type="mechanical_failure",
                description="Engine radiator failure caused by front collision with barrier.",
                declared_amount_eur=2200.0,
                policy_id="POL-SYN-AUTO-003",
                coverages=["collision_damage"],
                deductible_eur=750.0,
                extra_desc_attrs={"caused_by_collision": True},
            ),
            *_estimate_evidences(
                amount_eur=2200.0,
                estimate_date="2026-11-21",
                damaged_zone="pare-chocs avant et radiateur moteur",
            ),
        ],
    )
    # Build consistent analysis manually or via deterministic analyzer (radiator + bumper -> collision).
    analysis = analyze_evidence_consistency(store)
    # Ensure estimate evidences are treated as relevant for this collision-caused failure test.
    relevant_analysis = analysis.model_copy(
        update={
            "incident_category": "collision",
            "relevance": [
                r.model_copy(update={"status": "relevant"}) if r.evidence_id.startswith("ev-pdf-") else r
                for r in analysis.relevance
            ],
            "findings": [
                f.model_copy(
                    update={
                        "outcome": "consistent",
                        "evidence_ids": ["ev-form-incident-description", "ev-pdf-estimate-zone"],
                        "excluded_evidence_ids": [],
                    }
                )
                if f.check == "incident_vs_estimate_damage"
                else f
                for f in analysis.findings
            ],
        }
    )
    policy_pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 20))
    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, relevant_analysis)

    assert assessment.decision == "covered"
    assert assessment.determinacy == "determinate"
    excl_traces = [t for t in assessment.rule_trace if t.rule_type == "exclusion"]
    assert excl_traces[0].result is TriBool.FALSE
    assert excl_traces[0].status == "not_triggered"
    assert assessment.deductible is not None
    assert assessment.deductible.payable_amount_eur == 1450.0


def test_c02_mechanical_failure_with_unknown_causation_does_not_exclude():
    store = _make_store(
        claim_id="CLM-MECH-UNK-CAUSE",
        evidences=_form_evidences(
            incident_date="2026-11-20",
            incident_type="mechanical_failure",
            description="Engine failure reported on highway.",
            policy_id="POL-SYN-AUTO-003",
            coverages=["collision_damage"],
            deductible_eur=750.0,
        ),
    )
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 20))

    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert assessment.determinacy == "indeterminate"
    assert "causation_unknown" in assessment.reason_codes
    excl_traces = [t for t in assessment.rule_trace if t.rule_type == "exclusion"]
    assert excl_traces[0].result is TriBool.UNKNOWN
    assert excl_traces[0].status == "unknown"


def test_endorsement_overriding_c02_is_traced():
    clauses, contract_ref, contract_sha = parse_policy_contract(DEFAULT_CONTRACT_PATH)
    entry = PolicyCatalogEntry(
        policy_id="POL-END-001",
        product="auto-custom",
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        raw_coverages=("collision_damage",),
        deductible_eur=300.0,
        source_ref="custom#POL-END-001",
        endorsements=(
            EndorsementRule(
                endorsement_id="end-mechanical-override",
                effect="override_exclusion",
                target_coverages=("collision_damage",),
                overrides_exclusion_ids=("excl-c02-mechanical-failure-without-collision",),
                clause_ids=("C-02",),
                description="Synthetic endorsement overriding C-02 exclusion for testing.",
            ),
        ),
    )
    catalogue = PolicyCatalogue(
        entries=(entry,),
        clauses=clauses,
        policy_source_ref="custom",
        policy_source_sha256=None,
        contract_source_ref=contract_ref,
        contract_source_sha256=contract_sha,
    )
    pkg = PolicyService(catalogue).resolve("POL-END-001", date(2026, 11, 20))
    store = _make_store(
        claim_id="CLM-END-TEST",
        evidences=_form_evidences(
            incident_date="2026-11-20",
            incident_type="mechanical_failure",
            description="Engine failure without a collision.",
            policy_id="POL-END-001",
            coverages=["collision_damage"],
            deductible_eur=300.0,
        ),
    )
    analysis = analyze_evidence_consistency(store)
    assessment = CoverageEngine().evaluate(pkg, analysis.evidence_store, analysis)

    end_traces = [t for t in assessment.rule_trace if t.rule_type == "endorsement"]
    excl_traces = [t for t in assessment.rule_trace if t.rule_type == "exclusion"]
    assert len(end_traces) == 1
    assert end_traces[0].status == "triggered"
    assert excl_traces[0].result is TriBool.FALSE
    assert excl_traces[0].status == "not_triggered"


# ---------------------------------------------------------------------------
# 4. C-03 — Evidence sufficiency (alternatives, missing, unusable, optional, non-triggered)
# ---------------------------------------------------------------------------


def test_c03_satisfied_by_image_alternative_without_repair_estimate():
    store = _make_store(
        claim_id="CLM-IMG-ONLY",
        evidences=[
            *_form_evidences(
                incident_date="2026-11-17",
                incident_type="collision",
                description="Lateral impact on left door while parking.",
                policy_id="POL-SYN-AUTO-003",
                coverages=["collision_damage"],
                deductible_eur=750.0,
            ),
            Evidence(
                evidence_id="ev-image-damage-left-side",
                source_type="image",
                source_ref="damage-left-side.svg#portiere-avant-gauche",
                claim="Visible moderate damage on left front door.",
                confidence=0.9,
                attributes={
                    "zone": "portiere avant gauche",
                    "damage_detected": True,
                    "severity": "moderate",
                },
            ),
        ],
        issues=["No repair estimate attachment provided."],
    )
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 17))
    assessment = CoverageEngine().evaluate(pkg, analysis.evidence_store, analysis)

    reqs = {r.requirement_id: r for r in assessment.evaluated_requirements}
    assert reqs["req-c03-incident-description"].status == "satisfied"
    assert reqs["req-c03-reasonable-damage-evidence"].status == "satisfied_by_alternative"
    assert (
        reqs["req-c03-reasonable-damage-evidence"].satisfied_by_alternative_kind
        == "corroborating_damage_image"
    )
    assert reqs["req-c03-reasonable-damage-evidence"].blocks_decision is False

    # Coverage IS determinately covered via image corroboration; deductible waits for eligible amount!
    assert assessment.decision == "covered"
    assert assessment.determinacy == "determinate"
    assert assessment.deductible is None
    assert "eligible_repair_amount_not_established" in assessment.reason_codes


def test_c03_missing_vs_unusable_vs_alternative_doc_vs_optional_and_not_triggered():
    pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 17))

    # A. Missing all damage evidence (never submitted).
    store_missing = _make_store(
        claim_id="CLM-MISS",
        evidences=_form_evidences(policy_id="POL-SYN-AUTO-003"),
    )
    analysis_missing = analyze_evidence_consistency(store_missing)
    eval_missing = {
        r.requirement_id: r
        for r in evaluate_evidence_sufficiency(pkg, analysis_missing.evidence_store, analysis_missing)
    }
    assert eval_missing["req-c03-incident-description"].status == "satisfied"
    assert eval_missing["req-c03-reasonable-damage-evidence"].status == "missing"
    assert eval_missing["req-c03-reasonable-damage-evidence"].blocks_decision is True

    # B. Submitted but unusable PDF (failed extraction / scanned_ocr_required).
    failed_pdf = PDFAnalysisOutput(
        source_ref="corrupt-estimate.pdf",
        confidence=0.0,
        status="scanned_ocr_required",
        warnings=["OCR required"],
        parser_name="test-parser",
        parser_version="1.0.0",
    )
    eval_unusable = {
        r.requirement_id: r
        for r in evaluate_evidence_sufficiency(
            pkg, analysis_missing.evidence_store, analysis_missing, pdf_outputs=[failed_pdf]
        )
    }
    assert eval_unusable["req-c03-reasonable-damage-evidence"].status == "unusable"
    assert eval_unusable["req-c03-reasonable-damage-evidence"].blocks_decision is True

    # C. Satisfied by other_damage_documentation (e.g., police_report).
    store_other = _make_store(
        claim_id="CLM-POLICE",
        evidences=[
            *_form_evidences(policy_id="POL-SYN-AUTO-003"),
            Evidence(
                evidence_id="ev-pdf-police-report",
                source_type="pdf",
                source_ref="police-report.pdf#page=1",
                claim="Police report confirming left-side collision damage.",
                confidence=0.95,
                attributes={"document_type": "police_report", "damaged_zone": "portiere avant gauche"},
            ),
        ],
    )
    analysis_other = analyze_evidence_consistency(store_other)
    eval_other = {
        r.requirement_id: r
        for r in evaluate_evidence_sufficiency(pkg, analysis_other.evidence_store, analysis_other)
    }
    assert eval_other["req-c03-reasonable-damage-evidence"].status == "satisfied_by_alternative"
    assert (
        eval_other["req-c03-reasonable-damage-evidence"].satisfied_by_alternative_kind
        == "other_damage_documentation"
    )

    # D. Optional requirement & non-triggered requirement do not block.
    custom_pkg = pkg.model_copy(
        update={
            "evidence_requirements": (
                *pkg.evidence_requirements,
                EvidenceRequirement(
                    requirement_id="req-optional-witness",
                    evidence_kind="witness_statement",
                    description="Optional witness statement.",
                    triggered_by=("all_claims",),
                    blocking_for=("coverage",),
                    mandatory=False,
                    clause_ids=("C-03",),
                ),
                EvidenceRequirement(
                    requirement_id="req-theft-only",
                    evidence_kind="police_theft_report",
                    description="Only triggered for theft claims.",
                    triggered_by=("theft",),
                    blocking_for=("coverage",),
                    mandatory=True,
                    clause_ids=("C-03",),
                ),
            )
        }
    )
    eval_custom = {
        r.requirement_id: r
        for r in evaluate_evidence_sufficiency(
            custom_pkg, analysis_missing.evidence_store, analysis_missing
        )
    }
    assert eval_custom["req-optional-witness"].status == "missing"
    assert eval_custom["req-optional-witness"].blocks_decision is False
    assert eval_custom["req-theft-only"].status == "not_triggered"
    assert eval_custom["req-theft-only"].triggered is False
    assert eval_custom["req-theft-only"].blocks_decision is False


# ---------------------------------------------------------------------------
# 5. C-05 — Deductible computation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "estimate_amount,expected_payable,expected_raw_net,expected_applied,expected_below_eq",
    [
        (1850.0, 1100.0, 1100.0, 750.0, False),  # above deductible (750)
        (750.0, 0.0, 0.0, 750.0, True),          # equal to deductible (750)
        (400.0, 0.0, -350.0, 400.0, True),       # below deductible (750)
    ],
)
def test_c05_deductible_above_equal_and_below_thresholds(
    estimate_amount: float,
    expected_payable: float,
    expected_raw_net: float,
    expected_applied: float,
    expected_below_eq: bool,
):
    store = _make_store(
        claim_id="CLM-DED",
        evidences=[
            *_form_evidences(
                incident_date="2026-11-17",
                declared_amount_eur=estimate_amount,
                policy_id="POL-SYN-AUTO-003",
                coverages=["collision_damage"],
                deductible_eur=750.0,
            ),
            *_estimate_evidences(amount_eur=estimate_amount, estimate_date="2026-11-18"),
        ],
    )
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve("POL-SYN-AUTO-003", date(2026, 11, 17))
    assessment = CoverageEngine().evaluate(pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "covered"
    assert assessment.deductible is not None
    assert assessment.deductible.eligible_repair_amount_eur == estimate_amount
    assert assessment.deductible.deductible_eur == 750.0
    assert assessment.deductible.payable_amount_eur == expected_payable
    assert assessment.deductible.raw_net_eur == expected_raw_net
    assert assessment.deductible.deductible_applied_eur == expected_applied
    assert assessment.deductible.amount_below_or_equal_deductible is expected_below_eq
    assert "C-05" in assessment.applicable_clause_ids


# ---------------------------------------------------------------------------
# 6. Unsupported coverage rules & CLM-SYN-004 policy/claim scope discrepancy
# ---------------------------------------------------------------------------


def test_clm_syn_004_exposes_third_party_liability_and_c02_scope_discrepancy_honestly():
    """CLM-SYN-004 uses POL-SYN-AUTO-004 (third_party_liability only), whereas C-02 applies
    strictly to collision_damage and auto-policy-synthetic.md defines no rules for
    third_party_liability. CoverageEngine must not invent rules or silently extend C-02."""
    claim = load_synthetic_claim("CLM-SYN-004", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)

    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert assessment.determinacy == "indeterminate"
    assert assessment.deductible is None
    assert "unsupported_declared_coverage_rule" in assessment.reason_codes
    assert "collision_damage_not_declared" in assessment.reason_codes
    assert "c02_scope_limited_to_collision_damage" in assessment.reason_codes

    # C-02 is explicitly NOT triggered/extended to third_party_liability.
    excl_traces = [t for t in assessment.rule_trace if t.rule_type == "exclusion"]
    assert len(excl_traces) == 1
    assert excl_traces[0].status == "not_triggered"
    assert excl_traces[0].predicates["target_coverage_declared"] is TriBool.FALSE

    # third_party_liability is explicitly traced as unsupported, with a blocking unknown.
    ungrounded = [t for t in assessment.rule_trace if t.rule_type == "ungrounded_coverage"]
    assert len(ungrounded) == 1
    assert ungrounded[0].rule_id == "ungrounded_coverage:third_party_liability"
    assert ungrounded[0].status == "unsupported"
    assert ungrounded[0].result is TriBool.UNKNOWN
    assert any(
        u.predicate_name == "ungrounded_coverage:third_party_liability"
        for u in assessment.blocking_unknowns
    )


def test_policy_with_ungrounded_theft_and_glass_does_not_invent_exclusions_on_mechanical_failure():
    # POL-SYN-AUTO-001 declares collision_damage, theft, glass.
    # C-02 excludes mechanical failure without collision from collision_damage,
    # while theft and glass have no contractual rules -> honest undetermined.
    store = _make_store(
        claim_id="CLM-MECH-PREMIUM",
        evidences=_form_evidences(
            incident_date="2026-11-20",
            incident_type="mechanical_failure",
            description="Engine failure without a collision.",
            policy_id="POL-SYN-AUTO-001",
            coverages=["collision_damage", "theft", "glass"],
            deductible_eur=300.0,
        ),
    )
    analysis = analyze_evidence_consistency(store)
    policy_pkg = PolicyService().resolve("POL-SYN-AUTO-001", date(2026, 11, 20))
    assessment = CoverageEngine().evaluate(policy_pkg, analysis.evidence_store, analysis)

    assert assessment.decision == "undetermined"
    assert "unsupported_declared_coverage_rule" in assessment.reason_codes
    unknown_names = {u.predicate_name for u in assessment.blocking_unknowns}
    assert "ungrounded_coverage:theft" in unknown_names
    assert "ungrounded_coverage:glass" in unknown_names


# ---------------------------------------------------------------------------
# 7. Contract integrity, immutability, extra="forbid", provenance validation
# ---------------------------------------------------------------------------


def test_contract_integrity_invariants_extra_forbid_and_provenance_checks():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    store = build_evidence_store(claim)
    analysis = analyze_evidence_consistency(store)
    pkg = PolicyService().resolve(claim.policy.policy_id, claim.incident.incident_date)
    assessment = CoverageEngine().evaluate(pkg, analysis.evidence_store, analysis)

    # Immutable.
    with pytest.raises(ValidationError):
        assessment.decision = "not_covered"  # type: ignore[misc]

    # extra="forbid" enforced.
    with pytest.raises(ValidationError):
        BlockingUnknown(
            predicate_name="p",
            reason="r",
            extra_field=123,  # type: ignore[call-arg]
        )

    # Invalid decision/determinacy combinations rejected.
    with pytest.raises(ValidationError, match="determinate"):
        CoverageAssessment(**{**assessment.model_dump(), "determinacy": "indeterminate"})

    # Mismatched policy_id or policy_source_revision rejected by provenance validator.
    bad_policy = CoverageAssessment(
        **{**assessment.model_dump(), "policy_id": "POL-MISMATCH"}
    )
    with pytest.raises(CoverageValidationError, match="policy_id"):
        validate_assessment_provenance(
            bad_policy, policy_package=pkg, evidence_store=analysis.evidence_store
        )

    bad_rev = CoverageAssessment(
        **{**assessment.model_dump(), "policy_source_revision": "src-sha256:0000000000000000"}
    )
    with pytest.raises(CoverageValidationError, match="policy_source_revision"):
        validate_assessment_provenance(
            bad_rev, policy_package=pkg, evidence_store=analysis.evidence_store
        )

    with pytest.raises(ValidationError, match="indeterminate"):
        CoverageAssessment(
            **{
                **assessment.model_dump(),
                "decision": "undetermined",
                "determinacy": "determinate",
                "deductible": None,
            }
        )

    # Deductible disallowed when not covered.
    with pytest.raises(ValidationError, match="decision='covered'"):
        CoverageAssessment(
            **{
                **assessment.model_dump(),
                "decision": "not_covered",
                "determinacy": "determinate",
            }
        )

    # Unknown clause ID rejected by provenance validator.
    bad_clause = CoverageAssessment(
        **{**assessment.model_dump(), "applicable_clause_ids": ("C-99",)}
    )
    with pytest.raises(CoverageValidationError, match="Unknown clause ID"):
        validate_assessment_provenance(
            bad_clause, policy_package=pkg, evidence_store=analysis.evidence_store
        )

    # Unknown evidence ID rejected by provenance validator.
    bad_ev = CoverageAssessment(
        **{**assessment.model_dump(), "supporting_evidence_ids": ("ev-does-not-exist",)}
    )
    with pytest.raises(CoverageValidationError, match="Unknown evidence ID"):
        validate_assessment_provenance(
            bad_ev, policy_package=pkg, evidence_store=analysis.evidence_store
        )

    # Deductible arithmetic mismatch rejected.
    with pytest.raises(ValidationError, match="payable_amount_eur mismatch"):
        DeductibleComputation(
            clause_ids=("C-05",),
            deductible_eur=300.0,
            eligible_repair_amount_eur=1000.0,
            deductible_applied_eur=300.0,
            payable_amount_eur=999.0,
            raw_net_eur=700.0,
            amount_below_or_equal_deductible=False,
            supporting_evidence_ids=("ev-pdf-estimate-amount",),
            formula="1000 - 300 = 999",
        )

    # Invalid EvaluatedRequirement combination rejected.
    with pytest.raises(ValidationError, match="not_triggered"):
        EvaluatedRequirement(
            requirement_id="r1",
            evidence_kind="damage",
            status="not_triggered",
            triggered=True,
            blocking_for=("coverage",),
            blocks_decision=False,
            clause_ids=("C-03",),
            reason="invalid",
        )

    # RuleEvaluationTrace rejects extra fields.
    with pytest.raises(ValidationError):
        RuleEvaluationTrace(
            rule_id="r1",
            rule_type="coverage_grant",
            result=TriBool.TRUE,
            status="satisfied",
            explanation="ok",
            unexpected="no",  # type: ignore[call-arg]
        )
