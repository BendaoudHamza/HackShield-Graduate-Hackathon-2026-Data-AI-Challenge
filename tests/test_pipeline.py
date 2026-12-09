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
from vericlaim.schemas import ArbiterDecision, ConsistencyReport, EvidenceItem, EvidenceStore, FraudAssessment


CONTRACT_MD = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
SYN_DIR = ROOT / "data" / "synthetic-dataset"
SAMPLE_DIR = ROOT / "data" / "sample-claim"
OFFLINE_SETTINGS = Settings(gemini_api_key="", gemini_model="gemini-2.5-flash", project_root=ROOT)


def _load_synthetic():
    claims = json.loads((SYN_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((SYN_DIR / "policies.json").read_text(encoding="utf-8"))}
    expected = {e["claim_id"]: e for e in json.loads((SYN_DIR / "expected-results.json").read_text(encoding="utf-8"))}
    return claims, policies, expected


@pytest.fixture
def clean_case():
    claims, policies, _ = _load_synthetic()
    claim = claims[0]
    return claim, policies[claim["policy_id"]]


def analyze(case, base_dir=SYN_DIR, contract=CONTRACT_MD):
    return process_claim(*case, base_dir, contract, OFFLINE_SETTINGS)


def test_zero_shot_disagreement_requires_review(clean_case, monkeypatch):
    monkeypatch.setenv("VERICLAIM_NLI_MODEL", "test-model")
    monkeypatch.setattr("vericlaim.routing._classifier", lambda: lambda *a, **kw: {
        "labels": ["mechanical breakdown"], "scores": [0.98],
    })
    decision, store = analyze(clean_case)
    assert store.classification.method == "zero_shot"
    assert store.classification.label == "mechanical_failure"
    assert decision.route == "human_review"


@pytest.mark.parametrize("text", ["", "Date du devis: 2026-11-18", "Total TTC: -100 EUR",
                                  "Total TTC: 1850 EUR\nDate du devis: 2026-02-30"])
def test_unusable_estimate(clean_case, tmp_path, text):
    (tmp_path / "estimate.txt").write_text(text, encoding="utf-8")
    clean_case[0]["attachments"] = ["estimate.txt"]
    decision, store = analyze(clean_case, tmp_path)
    assert (decision.route, decision.eligible_amount_eur) == ("human_review", None)
    assert "C-05" not in store.valid_citation_ids()


@pytest.mark.parametrize(("field", "value"), [("date", "2026-02-30"), ("date", None),
                                              ("description", "  "), ("type", "")])
def test_invalid_declaration(clean_case, field, value):
    clean_case[0]["incident"][field] = value
    decision, _ = analyze(clean_case)
    assert (decision.route, decision.error_state) == ("human_review", "invalid_input")


@pytest.mark.parametrize(("field", "value"), [("effective_to", "2026-11-16"), ("effective_from", "2026-11-18"),
                                              ("effective_from", "invalid"), ("effective_from", None),
                                              ("coverage", ["no_collision"]), ("deductible_eur", -1)])
def test_invalid_or_inapplicable_policy(clean_case, field, value):
    clean_case[1][field] = value
    decision, store = analyze(clean_case)
    assert (decision.decision, decision.route) == ("undetermined", "human_review")
    assert {"C-01", "C-05"}.isdisjoint(store.valid_citation_ids())


def test_unsupported_incident(clean_case):
    clean_case[0]["incident"]["type"] = "theft"
    decision, store = analyze(clean_case)
    assert decision.needs_human_review and decision.eligible_amount_eur is None
    assert {"C-01", "C-02", "C-05"}.isdisjoint(store.valid_citation_ids())


def test_missing_contract_clause(clean_case, tmp_path):
    contract = tmp_path / "contract.md"
    contract.write_text(CONTRACT_MD.read_text(encoding="utf-8").split("## Clause C-05")[0], encoding="utf-8")
    assert analyze(clean_case, contract=contract)[0].route == "human_review"


@pytest.mark.parametrize("scenario", ["missing", "invented", "irrelevant", "wrong_amount", "contradiction"])
def test_review_discards_approval_text_and_amount(clean_case, monkeypatch, scenario):
    if scenario == "missing":
        clean_case[0]["attachments"] = []
    if scenario == "contradiction":
        clean_case[0]["estimated_amount_eur"] = 9800
    citations = ["ev-form-incident-date"]
    if scenario == "invented":
        citations.append("ev-fiction")
    if scenario == "wrong_amount":
        citations += ["ev-policy-summary", "ev-form-incident-description", "ev-pdf-estimate-amount", "C-01", "C-05"]
    proposal = ArbiterDecision(decision="covered", route="automatic", eligible_amount_eur=9999,
                               citations=citations, confidence=1, needs_human_review=False,
                               explanation="Approved", letter_draft="Approval for EUR 9999.")
    monkeypatch.setattr("vericlaim.orchestrator.run_blind_arbiter", lambda *a, **kw: (proposal, "gemini"))
    decision, _ = analyze(clean_case)
    assert decision.route == ("fraud_review" if scenario == "contradiction" else "human_review")
    assert decision.decision == "undetermined" and decision.needs_human_review
    assert decision.eligible_amount_eur is None and decision.confidence == 0
    assert "verification" in decision.letter_draft and "9999" not in decision.letter_draft
    assert decision.explanation != proposal.explanation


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
                evidence_id="ev-form-incident-description", source_type="form",
                claim="Collision declaree.", confidence=1.0, attributes={"incident_type": "collision", "description": "Collision declaree."},
            ),
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                claim="Incident le 2026-11-17.", attributes={"incident_date": "2026-11-17"},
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
                attributes={"effective_from": "2026-01-01", "effective_to": "2026-12-31", "deductible_eur": 200.0, "within_effective_dates": True, "has_collision_coverage": True},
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


def test_audit_entries_are_deduplicated_on_fraud_claim() -> None:
    """Fraud findings must not be duplicated under separate ev-check-N audit IDs."""
    claims, policies, _ = _load_synthetic()
    claim = next(c for c in claims if c["claim_id"] == "CLM-SYN-003")
    _, store = process_claim(claim, policies[claim["policy_id"]], SYN_DIR, CONTRACT_MD, OFFLINE_SETTINGS)
    audit_items = [ev for ev in store.evidences if ev.source_type == "audit"]
    audit_ids = [ev.evidence_id for ev in audit_items]
    audit_claims = [ev.claim for ev in audit_items]
    assert "ev-fraud-timeline" in audit_ids
    assert "ev-fraud-amount" in audit_ids
    assert not any(eid.startswith("ev-check-") for eid in audit_ids)
    assert len(audit_claims) == len(set(audit_claims))


def test_missing_image_recorded_explicitly_without_mock_substitution(clean_case, tmp_path) -> None:
    """When no image is provided on a collision claim, never substitute a default image."""
    claim, policy = clean_case
    claim["attachments"] = []
    decision, store = analyze((claim, policy), tmp_path)
    image_items = [ev for ev in store.evidences if ev.source_type == "image"]
    assert image_items == []
    assert any(ev.evidence_id == "ev-missing-image" for ev in store.evidences)
    assert decision.status.value == "MISSING_DOCUMENT"
    assert decision.route == "human_review"
