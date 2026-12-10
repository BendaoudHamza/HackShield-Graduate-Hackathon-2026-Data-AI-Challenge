"""Task 09: end-to-end acceptance tests for the core milestone (v0.1-core).

The full pipeline (``Orchestrator.full``): intake, form/policy, document and
image agents, contract analysis, consistency, fraud, blind adjudicator and
typed citation validator. Retrieval runs BM25-only here so the suite needs no
model download; decisions do not depend on retrieval.
"""

import builtins
import io
import json
import os
import shutil
import socket
from pathlib import Path

import pytest

from vericlaim.adjudicator import AdjudicationRefused, check_decision, decide
from vericlaim.citations import validate_citations
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings
from vericlaim.intake import load_policies
from vericlaim.models.decision import Decision, ErrorState, RejectedDecision, StatementKind
from vericlaim.models.evidence import is_provisional
from vericlaim.models.processing import DecisionStatus, ProcessingStatus, StepStatus
from vericlaim.pipeline import Orchestrator, save_decision, save_result, save_results
from vericlaim.pipeline import orchestrator as orchestrator_module
from vericlaim.pipeline.__main__ import main as cli_main
from vericlaim.pipeline.output import DECISION_FILE, REJECTED_DECISION_FILE, RESULT_FILE, STORE_FILE
from vericlaim.validation import load_evidence_store

CLAIMS_FILE = DATA_DIR / "synthetic-dataset" / "claims.json"
EXPECTED = {row["claim_id"]: row for row in json.loads(
    (DATA_DIR / "synthetic-dataset" / "expected-results.json").read_text(encoding="utf-8"))}
RAW_CLAIMS = {c["claim_id"]: c for c in json.loads(CLAIMS_FILE.read_text(encoding="utf-8"))}
EXAMPLE_DECISION = REPO_ROOT / "results" / "example-decision.json"
FIXTURES = DATA_DIR / "team-fixtures"
SAMPLE_DIR = DATA_DIR / "sample-claim"
SETTINGS = Settings(llm_api_key=None, llm_model=None, runs_dir=Path("unused"), embedding_model=None)
ACCUSATIONS = ("fraudulent", "is fraud", "committed fraud", "guilty")


@pytest.fixture(scope="module")
def pipeline():
    return Orchestrator.full(policies=load_policies(), settings=SETTINGS)


@pytest.fixture(scope="module")
def official(pipeline):
    return {r.claim_id: r for r in pipeline.process_file(CLAIMS_FILE)}


def collision_claim(claim_id="CLM-T-001", *attachments):
    """The CLM-SYN-001 facts (collision on 2026-11-17, 1850 EUR, POL-SYN-AUTO-001) with the given attachments."""
    return {"claim_id": claim_id, "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
            "estimated_amount_eur": 1850, "attachments": list(attachments)}


def copy_attachments(tmp_path, estimate=SAMPLE_DIR / "repair-estimate.txt"):
    folder = tmp_path / "attachments"
    folder.mkdir()
    shutil.copy(SAMPLE_DIR / "damage-left-side.svg", folder / "photo.svg")
    if isinstance(estimate, bytes):
        (folder / "estimate.pdf").write_bytes(estimate)
        name = "estimate.pdf"
    else:
        name = f"estimate{estimate.suffix}"
        shutil.copy(estimate, folder / name)
    return folder, ["attachments/photo.svg", f"attachments/{name}"]


def tmp_pipeline(tmp_path):
    return Orchestrator.full(policies=load_policies(), settings=SETTINGS, allowed_root=tmp_path)


# --- 1. the four official cases -------------------------------------------------------------------

