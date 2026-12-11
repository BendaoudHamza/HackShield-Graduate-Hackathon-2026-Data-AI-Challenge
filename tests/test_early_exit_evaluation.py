"""Milestone 6 — Expanded Early-Exit Evaluation Matrix, Safety Guards & Shadow-vs-Full Harness.

Evaluates 16 deterministic scenarios plus the 4 official synthetic claims (CLM-SYN-001..004)
across ``disabled``, ``shadow`` (default), and opt-in ``enabled`` execution modes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

import pytest
from pydantic import ValidationError

from vericlaim.coverage import CoverageAssessment, CoverageEngine
from vericlaim.coverage.manifest_gate import (
    evaluate_early_exit_guards,
    evaluate_manifest,
)
from vericlaim.fraud import (
    ClaimFraudAssessment,
    FraudCheckRecord,
    evaluate_fraud_l1,
)
from vericlaim.ingestion import build_claim_evidences, load_sample_claim, load_synthetic_claim
from vericlaim.orchestration import AgentOrchestrator, ClaimPipelineResult, ClaimsPipeline
from vericlaim.orchestration.basic_facts import extract_basic_claim_facts
from vericlaim.policy import (
    DEFAULT_CONTRACT_PATH,
    EndorsementRule,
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
SAMPLE_SVG_PATH = REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg"


def _base_store_for(claim: NormalizedClaim) -> EvidenceStore:
    return EvidenceStore(
        claim_id=claim.claim_id,
        domain=claim.domain,
        evidences=build_claim_evidences(claim),
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )


def _make_claim(
    *,
    claim_id: str,
    policy_id: str = "POL-SYN-AUTO-003",
    coverages: list[str] | None = None,
    effective_from: date | None = date(2026, 6, 1),
    effective_to: date | None = date(2026, 12, 31),
    deductible_eur: float | None = 750.0,
    incident_date: date = date(2026, 11, 20),
    incident_type: str | None = "mechanical_failure",
    description: str = "Engine failure without a collision.",
    declared_amount_eur: float = 2500.0,
    declared_at: datetime | None = None,
    attachments: list[AttachmentRef] | None = None,
    source_format: str = "synthetic_dataset",
) -> NormalizedClaim:
    return NormalizedClaim(
        claim_id=claim_id,
        domain="auto",
        reported_by="policyholder",
        declared_at=declared_at,
        incident=IncidentInfo(
            incident_date=incident_date,
            incident_type=incident_type,
            description=description,
        ),
        declared_amount_eur=declared_amount_eur,
        declared_amount_source_ref=f"synthetic#{claim_id}/estimated_amount_eur",
        source_format=source_format,  # type: ignore[arg-type]
        source_file="synthetic.json",
        policy=PolicyInfo(
            policy_id=policy_id,
            product="auto-standard",
            effective_from=effective_from,
            effective_to=effective_to,
            coverages=list(coverages if coverages is not None else ["collision_damage"]),
            deductible_eur=deductible_eur,
            source_ref=f"policies.json#{policy_id}",
        ),
        attachments=list(attachments or []),
    )


@dataclass(frozen=True)
class EvaluationScenario:
    """One deterministic scenario in the M6 expanded early-exit evaluation matrix."""

    scenario_id: str
    description: str
    claim: NormalizedClaim
    expected_early_exit_eligible: bool
    expected_failed_guards: tuple[str, ...]
    policy_service_factory: Callable[[], PolicyService] | None = None
    allow_inline_policy_fallback: bool | None = None


@dataclass(frozen=True)
class ShadowVsEnabledRecord:
    """Structured shadow-vs-enabled comparison record for one scenario."""

    scenario_id: str
    claim_id: str
    shadow_coverage: str
    enabled_coverage: str
    shadow_fraud_risk: str
    enabled_fraud_risk: str
    shadow_route: str
    enabled_route: str
    shadow_clauses: tuple[str, ...]
    enabled_clauses: tuple[str, ...]
    early_exit_eligible: bool
    early_exit_used: bool
    shadow_s4_calls: int
    enabled_s4_calls: int
    shadow_decision_basis: str
    enabled_decision_basis: str
    decision_diverged: bool


def _build_evaluation_matrix(tmp_path: Path) -> list[EvaluationScenario]:
    """Build 16 deterministic scenarios covering all 15 M6 requirements plus model-inferred check."""
    # Unprocessed generic text document (Scenario 9)
    generic_doc = tmp_path / "claimant_notes.txt"
    generic_doc.write_text("Claimant submitted additional workshop notes.", encoding="utf-8")

    # Unprocessed repair estimate containing a relevant C-04 material contradiction (Scenario 11):
    # Estimate date precedes incident date AND amount contradicts declared amount!
    contradicting_pdf = tmp_path / "repair-estimate-contradiction.txt"
    contradicting_pdf.write_text(
        "SYNTHETIC REPAIR ESTIMATE\n"
        "Estimate Reference: EST-M6-CONTRADICT\n"
        "Date: 2026-11-10\n"
        "Damaged Zones: engine\n"
        "Total Estimated Repair Amount: 8500 EUR\n"
        "Notes: Engine mechanical repair estimate.\n",
        encoding="utf-8",
    )

    # Custom catalogue with overlapping versions for Scenario 13
    clauses, contract_ref, contract_sha = parse_policy_contract(DEFAULT_CONTRACT_PATH)

    def _service_with_ambiguous_version() -> PolicyService:
        cat = PolicyCatalogue(
            entries=(
                PolicyCatalogEntry(
                    policy_id="POL-AMBIG-M6",
                    effective_from=date(2026, 1, 1),
                    effective_to=date(2026, 12, 31),
                    raw_coverages=("collision_damage",),
                    deductible_eur=500.0,
                    source_ref="custom#v1",
                ),
                PolicyCatalogEntry(
                    policy_id="POL-AMBIG-M6",
                    effective_from=date(2026, 6, 1),
                    effective_to=date(2026, 12, 31),
                    raw_coverages=("collision_damage",),
                    deductible_eur=750.0,
                    source_ref="custom#v2",
                ),
            ),
            clauses=clauses,
            policy_source_ref="custom#ambiguous",
            policy_source_sha256=None,
            contract_source_ref=contract_ref,
            contract_source_sha256=contract_sha,
        )
        return PolicyService(cat)

    return [
        # 1. Clearly established mechanical failure without insured collision under grounded collision_damage
        EvaluationScenario(
            scenario_id="S01_established_c02_exclusion",
            description="Established mechanical failure without collision under grounded collision_damage (0 attachments).",
            claim=_make_claim(claim_id="CLM-M6-001"),
            expected_early_exit_eligible=True,
            expected_failed_guards=(),
        ),
        # 2. Mechanical failure with uncertain collision causation
        EvaluationScenario(
            scenario_id="S02_uncertain_collision_causation",
            description="Mechanical failure with uncertain collision causation.",
            claim=_make_claim(
                claim_id="CLM-M6-002",
                description="Engine failed suddenly on the highway.",
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_2_determinate_not_covered_all_parts",
                "guard_3_exclusion_fact_provenance_acceptable",
            ),
        ),
        # 3. Mechanical failure explicitly associated with an insured collision
        EvaluationScenario(
            scenario_id="S03_mechanical_with_collision",
            description="Mechanical failure explicitly associated with an insured collision.",
            claim=_make_claim(
                claim_id="CLM-M6-003",
                description="Collision with highway barrier caused engine failure.",
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_2_determinate_not_covered_all_parts",
                "guard_3_exclusion_fact_provenance_acceptable",
            ),
        ),
        # 4. Preliminary collision classification contradicted by form description
        EvaluationScenario(
            scenario_id="S04_collision_contradicted_by_description",
            description="Structured collision type contradicted by description negating collision.",
            claim=_make_claim(
                claim_id="CLM-M6-004",
                incident_type="collision",
                description="Engine failure without a collision.",
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_2_determinate_not_covered_all_parts",
                "guard_3_exclusion_fact_provenance_acceptable",
                "guard_4_no_preliminary_source_conflict",
                "guard_7_fraud_l1_clear",
            ),
        ),
        # 5. Unsupported declared coverage (CLM-SYN-004 third_party_liability discrepancy)
        EvaluationScenario(
            scenario_id="S05_unsupported_declared_coverage",
            description="POL-SYN-AUTO-004 declares third_party_liability only (ungrounded; C-02 not extended).",
            claim=_make_claim(
                claim_id="CLM-M6-005",
                policy_id="POL-SYN-AUTO-004",
                coverages=["third_party_liability"],
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 12, 31),
                deductible_eur=0.0,
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_2_determinate_not_covered_all_parts",
                "guard_5_all_coverages_and_endorsements_considered",
                "guard_6_clause_and_policy_provenance_valid",
            ),
        ),
        # 6. Unknown policy validity dates (sample claim inline policy without dates)
        EvaluationScenario(
            scenario_id="S06_unknown_policy_validity_dates",
            description="Sample claim with inline policy and missing effective dates (validity_status='unknown').",
            claim=load_sample_claim(SAMPLE_CLAIM_PATH),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_1_policy_resolved_and_in_force",
                "guard_2_determinate_not_covered_all_parts",
                "guard_3_exclusion_fact_provenance_acceptable",
                "guard_4_no_preliminary_source_conflict",
            ),
            allow_inline_policy_fallback=True,
        ),
        # 7. Policy not resolved (not_found + ambiguous version tested separately too)
        EvaluationScenario(
            scenario_id="S07_policy_not_resolved",
            description="Unknown policy ID produces resolution_status='not_found'.",
            claim=_make_claim(
                claim_id="CLM-M6-007",
                policy_id="POL-DOES-NOT-EXIST",
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_1_policy_resolved_and_in_force",
                "guard_2_determinate_not_covered_all_parts",
                "guard_5_all_coverages_and_endorsements_considered",
                "guard_6_clause_and_policy_provenance_valid",
            ),
        ),
        # 8. Missing required evidence (C-03 reasonable damage evidence missing for collision claim)
        EvaluationScenario(
            scenario_id="S08_missing_required_evidence",
            description="Collision claim missing all acceptable C-03 reasonable damage evidence.",
            claim=_make_claim(
                claim_id="CLM-M6-008",
                incident_type="collision",
                description="Rear bumper collision while reversing in a parking garage.",
                attachments=[],
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=("guard_2_determinate_not_covered_all_parts",),
        ),
        # 9. Submitted attachment whose content has not been analyzed (generic document)
        EvaluationScenario(
            scenario_id="S09_unprocessed_generic_attachment",
            description="Submitted .txt document attachment not yet analyzed must block early exit.",
            claim=_make_claim(
                claim_id="CLM-M6-009",
                attachments=[
                    AttachmentRef(
                        attachment_type="document",
                        original_path=generic_doc.name,
                        resolved_path=generic_doc,
                        exists=True,
                        filename=generic_doc.name,
                    )
                ],
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=("guard_4_no_preliminary_source_conflict",),
        ),
        # 10. Potentially material image evidence not yet analyzed
        EvaluationScenario(
            scenario_id="S10_unprocessed_material_image",
            description="Submitted damage image not yet analyzed blocks early exit.",
            claim=_make_claim(
                claim_id="CLM-M6-010",
                attachments=[
                    AttachmentRef(
                        attachment_type="image",
                        original_path=SAMPLE_SVG_PATH.name,
                        resolved_path=SAMPLE_SVG_PATH,
                        exists=True,
                        filename=SAMPLE_SVG_PATH.name,
                    )
                ],
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=("guard_4_no_preliminary_source_conflict",),
        ),
        # 11. Potentially material PDF/repair-estimate evidence not yet analyzed (with hidden C-04 contradiction!)
        EvaluationScenario(
            scenario_id="S11_unprocessed_material_pdf_c04_trap",
            description="Submitted repair estimate containing hidden C-04 date/amount contradiction blocks early exit.",
            claim=_make_claim(
                claim_id="CLM-M6-011",
                declared_amount_eur=1200.0,
                attachments=[
                    AttachmentRef(
                        attachment_type="pdf",
                        original_path=contradicting_pdf.name,
                        resolved_path=contradicting_pdf,
                        exists=True,
                        filename=contradicting_pdf.name,
                    )
                ],
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=("guard_4_no_preliminary_source_conflict",),
        ),
        # 12. Fraud L1 anomaly (incident 2 days after policy inception)
        EvaluationScenario(
            scenario_id="S12_fraud_l1_near_inception_anomaly",
            description="Incident 2 days after policy inception triggers Fraud L1 medium risk.",
            claim=_make_claim(
                claim_id="CLM-M6-012",
                incident_date=date(2026, 6, 3),
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=("guard_7_fraud_l1_clear",),
        ),
        # 13. Policy ambiguous version (overlapping policy versions for incident date)
        EvaluationScenario(
            scenario_id="S13_ambiguous_policy_version",
            description="Overlapping policy versions produce resolution_status='ambiguous_version'.",
            claim=_make_claim(
                claim_id="CLM-M6-013",
                policy_id="POL-AMBIG-M6",
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_1_policy_resolved_and_in_force",
                "guard_2_determinate_not_covered_all_parts",
                "guard_5_all_coverages_and_endorsements_considered",
                "guard_6_clause_and_policy_provenance_valid",
            ),
            policy_service_factory=_service_with_ambiguous_version,
        ),
        # 14. Preliminary source conflict (missing referenced attachment on disk + mixed wording)
        EvaluationScenario(
            scenario_id="S14_preliminary_source_conflict",
            description="Missing referenced attachment on disk blocks early exit at Guard 4.",
            claim=_make_claim(
                claim_id="CLM-M6-014",
                attachments=[
                    AttachmentRef(
                        attachment_type="pdf",
                        original_path="missing-estimate.txt",
                        resolved_path=tmp_path / "missing-estimate.txt",
                        exists=False,
                        filename="missing-estimate.txt",
                    )
                ],
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=("guard_4_no_preliminary_source_conflict",),
        ),
        # 15. Second legitimately eligible C-02 exclusion case (with coherent declared_at timestamp)
        EvaluationScenario(
            scenario_id="S15_eligible_c02_with_declared_at",
            description="Second clean C-02 exclusion with coherent declared_at and zero attachments.",
            claim=_make_claim(
                claim_id="CLM-M6-015",
                incident_date=date(2026, 10, 15),
                declared_at=datetime(2026, 10, 16, 9, 30, tzinfo=timezone.utc),
                declared_amount_eur=1900.0,
                description="Alternator and battery mechanical failure with no collision involved.",
            ),
            expected_early_exit_eligible=True,
            expected_failed_guards=(),
        ),
        # 16. Model-inferred-only exclusion fact (structured incident_type missing)
        EvaluationScenario(
            scenario_id="S16_model_inferred_exclusion_blocked",
            description="Free-text mechanical failure without structured incident_type is model_inferred only.",
            claim=_make_claim(
                claim_id="CLM-M6-016",
                incident_type=None,
                description="Engine failure without a collision.",
            ),
            expected_early_exit_eligible=False,
            expected_failed_guards=(
                "guard_2_determinate_not_covered_all_parts",
                "guard_3_exclusion_fact_provenance_acceptable",
            ),
        ),
    ]


def _run_shadow_vs_enabled_comparison(
    scenarios: list[EvaluationScenario],
    monkeypatch: pytest.MonkeyPatch,
) -> list[ShadowVsEnabledRecord]:
    """Execute every scenario in shadow mode and opt-in enabled mode and compare outcomes."""
    records: list[ShadowVsEnabledRecord] = []

    for sc in scenarios:
        policy_service = sc.policy_service_factory() if sc.policy_service_factory else PolicyService()

        shadow_orch = AgentOrchestrator()
        shadow_calls: list[str] = []
        orig_shadow_s4 = shadow_orch.run_multimodal_with_diagnostics

        def _make_spy(orig_fn, bucket: list[str]):
            def _spy(claim, *, task_instructions=""):
                bucket.append(claim.claim_id)
                return orig_fn(claim, task_instructions=task_instructions)

            return _spy

        monkeypatch.setattr(
            shadow_orch, "run_multimodal_with_diagnostics", _make_spy(orig_shadow_s4, shadow_calls)
        )

        enabled_orch = AgentOrchestrator()
        enabled_calls: list[str] = []
        orig_enabled_s4 = enabled_orch.run_multimodal_with_diagnostics
        monkeypatch.setattr(
            enabled_orch,
            "run_multimodal_with_diagnostics",
            _make_spy(orig_enabled_s4, enabled_calls),
        )

        shadow_pipeline = ClaimsPipeline(
            policy_service=policy_service,
            orchestrator=shadow_orch,
            early_exit_mode="shadow",
        )
        enabled_pipeline = ClaimsPipeline(
            policy_service=policy_service,
            orchestrator=enabled_orch,
            early_exit_mode="enabled",
        )

        res_shadow = shadow_pipeline.run(
            sc.claim,
            allow_inline_policy_fallback=sc.allow_inline_policy_fallback,
        )
        res_enabled = enabled_pipeline.run(
            sc.claim,
            allow_inline_policy_fallback=sc.allow_inline_policy_fallback,
        )

        assert res_shadow.early_exit_used is False
        assert res_shadow.decision_basis == "validated_full_analysis"
        assert res_shadow.early_exit_evaluation is not None
        assert res_enabled.early_exit_evaluation is not None
        assert (
            res_shadow.early_exit_evaluation.early_exit_eligible
            == res_enabled.early_exit_evaluation.early_exit_eligible
            == sc.expected_early_exit_eligible
        )
        assert res_enabled.early_exit_evaluation.failed_guard_ids == sc.expected_failed_guards

        diverged = (
            res_shadow.final_decision.coverage_decision != res_enabled.final_decision.coverage_decision
            or res_shadow.final_decision.fraud_risk != res_enabled.final_decision.fraud_risk
            or res_shadow.final_decision.final_route != res_enabled.final_decision.final_route
            or res_shadow.final_decision.coverage_clause_ids != res_enabled.final_decision.coverage_clause_ids
        )

        if sc.expected_early_exit_eligible:
            # Eligible scenario in enabled mode: skipped S4, preserved preliminary basis, zero divergence!
            assert res_enabled.early_exit_used is True
            assert res_enabled.decision_basis == "preliminary_early_exit"
            assert res_enabled.final_analysis is None
            assert res_enabled.evidence_sufficiency == ()
            assert res_enabled.image_outputs == ()
            assert res_enabled.pdf_outputs == ()
            assert res_enabled.coverage_assessment.stage == "preliminary"
            assert res_enabled.coverage_assessment.fact_basis == "declared"
            assert res_enabled.fraud_assessment.level == "basic"
            assert res_enabled.final_decision.evidence_analysis_status == "not_analyzed_early_exit"
            assert res_enabled.final_decision.fraud_assessment_level == "basic"
            assert len(enabled_calls) == 0
            assert len(shadow_calls) == 1
        else:
            # Ineligible scenario in enabled mode: fell back to full S4 with exact FinalDecision parity!
            assert res_enabled.early_exit_used is False
            assert res_enabled.decision_basis == "validated_full_analysis"
            assert res_enabled.final_analysis is not None
            assert res_enabled.coverage_assessment.stage == "final"
            assert res_enabled.fraud_assessment.level == "full"
            assert len(enabled_calls) == 1
            assert len(shadow_calls) == 1
            assert res_enabled.final_decision == res_shadow.final_decision

        records.append(
            ShadowVsEnabledRecord(
                scenario_id=sc.scenario_id,
                claim_id=sc.claim.claim_id,
                shadow_coverage=res_shadow.final_decision.coverage_decision,
                enabled_coverage=res_enabled.final_decision.coverage_decision,
                shadow_fraud_risk=res_shadow.final_decision.fraud_risk,
                enabled_fraud_risk=res_enabled.final_decision.fraud_risk,
                shadow_route=res_shadow.final_decision.final_route,
                enabled_route=res_enabled.final_decision.final_route,
                shadow_clauses=res_shadow.final_decision.coverage_clause_ids,
                enabled_clauses=res_enabled.final_decision.coverage_clause_ids,
                early_exit_eligible=res_enabled.early_exit_evaluation.early_exit_eligible,
                early_exit_used=res_enabled.early_exit_used,
                shadow_s4_calls=len(shadow_calls),
                enabled_s4_calls=len(enabled_calls),
                shadow_decision_basis=res_shadow.decision_basis,
                enabled_decision_basis=res_enabled.decision_basis,
                decision_diverged=diverged,
            )
        )

    return records


# ---------------------------------------------------------------------------
# 1. Expanded 16-Scenario Shadow-vs-Full Comparison Matrix
# ---------------------------------------------------------------------------


def test_expanded_16_scenario_shadow_vs_enabled_matrix_has_zero_divergence(tmp_path, monkeypatch):
    scenarios = _build_evaluation_matrix(tmp_path)
    assert len(scenarios) == 16

    records = _run_shadow_vs_enabled_comparison(scenarios, monkeypatch)

    eligible_records = [r for r in records if r.early_exit_eligible]
    early_exit_records = [r for r in records if r.early_exit_used]
    fallback_records = [r for r in records if not r.early_exit_used]
    divergences = [r for r in records if r.decision_diverged]

    assert len(eligible_records) == 2
    assert len(early_exit_records) == 2
    assert len(fallback_records) == 14
    assert divergences == []

    # Verify the two legitimately eligible scenarios achieved zero divergence vs full analysis.
    assert {r.scenario_id for r in early_exit_records} == {
        "S01_established_c02_exclusion",
        "S15_eligible_c02_with_declared_at",
    }
    for rec in early_exit_records:
        assert rec.shadow_coverage == rec.enabled_coverage == "not_covered"
        assert rec.shadow_fraud_risk == rec.enabled_fraud_risk == "low"
        assert rec.shadow_route == rec.enabled_route == "automatic"
        assert rec.shadow_clauses == rec.enabled_clauses == ("C-01", "C-02")
        assert rec.shadow_s4_calls == 1
        assert rec.enabled_s4_calls == 0
        assert rec.shadow_decision_basis == "validated_full_analysis"
        assert rec.enabled_decision_basis == "preliminary_early_exit"

    # Verify Scenario 11 (unprocessed PDF with hidden C-04 contradiction) was blocked from early exit!
    s11 = next(r for r in records if r.scenario_id == "S11_unprocessed_material_pdf_c04_trap")
    assert s11.early_exit_eligible is False
    assert s11.early_exit_used is False
    assert s11.enabled_s4_calls == 1


# ---------------------------------------------------------------------------
# 2. Execution Modes, Default Mode Policy & Official 4 Golden Synthetic Claims
# ---------------------------------------------------------------------------


def test_default_mode_is_shadow_and_all_four_golden_claims_preserve_full_analysis(monkeypatch):
    default_pipeline = ClaimsPipeline()
    assert default_pipeline.early_exit_mode == "shadow"

    orch = AgentOrchestrator()
    s4_calls: list[str] = []
    orig_s4 = orch.run_multimodal_with_diagnostics

    def spy_s4(claim, *, task_instructions=""):
        s4_calls.append(claim.claim_id)
        return orig_s4(claim, task_instructions=task_instructions)

    monkeypatch.setattr(orch, "run_multimodal_with_diagnostics", spy_s4)

    disabled_pipeline = ClaimsPipeline(early_exit_mode="disabled")
    shadow_pipeline = ClaimsPipeline(early_exit_mode="shadow")
    enabled_pipeline = ClaimsPipeline(orchestrator=orch, early_exit_mode="enabled")

    expected = {
        "CLM-SYN-001": ("covered", "low", "automatic"),
        "CLM-SYN-002": ("undetermined", "unknown", "human_review"),
        "CLM-SYN-003": ("undetermined", "high", "fraud_review"),
        # CLM-SYN-004: documented ungrounded third_party_liability discrepancy preserved honestly!
        "CLM-SYN-004": ("undetermined", "low", "human_review"),
    }

    for cid, (exp_cov, exp_fraud, exp_route) in expected.items():
        res_dis = disabled_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)
        res_sha = shadow_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)
        res_ena = enabled_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)

        # None of the 4 official synthetic claims passes all 7 guards -> ZERO early exit!
        assert res_dis.early_exit_used is False
        assert res_sha.early_exit_used is False
        assert res_ena.early_exit_used is False
        assert res_ena.early_exit_evaluation is not None
        assert res_ena.early_exit_evaluation.early_exit_eligible is False

        # Exact parity across disabled, shadow, and enabled modes.
        assert res_dis.final_decision == res_sha.final_decision == res_ena.final_decision
        assert res_ena.final_decision.coverage_decision == exp_cov
        assert res_ena.final_decision.fraud_risk == exp_fraud
        assert res_ena.final_decision.final_route == exp_route

    # All 4 official claims executed the full S4 pipeline even in enabled mode.
    assert s4_calls == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


# ---------------------------------------------------------------------------
# 3. Early-Exit Provenance Audit & Guard Safety Hardening
# ---------------------------------------------------------------------------


def test_early_exit_final_decision_preserves_preliminary_provenance_and_limitations():
    claim = _make_claim(claim_id="CLM-M6-PROV-001")
    pipeline = ClaimsPipeline(early_exit_mode="enabled")
    res = pipeline.run(claim)

    assert res.early_exit_used is True
    assert res.decision_basis == "preliminary_early_exit"
    assert res.final_analysis is None
    assert res.coverage_assessment.stage == "preliminary"
    assert res.coverage_assessment.fact_basis == "declared"
    assert res.fraud_assessment.level == "basic"

    fd = res.final_decision
    assert fd.coverage_decision == "not_covered"
    assert fd.fraud_risk == "low"
    assert fd.fraud_assessment_level == "basic"
    assert fd.evidence_analysis_status == "not_analyzed_early_exit"
    assert fd.final_route == "automatic"
    assert fd.coherence_passed is True
    assert fd.policy_id == "POL-SYN-AUTO-003"
    assert fd.policy_source_revision == res.policy_package.source_revision_id
    assert fd.policy_validity_status == "in_force"
    assert fd.coverage_clause_ids == ("C-01", "C-02")
    assert "ev-form-incident-description" in fd.evidence_ids
    assert "early_exit_preliminary_basis" in fd.reason_codes
    assert "evidence_not_analyzed_early_exit" in fd.reason_codes

    joined_limits = " ".join(fd.limitations)
    assert "stage='preliminary'" in joined_limits
    assert "fact-declared-mechanical-failure" in joined_limits
    assert "guard_1_policy_resolved_and_in_force" in joined_limits
    assert "guard_7_fraud_l1_clear" in joined_limits
    assert "level='basic'" in joined_limits

    # Must NEVER represent an early-exit decision as full analysis.
    assert fd.evidence_analysis_status != "analyzed"
    assert isinstance(res.model_dump(mode="json"), dict)


def test_fraud_l1_unknown_or_incomplete_blocks_early_exit_in_enabled_mode(monkeypatch):
    claim = _make_claim(claim_id="CLM-M6-L1-UNK")

    # Case A: Fraud L1 returns risk="unknown" due to a blocked mandatory check -> fallback to S4.
    unknown_l1 = ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="basic",
        risk="unknown",
        checks=(
            FraudCheckRecord(
                check_id="l1_mandatory_input_check",
                status="blocked_missing_evidence",
                mandatory=True,
                detail="Applicable mandatory L1 input unavailable.",
            ),
        ),
        unknown_reasons=("Mandatory L1 screening input unavailable.",),
        investigation_recommended=False,
        escalation_required=True,
        explanation="Fraud L1 risk is unknown.",
    )

    monkeypatch.setattr(
        "vericlaim.orchestration.pipeline.evaluate_fraud_l1",
        lambda *args, **kwargs: unknown_l1,
    )

    orch = AgentOrchestrator()
    s4_calls: list[str] = []
    orig_s4 = orch.run_multimodal_with_diagnostics

    def spy_s4(c, *, task_instructions=""):
        s4_calls.append(c.claim_id)
        return orig_s4(c, task_instructions=task_instructions)

    monkeypatch.setattr(orch, "run_multimodal_with_diagnostics", spy_s4)

    res = ClaimsPipeline(orchestrator=orch, early_exit_mode="enabled").run(claim)
    assert res.early_exit_used is False
    assert res.decision_basis == "validated_full_analysis"
    assert res.early_exit_evaluation is not None
    assert res.early_exit_evaluation.early_exit_eligible is False
    assert "guard_7_fraud_l1_clear" in res.early_exit_evaluation.failed_guard_ids
    assert s4_calls == ["CLM-M6-L1-UNK"]


def test_hardened_guards_block_incomplete_l1_extend_endorsement_and_tampered_evidence_id():
    service = PolicyService()
    engine = CoverageEngine()
    claim = _make_claim(claim_id="CLM-M6-GUARD-HARDEN")
    base_store = _base_store_for(claim)
    facts = extract_basic_claim_facts(claim, base_store)
    pkg = service.resolve("POL-SYN-AUTO-003", claim.incident.incident_date)
    l1 = evaluate_fraud_l1(claim, policy_package=pkg, evidence_store=base_store)
    manifest = evaluate_manifest(pkg, claim, facts)
    prelim = engine.evaluate_preliminary(pkg, facts, l1, manifest, evidence_store=base_store)

    # 1. Incomplete Fraud L1 (empty checks tuple, no mandatory check completed clear) fails Guard 7.
    hollow_l1 = ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="basic",
        risk="low",
        checks=(),
        investigation_recommended=False,
        escalation_required=False,
        explanation="Hollow L1 with zero checks.",
    )
    ev_hollow = evaluate_early_exit_guards(
        pkg, facts, prelim, hollow_l1, manifest, claim=claim, evidence_store=base_store
    )
    assert ev_hollow.early_exit_eligible is False
    assert "guard_7_fraud_l1_clear" in ev_hollow.failed_guard_ids

    # 2. Tampered supporting_evidence_id not in EvidenceStore fails Guard 6.
    tampered_prelim = CoverageAssessment(
        **{**prelim.model_dump(), "supporting_evidence_ids": ("ev-forged-999",)}
    )
    ev_tampered = evaluate_early_exit_guards(
        pkg, facts, tampered_prelim, l1, manifest, claim=claim, evidence_store=base_store
    )
    assert ev_tampered.early_exit_eligible is False
    assert "guard_6_clause_and_policy_provenance_valid" in ev_tampered.failed_guard_ids

    # 3. Coverage-extending endorsement (effect='extend_coverage') fails Guard 5.
    clauses, contract_ref, contract_sha = parse_policy_contract(DEFAULT_CONTRACT_PATH)
    ext_cat = PolicyCatalogue(
        entries=(
            PolicyCatalogEntry(
                policy_id="POL-EXT-M6",
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 12, 31),
                raw_coverages=("collision_damage",),
                deductible_eur=300.0,
                source_ref="custom#POL-EXT-M6",
                endorsements=(
                    EndorsementRule(
                        endorsement_id="end-extend-mech",
                        effect="extend_coverage",
                        target_coverages=("collision_damage",),
                        clause_ids=("C-01",),
                        description="Extends coverage scope.",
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
    pkg_ext = PolicyService(ext_cat).resolve("POL-EXT-M6", claim.incident.incident_date)
    m_ext = evaluate_manifest(pkg_ext, claim, facts)
    p_ext = engine.evaluate_preliminary(pkg_ext, facts, l1, m_ext, evidence_store=base_store)
    ev_ext = evaluate_early_exit_guards(
        pkg_ext, facts, p_ext, l1, m_ext, claim=claim, evidence_store=base_store
    )
    assert ev_ext.early_exit_eligible is False
    assert "guard_5_all_coverages_and_endorsements_considered" in ev_ext.failed_guard_ids

    # 4. Unprocessed attachment even when claim=None is caught via manifest_result.existing_attachment_count!
    manifest_with_att = manifest.model_copy(update={"existing_attachment_count": 1})
    ev_no_claim = evaluate_early_exit_guards(
        pkg, facts, prelim, l1, manifest_with_att, claim=None, evidence_store=base_store
    )
    assert ev_no_claim.early_exit_eligible is False
    assert "guard_4_no_preliminary_source_conflict" in ev_no_claim.failed_guard_ids


def test_claim_pipeline_result_forbids_incoherent_early_exit_states():
    claim = _make_claim(claim_id="CLM-M6-INVARIANT")
    res_early = ClaimsPipeline(early_exit_mode="enabled").run(claim)
    assert res_early.early_exit_used is True

    # Cannot mark early_exit_used=True while claiming shadow mode.
    with pytest.raises(ValidationError, match="early_exit_mode='enabled'"):
        ClaimPipelineResult(**{**res_early.model_dump(), "early_exit_mode": "shadow"})

    # Cannot mark early_exit_used=True while claiming validated_full_analysis basis.
    with pytest.raises(ValidationError, match="preliminary_early_exit"):
        ClaimPipelineResult(
            **{**res_early.model_dump(), "decision_basis": "validated_full_analysis"}
        )

    # Cannot mark early_exit_used=False when final_analysis is None.
    with pytest.raises(ValidationError, match="final_analysis"):
        ClaimPipelineResult(
            **{
                **res_early.model_dump(),
                "early_exit_used": False,
                "decision_basis": "validated_full_analysis",
            }
        )
