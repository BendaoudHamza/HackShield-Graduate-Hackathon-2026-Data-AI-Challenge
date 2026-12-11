"""Comprehensive unit and E2E tests for Milestone 5 (BasicClaimFacts, ManifestGate, Preliminary Coverage, Guards & Shadow Mode)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.coverage import CoverageAssessment, CoverageEngine
from vericlaim.coverage.manifest_gate import (
    EarlyExitEvaluation,
    ManifestAssessment,
    evaluate_early_exit_guards,
    evaluate_manifest,
)
from vericlaim.fraud import ClaimFraudAssessment, FraudSignal, evaluate_fraud_l1
from vericlaim.ingestion import build_claim_evidences, load_sample_claim, load_synthetic_claim
from vericlaim.orchestration import AgentOrchestrator, ClaimsPipeline
from vericlaim.orchestration.basic_facts import (
    BasicClaimFacts,
    ClaimFact,
    extract_basic_claim_facts,
)
from vericlaim.policy import (
    DEFAULT_CONTRACT_PATH,
    EndorsementRule,
    EvidenceRequirement,
    PolicyCatalogEntry,
    PolicyCatalogue,
    PolicyService,
    parse_policy_contract,
)
from vericlaim.schemas.claim import AttachmentRef, IncidentInfo, NormalizedClaim, PolicyInfo
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    EvidenceStore,
    FraudAssessment as LegacyStoreFraudAssessment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"
SAMPLE_CLAIM_PATH = REPO_ROOT / "data" / "sample-claim" / "claim.json"


def _base_store_for(claim: NormalizedClaim) -> EvidenceStore:
    return EvidenceStore(
        claim_id=claim.claim_id,
        domain=claim.domain,
        evidences=build_claim_evidences(claim),
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )


def _make_established_exclusion_claim(
    *,
    claim_id: str = "CLM-EXCL-001",
    incident_type: str | None = "mechanical_failure",
    description: str = "Engine failure without a collision.",
    incident_date: date = date(2026, 11, 20),
    attachments: list[AttachmentRef] | None = None,
) -> NormalizedClaim:
    """Clean mechanical failure without collision under collision_damage-only POL-SYN-AUTO-003."""
    return NormalizedClaim(
        claim_id=claim_id,
        domain="auto",
        reported_by="policyholder",
        incident=IncidentInfo(
            incident_date=incident_date,
            incident_type=incident_type,
            description=description,
        ),
        declared_amount_eur=2500.0,
        declared_amount_source_ref=f"synthetic#{claim_id}/estimated_amount_eur",
        source_format="synthetic_dataset",
        source_file="synthetic.json",
        policy=PolicyInfo(
            policy_id="POL-SYN-AUTO-003",
            product="auto-standard",
            effective_from=date(2026, 6, 1),
            effective_to=date(2026, 12, 31),
            coverages=["collision_damage"],
            deductible_eur=750.0,
            source_ref="policies.json#POL-SYN-AUTO-003",
        ),
        attachments=list(attachments or []),
    )


# ---------------------------------------------------------------------------
# 1. BasicClaimFacts
# ---------------------------------------------------------------------------


def test_basic_claim_facts_structured_projection_and_epistemic_boundaries():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    base_store = _base_store_for(claim)
    snapshot = base_store.model_dump()

    facts = extract_basic_claim_facts(claim, base_store)

    # Does not mutate EvidenceStore.
    assert base_store.model_dump() == snapshot
    assert isinstance(facts, BasicClaimFacts)
    assert facts.claim_id == "CLM-SYN-001"

    # Structured form fields are established with declared_structured tier.
    assert facts.policy_id.value == "POL-SYN-AUTO-001"
    assert facts.policy_id.status == "established"
    assert facts.policy_id.provenance_tier == "declared_structured"
    assert facts.policy_id.evidence_id == "ev-policy-coverage"

    assert facts.incident_date.value == "2026-11-17"
    assert facts.incident_date.evidence_id == "ev-form-incident-date"

    assert facts.declared_incident_type.value == "collision"
    assert facts.declared_incident_category.value == "collision"
    assert facts.declared_incident_category.provenance_tier == "declared_structured"

    # Optional declared_at missing -> missing status, never fabricated.
    assert facts.declared_at.status == "missing"
    assert facts.declared_at.value is None
    assert facts.declared_at.explanation is not None

    # Physical cause is strictly separated from claimant declaration (always uncertain at S1).
    assert facts.physical_cause_verified.status == "uncertain"
    assert facts.physical_cause_verified.value is None
    assert "not a verified physical cause" in (facts.physical_cause_verified.explanation or "")

    # No fabricated evidence IDs when base_store has no matching evidence items.
    empty_store = EvidenceStore(
        claim_id=claim.claim_id,
        domain="auto",
        evidences=[],
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )
    facts_empty = extract_basic_claim_facts(claim, empty_store)
    assert all(f.evidence_id is None for f in facts_empty.all_facts)


def test_basic_claim_facts_free_text_only_stays_model_inferred_and_uncertain():
    claim = load_sample_claim(SAMPLE_CLAIM_PATH)
    assert claim.incident.incident_type is None
    facts = extract_basic_claim_facts(claim, _base_store_for(claim))

    assert facts.declared_at.status == "established"
    assert facts.declared_incident_type.status == "missing"
    assert facts.declared_incident_category.value == "collision"
    assert facts.declared_incident_category.provenance_tier == "model_inferred"
    assert facts.declared_incident_category.status == "uncertain"


def test_basic_claim_facts_detects_cheap_source_conflict_and_enforces_strict_model():
    claim = _make_established_exclusion_claim(
        incident_type="collision",
        description="Engine failure without a collision.",
    )
    facts = extract_basic_claim_facts(claim, _base_store_for(claim))
    assert facts.cheap_source_conflict is True
    assert facts.cheap_source_conflict_reasons
    assert facts.declared_collision_involvement.status == "uncertain"

    with pytest.raises(ValidationError):
        ClaimFact(
            fact_id="fact-bad",
            key="k",
            value="unexpected",
            status="missing",
            provenance_tier="declared_structured",
            extraction_method="test",
            explanation="cannot have value when missing",
        )


# ---------------------------------------------------------------------------
# 2. ManifestGate
# ---------------------------------------------------------------------------


def test_manifest_gate_presence_alternatives_missing_not_triggered_and_unextracted(tmp_path: Path):
    service = PolicyService()

    # A. CLM-SYN-001 has BOTH image and PDF -> present with multiple matched categories.
    syn1 = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    pkg1 = service.resolve(syn1.policy.policy_id, syn1.incident.incident_date)
    m1 = evaluate_manifest(pkg1, syn1, extract_basic_claim_facts(syn1, _base_store_for(syn1)))
    assert isinstance(m1, ManifestAssessment)
    reqs1 = {r.requirement_id: r for r in m1.requirements}
    assert reqs1["req-c03-incident-description"].status == "present"
    assert reqs1["req-c03-reasonable-damage-evidence"].status == "present"
    assert set(reqs1["req-c03-reasonable-damage-evidence"].matched_categories) == {
        "repair_estimate",
        "corroborating_damage_image",
    }
    assert m1.has_blocking_missing_requirement is False

    # B. Image-only collision (CLM-SYN-002) -> reasonable damage evidence is 'present' (NOT 'satisfied'!).
    syn2 = load_synthetic_claim("CLM-SYN-002", CLAIMS_PATH, POLICIES_PATH)
    pkg2 = service.resolve(syn2.policy.policy_id, syn2.incident.incident_date)
    m2 = evaluate_manifest(pkg2, syn2, extract_basic_claim_facts(syn2, _base_store_for(syn2)))
    reqs2 = {r.requirement_id: r for r in m2.requirements}
    assert reqs2["req-c03-reasonable-damage-evidence"].status == "present"
    assert reqs2["req-c03-reasonable-damage-evidence"].matched_categories == (
        "corroborating_damage_image",
    )

    # C. PDF-only collision (even a corrupt unextracted PDF!) stays 'present' prior to S4 extraction.
    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"GARBAGE_NOT_A_PDF")
    pdf_only = syn1.model_copy(
        update={
            "attachments": [
                AttachmentRef(
                    attachment_type="pdf",
                    original_path="corrupt.pdf",
                    resolved_path=corrupt_pdf,
                    exists=True,
                    filename="corrupt.pdf",
                )
            ]
        }
    )
    m_pdf = evaluate_manifest(
        pkg1, pdf_only, extract_basic_claim_facts(pdf_only, _base_store_for(pdf_only))
    )
    reqs_pdf = {r.requirement_id: r for r in m_pdf.requirements}
    assert reqs_pdf["req-c03-reasonable-damage-evidence"].status == "present"

    # D. Missing all damage attachments -> 'missing' and blocking.
    no_att = syn1.model_copy(update={"attachments": []})
    m_miss = evaluate_manifest(
        pkg1, no_att, extract_basic_claim_facts(no_att, _base_store_for(no_att))
    )
    reqs_miss = {r.requirement_id: r for r in m_miss.requirements}
    assert reqs_miss["req-c03-reasonable-damage-evidence"].status == "missing"
    assert reqs_miss["req-c03-reasonable-damage-evidence"].blocks_preliminary_path is True
    assert m_miss.has_blocking_missing_requirement is True

    # E. Not-triggered requirement & unknown custom category.
    custom_pkg = pkg1.model_copy(
        update={
            "evidence_requirements": (
                *pkg1.evidence_requirements,
                EvidenceRequirement(
                    requirement_id="req-theft-only",
                    evidence_kind="theft_police_report",
                    description="Only triggered for theft.",
                    triggered_by=("theft",),
                    blocking_for=("coverage",),
                    mandatory=True,
                    clause_ids=("C-03",),
                ),
                EvidenceRequirement(
                    requirement_id="req-custom-telematics",
                    evidence_kind="telematics_log",
                    description="Custom category not present in claim.",
                    triggered_by=("all_claims",),
                    blocking_for=("coverage",),
                    mandatory=False,
                    clause_ids=("C-03",),
                ),
            )
        }
    )
    m_custom = evaluate_manifest(
        custom_pkg, syn1, extract_basic_claim_facts(syn1, _base_store_for(syn1))
    )
    reqs_c = {r.requirement_id: r for r in m_custom.requirements}
    assert reqs_c["req-theft-only"].status == "not_triggered"
    assert reqs_c["req-theft-only"].triggered is False
    assert reqs_c["req-custom-telematics"].status == "missing"
    assert reqs_c["req-custom-telematics"].blocks_preliminary_path is False


# ---------------------------------------------------------------------------
# 3. Preliminary Coverage (reusing CoverageEngine)
# ---------------------------------------------------------------------------


def test_preliminary_coverage_semantics_across_c01_c02_unknown_and_unsupported():
    service = PolicyService()
    engine = CoverageEngine()

    # A. C-01 collision -> undetermined at preliminary stage (damage not yet extracted/validated).
    syn1 = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    s1 = _base_store_for(syn1)
    f1 = extract_basic_claim_facts(syn1, s1)
    p1 = service.resolve(syn1.policy.policy_id, syn1.incident.incident_date)
    l1_1 = evaluate_fraud_l1(syn1, policy_package=p1, evidence_store=s1)
    m1 = evaluate_manifest(p1, syn1, f1)
    cov1 = engine.evaluate_preliminary(p1, f1, l1_1, m1, evidence_store=s1)
    assert cov1.stage == "preliminary"
    assert cov1.fact_basis == "declared"
    assert cov1.decision == "undetermined"
    assert cov1.deductible is None

    # B. C-02 established mechanical failure without collision under collision_damage-only policy -> not_covered.
    excl_claim = _make_established_exclusion_claim()
    s_ex = _base_store_for(excl_claim)
    f_ex = extract_basic_claim_facts(excl_claim, s_ex)
    p_ex = service.resolve("POL-SYN-AUTO-003", excl_claim.incident.incident_date)
    l1_ex = evaluate_fraud_l1(excl_claim, policy_package=p_ex, evidence_store=s_ex)
    m_ex = evaluate_manifest(p_ex, excl_claim, f_ex)
    cov_ex = engine.evaluate_preliminary(p_ex, f_ex, l1_ex, m_ex, evidence_store=s_ex)
    assert cov_ex.stage == "preliminary"
    assert cov_ex.decision == "not_covered"
    assert cov_ex.determinacy == "determinate"
    assert "C-02" in cov_ex.applicable_clause_ids
    assert cov_ex.deductible is None

    # C. Mechanical failure with uncertain collision causation -> undetermined.
    unk_cause = _make_established_exclusion_claim(description="Engine failed on the highway.")
    s_uc = _base_store_for(unk_cause)
    f_uc = extract_basic_claim_facts(unk_cause, s_uc)
    m_uc = evaluate_manifest(p_ex, unk_cause, f_uc)
    l1_uc = evaluate_fraud_l1(unk_cause, policy_package=p_ex, evidence_store=s_uc)
    cov_uc = engine.evaluate_preliminary(p_ex, f_uc, l1_uc, m_uc, evidence_store=s_uc)
    assert cov_uc.decision == "undetermined"
    assert "causation_unknown" in cov_uc.reason_codes

    # D. Missing policy validity dates (sample claim POL-SYN-001) -> undetermined.
    sample = load_sample_claim(SAMPLE_CLAIM_PATH)
    s_sm = _base_store_for(sample)
    f_sm = extract_basic_claim_facts(sample, s_sm)
    p_sm = service.resolve(
        sample.policy.policy_id, sample.incident.incident_date, inline_policy=sample.policy
    )
    l1_sm = evaluate_fraud_l1(sample, policy_package=p_sm, evidence_store=s_sm)
    m_sm = evaluate_manifest(p_sm, sample, f_sm)
    cov_sm = engine.evaluate_preliminary(p_sm, f_sm, l1_sm, m_sm, evidence_store=s_sm)
    assert cov_sm.decision == "undetermined"
    assert cov_sm.policy_validity_status == "unknown"

    # E. CLM-SYN-004 (third_party_liability only) -> honest undetermined (C-02 not extended).
    syn4 = load_synthetic_claim("CLM-SYN-004", CLAIMS_PATH, POLICIES_PATH)
    s4 = _base_store_for(syn4)
    f4 = extract_basic_claim_facts(syn4, s4)
    p4 = service.resolve(syn4.policy.policy_id, syn4.incident.incident_date)
    l1_4 = evaluate_fraud_l1(syn4, policy_package=p4, evidence_store=s4)
    m4 = evaluate_manifest(p4, syn4, f4)
    cov4 = engine.evaluate_preliminary(p4, f4, l1_4, m4, evidence_store=s4)
    assert cov4.decision == "undetermined"
    assert "unsupported_declared_coverage_rule" in cov4.reason_codes
    assert "c02_scope_limited_to_collision_damage" in cov4.reason_codes


# ---------------------------------------------------------------------------
# 4. Early-Exit Guards (All 7 Guards Individually & Jointly)
# ---------------------------------------------------------------------------


def test_all_seven_early_exit_guards_pass_and_individual_guard_failures():
    service = PolicyService()
    engine = CoverageEngine()

    # Happy established exclusion case -> ALL 7 guards pass!
    clean_excl = _make_established_exclusion_claim()
    base_store = _base_store_for(clean_excl)
    facts = extract_basic_claim_facts(clean_excl, base_store)
    pkg = service.resolve("POL-SYN-AUTO-003", clean_excl.incident.incident_date)
    l1 = evaluate_fraud_l1(clean_excl, policy_package=pkg, evidence_store=base_store)
    manifest = evaluate_manifest(pkg, clean_excl, facts)
    prelim = engine.evaluate_preliminary(pkg, facts, l1, manifest, evidence_store=base_store)

    ev_pass = evaluate_early_exit_guards(
        pkg, facts, prelim, l1, manifest, claim=clean_excl
    )
    assert isinstance(ev_pass, EarlyExitEvaluation)
    assert len(ev_pass.guards) == 7
    assert ev_pass.early_exit_eligible is True
    assert ev_pass.failed_guard_ids == ()

    # Guard 1 failure: unresolved policy (not_found) & unknown validity.
    pkg_nf = service.resolve("POL-UNKNOWN", clean_excl.incident.incident_date)
    m_nf = evaluate_manifest(pkg_nf, clean_excl, facts)
    p_nf = engine.evaluate_preliminary(pkg_nf, facts, l1, m_nf, evidence_store=base_store)
    ev_g1 = evaluate_early_exit_guards(pkg_nf, facts, p_nf, l1, m_nf, claim=clean_excl)
    assert ev_g1.early_exit_eligible is False
    assert "guard_1_policy_resolved_and_in_force" in ev_g1.failed_guard_ids

    # Guard 2 failure: preliminary coverage undetermined (collision claim).
    syn1 = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    s1 = _base_store_for(syn1)
    f1 = extract_basic_claim_facts(syn1, s1)
    p1 = service.resolve(syn1.policy.policy_id, syn1.incident.incident_date)
    l1_1 = evaluate_fraud_l1(syn1, policy_package=p1, evidence_store=s1)
    m1 = evaluate_manifest(p1, syn1, f1)
    c1 = engine.evaluate_preliminary(p1, f1, l1_1, m1, evidence_store=s1)
    ev_g2 = evaluate_early_exit_guards(p1, f1, c1, l1_1, m1, claim=syn1)
    assert ev_g2.early_exit_eligible is False
    assert "guard_2_determinate_not_covered_all_parts" in ev_g2.failed_guard_ids

    # Guard 3 failure: model-inferred-only exclusion facts (missing structured incident.type).
    inferred_excl = _make_established_exclusion_claim(incident_type=None)
    s_inf = _base_store_for(inferred_excl)
    f_inf = extract_basic_claim_facts(inferred_excl, s_inf)
    m_inf = evaluate_manifest(pkg, inferred_excl, f_inf)
    c_inf = engine.evaluate_preliminary(pkg, f_inf, l1, m_inf, evidence_store=s_inf)
    ev_g3 = evaluate_early_exit_guards(pkg, f_inf, c_inf, l1, m_inf, claim=inferred_excl)
    assert ev_g3.early_exit_eligible is False
    assert "guard_3_exclusion_fact_provenance_acceptable" in ev_g3.failed_guard_ids

    # Guard 4 failure: unanalyzed damage image attached to non-collision mechanical failure claim.
    svg_path = REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg"
    img_conflict_claim = _make_established_exclusion_claim(
        attachments=[
            AttachmentRef(
                attachment_type="image",
                original_path="damage-left-side.svg",
                resolved_path=svg_path,
                exists=True,
                filename="damage-left-side.svg",
            )
        ]
    )
    ev_g4 = evaluate_early_exit_guards(pkg, facts, prelim, l1, manifest, claim=img_conflict_claim)
    assert ev_g4.early_exit_eligible is False
    assert "guard_4_no_preliminary_source_conflict" in ev_g4.failed_guard_ids

    # Guard 5 failure: unsupported coverage (CLM-SYN-004) AND exclusion-overriding endorsement.
    clauses, contract_ref, contract_sha = parse_policy_contract(DEFAULT_CONTRACT_PATH)
    end_cat = PolicyCatalogue(
        entries=(
            PolicyCatalogEntry(
                policy_id="POL-END-G5",
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 12, 31),
                raw_coverages=("collision_damage",),
                deductible_eur=300.0,
                source_ref="custom#POL-END-G5",
                endorsements=(
                    EndorsementRule(
                        endorsement_id="end-override-c02",
                        effect="override_exclusion",
                        target_coverages=("collision_damage",),
                        overrides_exclusion_ids=("excl-c02-mechanical-failure-without-collision",),
                        clause_ids=("C-02",),
                        description="Overrides C-02.",
                    ),
                ),
            ),
        ),
        clauses=clauses,
        policy_source_ref="custom",
        policy_source_sha256=None,
        contract_source_ref=contract_ref,
        contract_source_sha256=contract_sha,
    )
    pkg_end = PolicyService(end_cat).resolve("POL-END-G5", date(2026, 11, 20))
    m_end = evaluate_manifest(pkg_end, clean_excl, facts)
    c_end = engine.evaluate_preliminary(pkg_end, facts, l1, m_end, evidence_store=base_store)
    ev_g5 = evaluate_early_exit_guards(pkg_end, facts, c_end, l1, m_end, claim=clean_excl)
    assert ev_g5.early_exit_eligible is False
    assert "guard_5_all_coverages_and_endorsements_considered" in ev_g5.failed_guard_ids

    # Guard 6 failure: invalid/tampered clause citation in preliminary coverage.
    bad_prelim = CoverageAssessment(
        **{**prelim.model_dump(), "applicable_clause_ids": ("C-99",)}
    )
    ev_g6 = evaluate_early_exit_guards(pkg, facts, bad_prelim, l1, manifest, claim=clean_excl)
    assert ev_g6.early_exit_eligible is False
    assert "guard_6_clause_and_policy_provenance_valid" in ev_g6.failed_guard_ids

    # Guard 7 failure: elevated Fraud L1 (medium) and unknown Fraud L1.
    med_l1 = ClaimFraudAssessment(
        claim_id=clean_excl.claim_id,
        level="basic",
        risk="medium",
        signals=(
            FraudSignal(
                signal_id="fs-l1-near",
                rule_id="l1_incident_near_inception",
                kind="temporal_anomaly",
                severity="medium",
                description="Near policy inception.",
                source_refs=("synthetic.json",),
            ),
        ),
        investigation_recommended=True,
        escalation_required=True,
        explanation="Elevated L1.",
    )
    ev_g7_med = evaluate_early_exit_guards(pkg, facts, prelim, med_l1, manifest, claim=clean_excl)
    assert ev_g7_med.early_exit_eligible is False
    assert "guard_7_fraud_l1_clear" in ev_g7_med.failed_guard_ids

    unk_l1 = ClaimFraudAssessment(
        claim_id=clean_excl.claim_id,
        level="basic",
        risk="unknown",
        unknown_reasons=("Mandatory L1 check blocked.",),
        investigation_recommended=False,
        escalation_required=True,
        explanation="Unknown L1.",
    )
    ev_g7_unk = evaluate_early_exit_guards(pkg, facts, prelim, unk_l1, manifest, claim=clean_excl)
    assert ev_g7_unk.early_exit_eligible is False
    assert "guard_7_fraud_l1_clear" in ev_g7_unk.failed_guard_ids


# ---------------------------------------------------------------------------
# 5. Shadow-Mode E2E Pipeline Verification
# ---------------------------------------------------------------------------


def test_shadow_mode_runs_full_m4_pipeline_for_all_four_synthetic_claims(monkeypatch):
    orchestrator = AgentOrchestrator()
    s4_calls: list[str] = []
    orig_s4 = orchestrator.run_multimodal_with_diagnostics

    def spy_s4(claim, *, task_instructions=""):
        s4_calls.append(claim.claim_id)
        return orig_s4(claim, task_instructions=task_instructions)

    monkeypatch.setattr(orchestrator, "run_multimodal_with_diagnostics", spy_s4)

    shadow_pipeline = ClaimsPipeline(orchestrator=orchestrator, early_exit_mode="shadow")
    disabled_pipeline = ClaimsPipeline(early_exit_mode="disabled")

    expected_final = {
        "CLM-SYN-001": ("covered", "low", "automatic"),
        "CLM-SYN-002": ("undetermined", "unknown", "human_review"),
        "CLM-SYN-003": ("undetermined", "high", "fraud_review"),
        "CLM-SYN-004": ("undetermined", "low", "human_review"),
    }

    for cid, (exp_cov, exp_fraud, exp_route) in expected_final.items():
        res_shadow = shadow_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)
        res_disabled = disabled_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)

        # Shadow diagnostics populated & valid.
        assert res_shadow.early_exit_mode == "shadow"
        assert res_shadow.early_exit_used is False
        assert res_shadow.basic_facts is not None
        assert res_shadow.manifest_assessment is not None
        assert res_shadow.preliminary_coverage is not None
        assert res_shadow.preliminary_coverage.stage == "preliminary"
        assert res_shadow.early_exit_evaluation is not None
        assert len(res_shadow.early_exit_evaluation.guards) == 7

        # Final assessments untouched by preliminary gate.
        assert res_shadow.coverage_assessment.stage == "final"
        assert res_shadow.fraud_assessment.level == "full"
        assert res_shadow.coverage_assessment.decision == exp_cov
        assert res_shadow.fraud_assessment.risk == exp_fraud
        assert res_shadow.final_decision.final_route == exp_route

        # Disabled mode skips preliminary gate and produces identical FinalDecision.
        assert res_disabled.early_exit_mode == "disabled"
        assert res_disabled.basic_facts is None
        assert res_disabled.manifest_assessment is None
        assert res_disabled.preliminary_coverage is None
        assert res_disabled.early_exit_evaluation is None
        assert res_shadow.final_decision == res_disabled.final_decision

    # Proof: ALL 4 synthetic claims executed the full S4 multimodal orchestrator!
    assert s4_calls == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


def test_shadow_mode_never_skips_s4_even_when_all_seven_guards_pass(monkeypatch):
    orchestrator = AgentOrchestrator()
    s4_calls: list[str] = []
    orig_s4 = orchestrator.run_multimodal_with_diagnostics

    def spy_s4(claim, *, task_instructions=""):
        s4_calls.append(claim.claim_id)
        return orig_s4(claim, task_instructions=task_instructions)

    monkeypatch.setattr(orchestrator, "run_multimodal_with_diagnostics", spy_s4)

    claim = _make_established_exclusion_claim(claim_id="CLM-SHADOW-ELIGIBLE")
    pipeline = ClaimsPipeline(orchestrator=orchestrator, early_exit_mode="shadow")
    res = pipeline.run(claim)

    assert res.early_exit_evaluation is not None
    assert res.early_exit_evaluation.early_exit_eligible is True
    assert res.early_exit_evaluation.failed_guard_ids == ()
    # Even when early-exit eligible, M5 shadow mode MUST run full S4 and never early-exit!
    assert res.early_exit_used is False
    assert s4_calls == ["CLM-SHADOW-ELIGIBLE"]
    assert res.preliminary_coverage is not None
    assert res.preliminary_coverage.decision == "not_covered"
    assert res.coverage_assessment.stage == "final"
    assert res.coverage_assessment.decision == "not_covered"
    assert res.final_decision.final_route == "automatic"


def test_invalid_early_exit_mode_is_rejected_and_default_remains_shadow():
    pipeline = ClaimsPipeline()
    assert pipeline.early_exit_mode == "shadow"

    with pytest.raises(ValueError, match="Unsupported early_exit_mode"):
        ClaimsPipeline(early_exit_mode="invalid_mode")  # type: ignore[arg-type]

    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    with pytest.raises(ValueError, match="Unsupported early_exit_mode"):
        pipeline.run(claim, early_exit_mode="invalid_mode")  # type: ignore[arg-type]