@pytest.mark.parametrize("claim_id", sorted(EXPECTED))
def test_official_case(official, claim_id):
    result = official[claim_id]
    expected = EXPECTED[claim_id]
    assert result.processing_status == ProcessingStatus.COMPLETED, result.errors
    assert result.analysis_complete and not is_provisional(result.evidence_store)
    assert result.decision_status == DecisionStatus.DECIDED and result.rejected_decision is None
    decision = result.decision
    assert decision.claim_id == claim_id
    assert (decision.decision, decision.route, decision.fraud_risk) == (
        expected["coverage_decision"], expected["route"], expected["fraud_risk"])
    assert set(expected["required_citations"]) <= set(decision.citations)
    assert validate_citations(decision, result.evidence_store).valid
    assert all(term not in decision.explanation.lower() for term in ACCUSATIONS)
    assert [s.name for s in result.steps][-4:] == ["consistency_audit", "fraud_scoring", "adjudication",
                                                    "citation_validation"]
    assert all(s.status == StepStatus.OK for s in result.steps if s.name != "claim_loading")


def test_official_case_001_payout(official):
    decision = official["CLM-SYN-001"].decision
    assert decision.eligible_amount_eur == 1550.0 and not decision.needs_human_review
    assert {"C-01", "C-05", "ev-pdf-estimate-amount", "ev-policy-deductible"} <= set(decision.citations)


def test_review_routes_raise_the_needs_human_review_state(official):
    for claim_id in ("CLM-SYN-002", "CLM-SYN-003"):
        assert ErrorState.NEEDS_HUMAN_REVIEW in official[claim_id].error_states
    for claim_id in ("CLM-SYN-001", "CLM-SYN-004"):
        assert ErrorState.NEEDS_HUMAN_REVIEW not in official[claim_id].error_states


def test_image_agent_ran_on_the_official_cases(official):
    for result in official.values():
        assert result.step("image_analysis").status == StepStatus.OK
    assert official["CLM-SYN-001"].evidence_store.by_source("image")


def test_saved_outputs_are_complete_and_consistent(official, tmp_path):
    outputs = save_results([r.model_copy(deep=True) for r in official.values()], tmp_path)
    for output in outputs:
        assert output.decision is not None and output.decision.name == DECISION_FILE
        store = load_evidence_store(output.evidence_store)
        decision = Decision.model_validate_json(output.decision.read_text(encoding="utf-8"))
        result = json.loads(output.result.read_text(encoding="utf-8"))
        assert not is_provisional(store) and store.claim_id == decision.claim_id
        assert result["analysis_complete"] is True and result["decision_status"] == "decided"
        assert "decision" not in result  # the decision lives in decision.json
        assert validate_citations(decision, store).valid  # 0% invalid citations, re-checked from disk
        assert not (output.directory / REJECTED_DECISION_FILE).exists()


def test_decision_does_not_depend_on_claim_id(pipeline):
    raw = {**RAW_CLAIMS["CLM-SYN-001"], "claim_id": "CLM-RENAMED-777"}
    renamed = pipeline.process_claim(raw, base_dir=CLAIMS_FILE.parent).decision
    original = pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent).decision
    assert renamed.model_dump(exclude={"claim_id"}) == original.model_dump(exclude={"claim_id"})


def test_example_decision_is_generated_by_the_pipeline(official):
    """``results/example-decision.json`` must match what the pipeline decides today for CLM-SYN-001."""
    saved = Decision.model_validate_json(EXAMPLE_DECISION.read_text(encoding="utf-8"))
    assert saved == official["CLM-SYN-001"].decision


# --- 2. normal vs backdated estimate PDF ---------------------------------------------------------

def test_normal_estimate_pdf_is_covered(pipeline):
    claim = collision_claim("CLM-T-NORMAL", "team-fixtures/repair-estimate.pdf", "sample-claim/damage-left-side.svg")
    result = pipeline.process_claim(claim, base_dir=DATA_DIR)
    decision = result.decision
    assert result.evidence_store.get("ev-pdf-estimate-date").attributes["estimate_date"] == "2026-11-18"
    assert (decision.decision, decision.route, decision.eligible_amount_eur) == ("covered", "automatic", 1550.0)
    assert {"C-01", "C-05"} <= set(decision.citations)


