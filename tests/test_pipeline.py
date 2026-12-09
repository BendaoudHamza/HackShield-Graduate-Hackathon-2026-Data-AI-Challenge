"""Automated tests for VeriClaim: 4 synthetic cases, blind arbiter isolation, and perturbations."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.arbiter import run_blind_arbiter, validate_citations
from vericlaim.config import Settings
from vericlaim.orchestrator import process_claim
from vericlaim.schemas import ConsistencyReport, EvidenceItem, EvidenceStore, FraudAssessment


CONTRACT_MD = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
SYN_DIR = ROOT / "data" / "synthetic-dataset"
SAMPLE_DIR = ROOT / "data" / "sample-claim"
OFFLINE_SETTINGS = Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT)


def _load_synthetic():
    claims = json.loads((SYN_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((SYN_DIR / "policies.json").read_text(encoding="utf-8"))}
    expected = {e["claim_id"]: e for e in json.loads((SYN_DIR / "expected-results.json").read_text(encoding="utf-8"))}
    return claims, policies, expected


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_synthetic_cases_match_expected_results(claim_id: str) -> None:
    claims, policies, expected = _load_synthetic()
    claim = next(c for c in claims if c["claim_id"] == claim_id)
    exp = expected[claim_id]

    decision, store = process_claim(
        claim_data=claim,
        policy_data=policies[claim["policy_id"]],
        base_dir=SYN_DIR,
        contract_md_path=CONTRACT_MD,
        settings=OFFLINE_SETTINGS,
    )

    assert decision.decision == exp["coverage_decision"]
    assert decision.route == exp["route"]
    assert decision.fraud_risk == exp["fraud_risk"]
    for req_cit in exp["required_citations"]:
        assert req_cit in decision.citations

    # 100% of citations must exist in the EvidenceStore
    ok, invalid = validate_citations(decision.citations, store)
    assert ok, f"Invalid citations detected: {invalid}"

    if claim_id == "CLM-SYN-001":
        assert decision.eligible_amount_eur == 1550.0
        assert decision.needs_human_review is False
    elif claim_id in {"CLM-SYN-002", "CLM-SYN-003"}:
        assert decision.needs_human_review is True


def test_sample_claim_demo() -> None:
    claim = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    decision, store = process_claim(
        claim_data=claim,
        policy_data=claim["policy"],
        base_dir=SAMPLE_DIR,
        contract_md_path=CONTRACT_MD,
        settings=OFFLINE_SETTINGS,
    )
    assert decision.claim_id == "CLM-DEMO-001"
    assert decision.decision == "covered"
    assert decision.route == "automatic"
    assert decision.eligible_amount_eur == 1550.0
    assert len(store.evidences) >= 5


def test_blind_arbiter_runs_without_raw_files() -> None:
    """Architectural test: arbiter executes solely on an in-memory EvidenceStore with no files."""
    store = EvidenceStore(
        claim_id="CLM-BLIND-001",
        domain="auto",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                claim="Incident le 2026-11-17.",
                confidence=1.0,
            ),
            EvidenceItem(
                evidence_id="ev-pdf-estimate-amount",
                source_type="pdf",
                claim="Devis de 1000 EUR.",
                confidence=0.99,
                attributes={"amount_eur": 1000.0},
            ),
            EvidenceItem(
                evidence_id="ev-policy-summary",
                source_type="contract",
                claim="Franchise 200 EUR.",
                confidence=1.0,
                attributes={"deductible_eur": 200.0},
            ),
            EvidenceItem(
                evidence_id="ev-contract-c-01",
                source_type="contract",
                claim="Clause C-01",
                confidence=0.98,
                attributes={"clause_id": "C-01"},
            ),
            EvidenceItem(
                evidence_id="ev-contract-c-05",
                source_type="contract",
                claim="Clause C-05",
                confidence=0.98,
                attributes={"clause_id": "C-05"},
            ),
        ],
        fraud=FraudAssessment(score=0.05, signals=[], risk_level="low"),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )
    arbiter_decision, _ = run_blind_arbiter(store, settings=OFFLINE_SETTINGS)
    assert arbiter_decision.decision == "covered"
    assert arbiter_decision.eligible_amount_eur == 800.0
    ok, invalid = validate_citations(arbiter_decision.citations, store)
    assert ok and not invalid


def test_perturbation_missing_attachment_routes_to_human_review() -> None:
    claims, policies, _ = _load_synthetic()
    broken_claim = dict(claims[0])
    broken_claim["claim_id"] = "CLM-PERTURB-MISSING"
    broken_claim["attachments"] = ["../sample-claim/fichier-inexistant.txt"]

    decision, _ = process_claim(
        claim_data=broken_claim,
        policy_data=policies[broken_claim["policy_id"]],
        base_dir=SYN_DIR,
        contract_md_path=CONTRACT_MD,
        settings=OFFLINE_SETTINGS,
    )
    assert decision.needs_human_review is True
    assert decision.route == "human_review"
    assert decision.error_state == "needs_human_review"


def test_perturbation_hallucinated_citation_is_rejected() -> None:
    store = EvidenceStore(
        claim_id="CLM-HALLUCINATION",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                claim="Date 2026-11-17",
                confidence=1.0,
            )
        ],
    )
    ok, invalid = validate_citations(["ev-form-incident-date", "ev-invented-by-llm", "C-99"], store)
    assert ok is False
    assert "ev-invented-by-llm" in invalid
    assert "C-99" in invalid


def test_perturbation_invalid_input() -> None:
    decision, _ = process_claim(
        claim_data={"claim_id": ""},
        policy_data={},
        base_dir=SYN_DIR,
        contract_md_path=CONTRACT_MD,
        settings=OFFLINE_SETTINGS,
    )
    assert decision.error_state == "invalid_input"
    assert decision.needs_human_review is True
