"""End-to-end integration tests for Milestone 4 (Full ClaimsPipeline without Early Exit)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.agents.generator import GeneratorAgent
from vericlaim.coverage import CoverageAssessment, CoverageEngine
from vericlaim.ingestion import load_synthetic_claim
from vericlaim.orchestration import (
    AgentOrchestrator,
    ClaimPipelineResult,
    ClaimsPipeline,
)
from vericlaim.policy import (
    DEFAULT_CONTRACT_PATH,
    PolicyCatalogEntry,
    PolicyCatalogue,
    PolicyService,
    parse_policy_contract,
)
from vericlaim.schemas.agent_contracts import GeneratorInput, GeneratorOutput
from vericlaim.schemas.analysis import ConsistencyFinding, EvidenceRelevance
from vericlaim.schemas.claim import AttachmentRef

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"
EXPECTED_RESULTS_PATH = SYN_DIR / "expected-results.json"
SAMPLE_CLAIM_PATH = REPO_ROOT / "data" / "sample-claim" / "claim.json"


def _expected_by_id() -> dict[str, dict]:
    raw = json.loads(EXPECTED_RESULTS_PATH.read_text(encoding="utf-8"))
    return {entry["claim_id"]: entry for entry in raw}


# ---------------------------------------------------------------------------
# 1–4. Official Synthetic Claims (CLM-SYN-001 through CLM-SYN-004)
# ---------------------------------------------------------------------------


def test_e2e_clm_syn_001_covered_low_automatic_with_deductible_and_citations():
    expected = _expected_by_id()["CLM-SYN-001"]
    pipeline = ClaimsPipeline()

    result = pipeline.run_from_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    assert isinstance(result, ClaimPipelineResult)
    assert result.claim_id == "CLM-SYN-001"
    assert result.early_exit_used is False
    assert result.policy_package.resolution_status == "resolved"
    assert result.policy_package.validity_status == "in_force"
    assert result.final_analysis.validation_passed is True
    assert len(result.image_outputs) == 1
    assert len(result.pdf_outputs) == 1
    assert result.image_outputs[0].status == "analyzed"
    assert result.pdf_outputs[0].status == "extracted"

    assert result.coverage_assessment.stage == "final"
    assert result.coverage_assessment.decision == expected["coverage_decision"] == "covered"
    assert result.coverage_assessment.deductible is not None
    assert result.coverage_assessment.deductible.eligible_repair_amount_eur == 1850.0
    assert result.coverage_assessment.deductible.deductible_eur == 300.0
    assert result.coverage_assessment.deductible.payable_amount_eur == 1550.0

    assert result.fraud_l1.level == "basic"
    assert result.fraud_l1.risk == "low"
    assert result.fraud_assessment.level == "full"
    assert result.fraud_assessment.risk == expected["fraud_risk"] == "low"

    assert result.final_decision.final_route == expected["route"] == "automatic"
    assert result.final_decision.coherence_passed is True
    assert result.final_decision.eligible_amount_eur == 1550.0
    for cid in expected["required_citations"]:
        assert cid in result.final_decision.all_clause_ids

    eval_dict = result.to_evaluator_dict()
    assert eval_dict["route"] == "automatic"
    assert eval_dict["eligible_amount_eur"] == 1550.0
    assert eval_dict["needs_human_review"] is False
    assert isinstance(result.model_dump(mode="json"), dict)


def test_e2e_clm_syn_002_undetermined_unknown_human_review_missing_evidence_not_fraud():
    expected = _expected_by_id()["CLM-SYN-002"]
    pipeline = ClaimsPipeline()

    result = pipeline.run_from_synthetic_claim("CLM-SYN-002", CLAIMS_PATH, POLICIES_PATH)

    assert result.early_exit_used is False
    assert result.coverage_assessment.decision == expected["coverage_decision"] == "undetermined"
    assert result.fraud_assessment.risk == expected["fraud_risk"] == "unknown"
    assert result.fraud_assessment.signals == ()
    assert result.final_decision.final_route == expected["route"] == "human_review"
    assert result.final_decision.coherence_passed is True
    assert result.final_decision.eligible_amount_eur is None
    for cid in expected["required_citations"]:
        assert cid in result.final_decision.all_clause_ids

    reqs = {r.requirement_id: r for r in result.evidence_sufficiency}
    assert reqs["req-c03-incident-description"].status == "satisfied"
    assert reqs["req-c03-reasonable-damage-evidence"].status == "present"
    assert reqs["req-c03-reasonable-damage-evidence"].blocks_decision is True
    assert len(result.image_outputs) == 1
    assert result.image_outputs[0].status == "no_damage_detected"
    assert result.pdf_outputs == ()


def test_e2e_clm_syn_003_undetermined_high_fraud_review_preserves_coverage_and_cites_c04():
    expected = _expected_by_id()["CLM-SYN-003"]
    pipeline = ClaimsPipeline()

    result = pipeline.run_from_synthetic_claim("CLM-SYN-003", CLAIMS_PATH, POLICIES_PATH)

    assert result.early_exit_used is False
    assert result.coverage_assessment.decision == expected["coverage_decision"] == "undetermined"
    assert result.fraud_assessment.risk == expected["fraud_risk"] == "high"
    assert result.final_decision.coverage_decision == "undetermined"
    assert result.final_decision.final_route == expected["route"] == "fraud_review"
    assert result.final_decision.coherence_passed is True
    for cid in expected["required_citations"]:
        assert cid in result.final_decision.all_clause_ids

    assert len(result.fraud_assessment.signals) >= 2
    valid_eids = {ev.evidence_id for ev in result.evidence_store.evidences}
    for sig in result.fraud_assessment.signals:
        assert sig.evidence_ids
        assert all(eid in valid_eids for eid in sig.evidence_ids)
        assert "not proof of fraud" in sig.description.lower()


def test_e2e_clm_syn_004_documents_unresolved_policy_scope_discrepancy_honestly():
    """Known unresolved source discrepancy on CLM-SYN-004:
    - Organizer expected-results.json expects not_covered / automatic / C-02.
    - Actual POL-SYN-AUTO-004 declares only `third_party_liability` (no `collision_damage`),
      while C-02 applies strictly to `collision_damage` and auto-policy-synthetic.md has no
      contractual rule for `third_party_liability`.
    - Current honest coherent pipeline output: coverage=undetermined, fraud=low, route=human_review.
    """
    pipeline = ClaimsPipeline()
    result = pipeline.run_from_synthetic_claim("CLM-SYN-004", CLAIMS_PATH, POLICIES_PATH)

    assert result.early_exit_used is False
    assert result.policy_package.resolution_status == "resolved"
    assert result.policy_package.validity_status == "in_force"

    # Honest M2 coverage behavior preserved (no hardcoded CLM-SYN-004, no invented rule).
    assert result.coverage_assessment.decision == "undetermined"
    assert "unsupported_declared_coverage_rule" in result.coverage_assessment.reason_codes
    assert "c02_scope_limited_to_collision_damage" in result.coverage_assessment.reason_codes

    # Non-applicable bodywork estimate excluded from cross-modal fraud checks -> low risk.
    assert result.fraud_assessment.risk == "low"
    assert result.fraud_assessment.signals == ()

    # Coherent undetermined + low routes safely to human_review until business rule is decided.
    assert result.final_decision.coverage_decision == "undetermined"
    assert result.final_decision.fraud_risk == "low"
    assert result.final_decision.final_route == "human_review"
    assert result.final_decision.coherence_passed is True


# ---------------------------------------------------------------------------
# 5. Sample Claim (inline policy + unknown validity dates)
# ---------------------------------------------------------------------------


def test_e2e_sample_claim_inline_policy_unknown_validity_dates():
    pipeline = ClaimsPipeline()
    result = pipeline.run_from_sample_claim(SAMPLE_CLAIM_PATH)

    assert result.claim_id == "CLM-DEMO-001"
    assert result.early_exit_used is False
    assert result.policy_package.policy_id == "POL-SYN-001"
    assert result.policy_package.resolution_status == "resolved"
    assert result.policy_package.validity_status == "unknown"
    assert result.policy_package.source_policy_version is None
    assert result.policy_package.declared_coverages[0].raw_name == "dommages collision"
    assert result.policy_package.declared_coverages[0].canonical_name == "collision_damage"

    assert result.coverage_assessment.decision == "undetermined"
    assert "policy_validity_unknown" in result.coverage_assessment.reason_codes
    assert result.fraud_assessment.risk == "low"
    assert result.final_decision.final_route == "human_review"
    assert result.final_decision.coherence_passed is True
    assert len(result.image_outputs) == 3
    assert len(result.pdf_outputs) == 1


# ---------------------------------------------------------------------------
# 6. Policy Resolution Failure (not_found & ambiguous_version)
# ---------------------------------------------------------------------------


def test_e2e_policy_resolution_failure_not_found_and_ambiguous_version():
    clauses, contract_ref, contract_sha = parse_policy_contract(DEFAULT_CONTRACT_PATH)

    # A. Policy ID absent from catalogue (not_found).
    empty_cat = PolicyCatalogue(
        entries=(),
        clauses=clauses,
        policy_source_ref="empty.json",
        policy_source_sha256=None,
        contract_source_ref=contract_ref,
        contract_source_sha256=contract_sha,
    )
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    res_nf = ClaimsPipeline(policy_service=PolicyService(empty_cat)).run(claim)

    assert res_nf.policy_package.resolution_status == "not_found"
    assert res_nf.policy_package.validity_status == "unknown"
    assert res_nf.coverage_assessment.decision == "undetermined"
    assert "policy_not_found" in res_nf.coverage_assessment.reason_codes
    assert res_nf.final_decision.final_route == "human_review"
    assert res_nf.final_decision.coherence_passed is True

    # B. Overlapping versions for same policy_id (ambiguous_version).
    overlap_cat = PolicyCatalogue(
        entries=(
            PolicyCatalogEntry(
                policy_id="POL-SYN-AUTO-001",
                source_policy_version="2026-A",
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 12, 31),
                raw_coverages=("collision_damage",),
                deductible_eur=300.0,
                source_ref="overlap#A",
            ),
            PolicyCatalogEntry(
                policy_id="POL-SYN-AUTO-001",
                source_policy_version="2026-B",
                effective_from=date(2026, 6, 1),
                effective_to=date(2027, 5, 31),
                raw_coverages=("collision_damage",),
                deductible_eur=500.0,
                source_ref="overlap#B",
            ),
        ),
        clauses=clauses,
        policy_source_ref="overlap.json",
        policy_source_sha256=None,
        contract_source_ref=contract_ref,
        contract_source_sha256=contract_sha,
    )
    res_amb = ClaimsPipeline(policy_service=PolicyService(overlap_cat)).run(claim)
    assert res_amb.policy_package.resolution_status == "ambiguous_version"
    assert res_amb.policy_package.validity_status == "unknown"
    assert res_amb.coverage_assessment.decision == "undetermined"
    assert res_amb.final_decision.final_route == "human_review"


# ---------------------------------------------------------------------------
# 7 & 8. Unusable PDF vs Missing PDF & Multimodal Image/PDF Failure Diagnostics
# ---------------------------------------------------------------------------


def test_e2e_distinguishes_missing_pdf_from_unusable_corrupt_and_scanned_pdf(tmp_path: Path):
    base_claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    pipeline = ClaimsPipeline()

    # A. Missing damage attachments entirely -> status='missing', fraud='unknown', human_review.
    missing_claim = base_claim.model_copy(update={"attachments": []})
    res_missing = pipeline.run(missing_claim)
    reqs_missing = {r.requirement_id: r for r in res_missing.evidence_sufficiency}
    assert reqs_missing["req-c03-reasonable-damage-evidence"].status == "missing"
    assert res_missing.pdf_outputs == ()
    assert res_missing.image_outputs == ()
    assert res_missing.coverage_assessment.decision == "undetermined"
    assert res_missing.fraud_assessment.risk == "unknown"
    assert res_missing.final_decision.final_route == "human_review"

    # B. Corrupt/unreadable PDF submitted -> pdf_outputs status='failed', requirement status='unusable'.
    corrupt_pdf = tmp_path / "corrupt-estimate.pdf"
    corrupt_pdf.write_bytes(b"NOT_A_VALID_PDF_HEADER_DATA")
    corrupt_claim = base_claim.model_copy(
        update={
            "attachments": [
                AttachmentRef(
                    attachment_type="pdf",
                    original_path="corrupt-estimate.pdf",
                    resolved_path=corrupt_pdf,
                    exists=True,
                    filename="corrupt-estimate.pdf",
                )
            ]
        }
    )
    res_corrupt = pipeline.run(corrupt_claim)
    reqs_corrupt = {r.requirement_id: r for r in res_corrupt.evidence_sufficiency}
    assert len(res_corrupt.pdf_outputs) == 1
    assert res_corrupt.pdf_outputs[0].status == "failed"
    assert reqs_corrupt["req-c03-reasonable-damage-evidence"].status == "unusable"
    assert res_corrupt.coverage_assessment.decision == "undetermined"
    assert res_corrupt.fraud_assessment.risk == "unknown"
    assert res_corrupt.final_decision.final_route == "human_review"

    # C. Scanned PDF requiring OCR + unsupported raster JPG -> structured diagnostics preserved.
    scanned_pdf = tmp_path / "scanned-estimate.pdf"
    scanned_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Page >>\nendobj\n%%EOF\n")
    raster_jpg = tmp_path / "damage-photo.jpg"
    raster_jpg.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")
    multimodal_fail_claim = base_claim.model_copy(
        update={
            "attachments": [
                AttachmentRef(
                    attachment_type="pdf",
                    original_path="scanned-estimate.pdf",
                    resolved_path=scanned_pdf,
                    exists=True,
                    filename="scanned-estimate.pdf",
                ),
                AttachmentRef(
                    attachment_type="image",
                    original_path="damage-photo.jpg",
                    resolved_path=raster_jpg,
                    exists=True,
                    filename="damage-photo.jpg",
                ),
            ]
        }
    )
    res_mm = pipeline.run(multimodal_fail_claim)
    reqs_mm = {r.requirement_id: r for r in res_mm.evidence_sufficiency}
    assert len(res_mm.pdf_outputs) == 1
    assert res_mm.pdf_outputs[0].status == "scanned_ocr_required"
    assert len(res_mm.image_outputs) == 1
    assert res_mm.image_outputs[0].status == "unsupported"
    assert reqs_mm["req-c03-reasonable-damage-evidence"].status == "unusable"
    assert res_mm.coverage_assessment.decision == "undetermined"
    assert res_mm.fraud_assessment.risk == "unknown"
    assert res_mm.final_decision.final_route == "human_review"


# ---------------------------------------------------------------------------
# 9. Reflection Rejection (observable technical/validation failure -> human_review)
# ---------------------------------------------------------------------------


def test_e2e_reflection_rejection_produces_observable_failure_and_human_review():
    class HallucinatingGenerator(GeneratorAgent):
        def run(self, generator_input: GeneratorInput) -> GeneratorOutput:
            ctx = generator_input.context
            return GeneratorOutput(
                claim_id=ctx.claim_id,
                incident_category="collision",
                relevance_assessments=[
                    EvidenceRelevance(
                        evidence_id="ev-hallucinated-999",
                        status="relevant",
                        reason="Fabricated ID to trigger Phase 3 structural rejection.",
                        evidence_domain="unknown",
                    )
                ],
                consistency_findings=[
                    ConsistencyFinding(
                        check="evidence_sufficiency",
                        outcome="consistent",
                        message="Fabricated consistent finding.",
                    )
                ],
            )

    orchestrator = AgentOrchestrator(generator=HallucinatingGenerator())
    pipeline = ClaimsPipeline(orchestrator=orchestrator)
    result = pipeline.run_from_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    assert result.final_analysis.reflection_decision == "rejected"
    assert result.final_analysis.validation_passed is False
    assert result.coverage_assessment.decision == "undetermined"
    assert "evidence_validation_failed" in result.coverage_assessment.reason_codes
    assert result.fraud_assessment.risk == "unknown"
    assert result.final_decision.evidence_analysis_status == "failed"
    assert result.final_decision.coherence_passed is False
    assert result.final_decision.final_route == "human_review"
    assert "processing_or_coherence_failure" in result.final_decision.reason_codes


# ---------------------------------------------------------------------------
# 10. Invalid Provenance Fails Closed to human_review
# ---------------------------------------------------------------------------


def test_e2e_invalid_provenance_from_tampered_coverage_fails_closed_to_human_review():
    class TamperedCoverageEngine(CoverageEngine):
        def evaluate(self, *args, **kwargs) -> CoverageAssessment:
            real = super().evaluate(*args, **kwargs)
            return CoverageAssessment(
                **{
                    **real.model_dump(),
                    "applicable_clause_ids": ("C-99",),
                    "supporting_evidence_ids": ("ev-forged-id",),
                }
            )

    pipeline = ClaimsPipeline(coverage_engine=TamperedCoverageEngine())
    result = pipeline.run_from_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    assert result.final_decision.coherence_passed is False
    assert result.final_decision.final_route == "human_review"
    assert "coverage_provenance_invalid" in result.final_decision.reason_codes
    assert "C-99" not in result.final_decision.all_clause_ids
    assert "ev-forged-id" not in result.final_decision.evidence_ids


# ---------------------------------------------------------------------------
# 11. No Accidental Early Exit — All 4 Synthetic Claims Run Full Evidence Path
# ---------------------------------------------------------------------------


def test_e2e_no_early_exit_all_four_synthetic_claims_run_full_evidence_analysis(monkeypatch):
    orchestrator = AgentOrchestrator()
    executed_claims: list[str] = []
    original = orchestrator.run_multimodal_with_diagnostics

    def spy_run(claim, *, task_instructions=""):
        executed_claims.append(claim.claim_id)
        return original(claim, task_instructions=task_instructions)

    monkeypatch.setattr(orchestrator, "run_multimodal_with_diagnostics", spy_run)
    pipeline = ClaimsPipeline(orchestrator=orchestrator)

    for claim_id in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
        res = pipeline.run_from_synthetic_claim(claim_id, CLAIMS_PATH, POLICIES_PATH)
        assert res.early_exit_used is False
        assert res.final_decision.evidence_analysis_status != "not_analyzed_early_exit"

    assert executed_claims == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


def test_claim_pipeline_result_is_immutable():
    pipeline = ClaimsPipeline()
    res = pipeline.run_from_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    with pytest.raises(ValidationError):
        res.claim_id = "MUTATED"  # type: ignore[misc]