def test_backdated_estimate_pdf_goes_to_fraud_review(pipeline):
    claim = collision_claim("CLM-T-BACKDATED", "team-fixtures/repair-estimate-backdated.pdf",
                            "sample-claim/damage-left-side.svg")
    result = pipeline.process_claim(claim, base_dir=DATA_DIR)
    decision = result.decision
    assert result.evidence_store.get("ev-pdf-estimate-date").attributes["estimate_date"] == "2026-11-16"
    assert (decision.decision, decision.route, decision.eligible_amount_eur) == ("undetermined", "fraud_review", None)
    chronology = next(s for s in decision.reasoning if s.kind == StatementKind.CHRONOLOGY)
    assert chronology.cites == ["C-04", "ev-form-incident-date", "ev-pdf-estimate-date"]
    assert "not proof of fraud" in decision.explanation
    assert result.decision_status == DecisionStatus.DECIDED


# --- 3. corrupt PDF ------------------------------------------------------------------------------

def test_corrupt_pdf_keeps_form_and_policy_facts_and_never_pays(tmp_path):
    _, attachments = copy_attachments(tmp_path, estimate=b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R")
    result = tmp_pipeline(tmp_path).process_claim(collision_claim("CLM-T-CORRUPT", *attachments), base_dir=tmp_path)
    store = result.evidence_store
    assert ErrorState.EXTRACTION_FAILED in result.error_states
    assert store.get("ev-pdf-document").status == "extraction_failed"
    for kept in ("ev-form-incident-date", "ev-form-declared-amount", "ev-policy-coverage", "ev-policy-deductible"):
        assert store.get(kept) is not None and store.get(kept).status == "ok"
    decision = result.decision
    assert (decision.decision, decision.route, decision.fraud_risk) == ("undetermined", "human_review", "unknown")
    assert decision.eligible_amount_eur is None and "C-03" in decision.citations
    assert ErrorState.EXTRACTION_FAILED in decision.error_states


# --- 4. blindness and citation rejection on pipeline outputs ---------------------------------------

def test_blind_decision_from_disk_with_attachments_removed_and_io_blocked(tmp_path, monkeypatch):
    folder, attachments = copy_attachments(tmp_path)
    result = tmp_pipeline(tmp_path).process_claim(collision_claim("CLM-T-BLIND", *attachments), base_dir=tmp_path)
    output = save_result(result, tmp_path / "runs")
    store = load_evidence_store(output.evidence_store)
    saved = Decision.model_validate_json(output.decision.read_text(encoding="utf-8"))
    shutil.rmtree(folder)

    calls = []

    def reject(*args, **kwargs):
        calls.append(args[:1])
        raise AssertionError("file or network access during adjudication")

    for target, name in [(builtins, "open"), (io, "open"), (os, "open"), (os, "stat"), (os, "listdir"),
                         (Path, "open"), (Path, "read_text"), (Path, "read_bytes"), (Path, "exists"),
                         (socket, "socket")]:
        monkeypatch.setattr(target, name, reject)
    try:
        outcome = decide(store, error_states=result.error_states)
    finally:
        monkeypatch.undo()
    assert calls == [] and outcome.accepted and outcome.decision == saved
    assert saved.decision == "covered" and not folder.exists()


@pytest.mark.parametrize("injected, code", [("ev-fake-999", "unknown_evidence"),
                                            ("ev-form-reported-by", "not_explained")])
def test_injected_citation_is_rejected_and_replaces_the_decision(official, tmp_path, injected, code):
    result = official["CLM-SYN-001"].model_copy(deep=True)
    output = save_result(result, tmp_path)
    assert (tmp_path / "CLM-SYN-001" / DECISION_FILE).exists()
    tampered = result.decision.model_copy(update={"citations": [*result.decision.citations, injected]})
    outcome = check_decision(tampered, result.evidence_store)
    assert not outcome.accepted
    path = save_decision(outcome.record(), output.directory)
    rejected = RejectedDecision.model_validate_json(path.read_text(encoding="utf-8"))
    assert path.name == REJECTED_DECISION_FILE and not (output.directory / DECISION_FILE).exists()
    assert rejected.error_state == ErrorState.CITATION_INVALID
    assert [(p.code, p.citation) for p in rejected.problems] == [(code, injected)]


def test_pipeline_records_a_citation_invalid_decision(pipeline, monkeypatch, tmp_path):
    real = orchestrator_module.adjudicate

    def tampering(store, **kwargs):
        decision = real(store, **kwargs)
        return decision.model_copy(update={"citations": [*decision.citations, "ev-fake-999"]})

    monkeypatch.setattr(orchestrator_module, "adjudicate", tampering)
    result = pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent)
    assert result.decision_status == DecisionStatus.CITATION_INVALID and result.decision is None
    assert result.processing_status == ProcessingStatus.PARTIAL
    assert ErrorState.CITATION_INVALID in result.error_states
    assert result.step("citation_validation").status == StepStatus.FAILED
    assert [e.code for e in result.errors] == ["citation_invalid"]
    output = save_result(result, tmp_path)
    assert output.decision.name == REJECTED_DECISION_FILE
    assert json.loads(output.decision.read_text(encoding="utf-8"))["error_state"] == "citation_invalid"


