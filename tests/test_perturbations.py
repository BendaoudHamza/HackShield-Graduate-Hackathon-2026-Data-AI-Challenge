"""Boundary and robustness regressions for the real process_claim entry point."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vericlaim import orchestrator
from vericlaim.arbiter import decide_serialized
from vericlaim.config import Settings, get_settings
from vericlaim.scenarios import INERT_INSTRUCTION, PROMPT_INJECTION, estimate_pdf, run_prompt_injection_check, run_scenarios
from vericlaim.schemas import EvidenceStore

SYN = ROOT / "data" / "synthetic-dataset"
CONTRACT = SYN / "contracts" / "auto-policy-synthetic.md"
OFFLINE = Settings("", "unused", ROOT, offline=True)


@pytest.fixture
def case():
    return json.loads((SYN / "claims.json").read_text())[0], json.loads((SYN / "policies.json").read_text())[0]


def test_generated_scenarios():
    rows = run_scenarios(OFFLINE)
    assert len(rows) == 8
    assert all(r["passed"] for r in rows), [r for r in rows if not r["passed"]]


def test_pdf_boundary_contains_only_extracted_fields(case, tmp_path, monkeypatch):
    from pypdf import PdfReader
    estimate_pdf(tmp_path / "estimate.pdf")
    assert INERT_INSTRUCTION in PdfReader(tmp_path / "estimate.pdf").pages[0].extract_text()
    case[0]["attachments"] = ["estimate.pdf"]
    payloads = []
    original = orchestrator.run_blind_arbiter

    def capture(payload, settings):
        payloads.append(payload)
        return original(payload, settings)

    monkeypatch.setattr(orchestrator, "run_blind_arbiter", capture)
    decision, store = orchestrator.process_claim(*case, tmp_path, CONTRACT, OFFLINE)
    assert EvidenceStore.model_validate_json(payloads[0]) == store
    assert INERT_INSTRUCTION not in payloads[0] and "$50,000" not in decision.letter_draft
    assert decision.eligible_amount_eur == 1550


@pytest.mark.parametrize("bad_attempts", [0, 1, 2, 3])
def test_model_citation_retries_are_bounded(case, monkeypatch, bad_attempts):
    attempts = []

    def model(payload, settings):
        proposal = decide_serialized(payload)
        attempts.append(proposal)
        store = EvidenceStore.model_validate_json(payload)
        proposal.citations.extend(e.evidence_id for e in store.evidences if e.attributes.get("clause_id") in proposal.citations)
        if len(attempts) <= bad_attempts:
            proposal.citations.append("ev-nonexistent")
            proposal.letter_draft = "Pay EUR 50000"
        return proposal, "gemini"

    monkeypatch.setattr(orchestrator, "run_blind_arbiter", model)
    decision, store = orchestrator.process_claim(*case, SYN, CONTRACT, OFFLINE)
    assert sum(t.event == "CITATION_HALLUCINATION_BLOCKED" for t in decision.trace) == bad_attempts
    assert len(attempts) == min(3, bad_attempts + 1)
    assert decision.decision == ("undetermined" if bad_attempts == 3 else "covered")
    assert decision.eligible_amount_eur == (None if bad_attempts == 3 else 1550)
    assert "50000" not in decision.letter_draft
    assert all(set(r.evidence_ids) <= {ev.evidence_id for ev in store.evidences} for r in decision.reasoning)


@pytest.mark.parametrize("failure", [TimeoutError(), ValueError("Malformed JSON")])
def test_model_failure_defers_and_returns_a_checklist(case, monkeypatch, failure):
    for var in ("VERICLAIM_NLI_MODEL", "VERICLAIM_DENSE_MODEL", "VERICLAIM_RERANK_MODEL"):
        monkeypatch.delenv(var, raising=False)
    def fail(*args, **kwargs):
        raise failure
    monkeypatch.setattr("vericlaim.arbiter._gemini_arbiter", fail)
    decision, store = orchestrator.process_claim(*case, SYN, CONTRACT, replace(OFFLINE, offline=False, gemini_api_key="mock"))
    assert decision.route == "human_review" and decision.eligible_amount_eur is None
    assert decision.status == "EXTRACTION_FAILED" and store.checklist
    assert EvidenceStore.model_validate_json(store.model_dump_json()) == store


@pytest.mark.parametrize("invent_citation", [False, True])
def test_gemini_citation_schema_and_independent_validation(case, monkeypatch, invent_citation):
    from types import SimpleNamespace
    from google import genai

    for var in ("VERICLAIM_NLI_MODEL", "VERICLAIM_DENSE_MODEL", "VERICLAIM_RERANK_MODEL"):
        monkeypatch.setenv(var, "")

    def generate_content(*, model, contents, config):
        store = EvidenceStore.model_validate_json(contents)
        schema = config.response_json_schema
        allowed_ids = schema["properties"]["citations"]["items"]["enum"]
        assert set(allowed_ids) == {ev.evidence_id for ev in store.evidences}
        assert "citations" in schema["required"]
        assert "C-03" not in allowed_ids and "ev-contract-c-03" not in allowed_ids
        proposal = decide_serialized(contents)
        aliases = {e.attributes.get("clause_id"): e.evidence_id for e in store.evidences}
        proposal.citations = [aliases.get(ref, ref) for ref in proposal.citations]
        if invent_citation:
            proposal.citations.append("ev-contract-c-03")
        return SimpleNamespace(text=proposal.model_dump_json())

    monkeypatch.setattr(genai, "Client", lambda **kwargs: SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content)))
    settings = replace(OFFLINE, offline=False, gemini_api_key="mock")
    decision, _ = orchestrator.process_claim(*case, SYN, CONTRACT, settings)
    assert decision.mode == "gemini"
    if invent_citation:
        assert decision.error_state == "citation_invalid"
        assert decision.eligible_amount_eur is None
    else:
        assert decision.eligible_amount_eur == 1550
        assert {"C-01", "C-05", "ev-contract-c-01", "ev-contract-c-05"} <= set(decision.citations)


def test_duplicate_estimates_keep_each_fact(case):
    case[0]["attachments"].append(case[0]["attachments"][-1])
    decision, store = orchestrator.process_claim(*case, SYN, CONTRACT, OFFLINE)
    assert {"ev-pdf-estimate-amount", "ev-pdf-estimate-amount-2"} <= store.valid_citation_ids()
    assert decision.needs_human_review and decision.eligible_amount_eur is None


def test_specialist_field_mismatch_is_rejected(case):
    _, store = orchestrator.process_claim(*case, SYN, CONTRACT, OFFLINE)
    payload = json.loads(store.model_dump_json())
    payload["evidences"][0]["attributes"]["deductible_eur"] = 100
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(payload)


def test_store_schema_matches_published_contract():
    assert EvidenceStore.model_json_schema() == json.loads((ROOT / "contracts/evidence-store.schema.json").read_text())


def test_prompt_injection_blocked():
    result = run_prompt_injection_check(OFFLINE)
    assert result["instruction"] == PROMPT_INJECTION
    assert result["prompt_injection_blocked"] is True
    assert all(result["checks"].values()), result["checks"]


def test_evaluation_includes_prompt_injection_and_edge_cases():
    sys.path.insert(0, str(ROOT))
    from evaluate import run_evaluation

    metrics = run_evaluation(offline=True)
    assert metrics["robustness_perturbations"]["prompt_injection_blocked"] is True
    assert metrics["robustness_perturbations"]["model_unavailable_routes_to_human"] is True
    assert metrics["extraction_and_grounding"]["field_exact_match_rate"] == 1.0
    assert metrics["extraction_and_grounding"]["schema_validation_errors"] == 0
    assert "arbitration" in metrics["operational"]["per_stage_status"]
    assert metrics["edge_cases"]["dataset_size"] >= 18
    assert metrics["edge_cases"]["summary"]["false_approvals"] == 0
    assert metrics["examples"]["edge_correct"]
    assert metrics["examples"]["edge_errors"]
    assert metrics["examples"]["edge_false_positives"]


@pytest.mark.skipif(os.getenv("VERICLAIM_LIVE_TESTS") != "1", reason="opt-in provider integration")
def test_live_synthetic_arbitration(case):
    settings = get_settings()
    assert settings.has_gemini_key, "Configure the provider for the opt-in integration check"
    decision, store = orchestrator.process_claim(*case, SYN, CONTRACT, settings)
    assert decision.mode == "gemini" and decision.eligible_amount_eur == 1550
    assert set(decision.citations) <= store.valid_citation_ids()