# --- 5. failures are recorded, never hidden ------------------------------------------------------

def test_fraud_step_failure_keeps_the_store_and_makes_no_decision(pipeline, monkeypatch, tmp_path):
    previous = save_result(pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent), tmp_path)
    assert previous.decision.exists()

    def boom(*args, **kwargs):
        raise RuntimeError("fraud aggregator crashed")

    monkeypatch.setattr(orchestrator_module, "score_fraud", boom)
    result = pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent)
    assert result.processing_status == ProcessingStatus.PARTIAL and not result.analysis_complete
    assert result.decision_status == DecisionStatus.NOT_RUN and result.decision is None
    assert is_provisional(result.evidence_store)  # never decided on placeholder values
    assert result.step("fraud_scoring").status == StepStatus.FAILED
    assert [result.step(n).status for n in ("adjudication", "citation_validation")] == [StepStatus.SKIPPED] * 2
    output = save_result(result, tmp_path)
    assert output.decision is None and not (output.directory / DECISION_FILE).exists()  # no stale payout


def test_refused_adjudication_is_recorded(pipeline, monkeypatch):
    def refuse(store, **kwargs):
        raise AdjudicationRefused("unreadable consistency issue")

    monkeypatch.setattr(orchestrator_module, "adjudicate", refuse)
    result = pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent)
    assert result.decision_status == DecisionStatus.REFUSED and result.analysis_complete
    assert result.processing_status == ProcessingStatus.PARTIAL
    assert [e.code for e in result.errors] == ["adjudication_refused"]
    assert result.step("citation_validation").status == StepStatus.SKIPPED


def test_invalid_input_is_not_decided(pipeline, tmp_path):
    result = pipeline.process_claim({"claim_id": "CLM-T-BAD", "policy_id": "POL-SYN-AUTO-001"}, base_dir=tmp_path)
    assert result.processing_status == ProcessingStatus.INVALID_INPUT
    assert result.decision_status == DecisionStatus.NOT_RUN and result.decision is None
    for name in ("consistency_audit", "fraud_scoring", "adjudication", "citation_validation"):
        assert result.step(name).status == StepStatus.SKIPPED
    output = save_result(result, tmp_path)
    assert output.decision is None and not (output.directory / STORE_FILE).exists()
    assert json.loads((output.directory / RESULT_FILE).read_text(encoding="utf-8"))["decision_status"] == "not_run"


def test_default_orchestrator_still_stops_at_the_store(tmp_path):
    result = Orchestrator(policies=load_policies(), settings=SETTINGS).process_claim(
        RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent)
    assert result.processing_status == ProcessingStatus.COMPLETED and not result.analysis_complete
    assert result.decision_status == DecisionStatus.NOT_RUN and is_provisional(result.evidence_store)
    assert result.step("adjudication") is None


# --- 6. command line ------------------------------------------------------------------------------

def test_cli_full_pipeline_writes_decisions(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("VERICLAIM_EMBEDDING_MODEL", "none")
    assert cli_main([str(CLAIMS_FILE), "--runs-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "4/4 claim(s) processed; 4 decided with valid citations" in out
    for claim_id, expected in EXPECTED.items():
        decision = json.loads((tmp_path / claim_id / DECISION_FILE).read_text(encoding="utf-8"))
        assert (decision["decision"], decision["route"]) == (expected["coverage_decision"], expected["route"])
