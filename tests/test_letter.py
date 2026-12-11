"""Draft decision letter (``letter.md``): built only from the validated decision, never invents an id."""

import json
import re
import unicodedata
from pathlib import Path

import pytest

from vericlaim.config import DATA_DIR, Settings
from vericlaim.intake import load_policies
from vericlaim.letter import SAFEGUARD, render_letter
from vericlaim.models.decision import CitationProblem, RejectedDecision
from vericlaim.pipeline import Orchestrator, save_decision, save_result
from vericlaim.pipeline.output import DECISION_FILE, LETTER_FILE, REJECTED_DECISION_FILE

CLAIMS_FILE = DATA_DIR / "synthetic-dataset" / "claims.json"
RAW_CLAIMS = {c["claim_id"]: c for c in json.loads(CLAIMS_FILE.read_text(encoding="utf-8"))}
SETTINGS = Settings(llm_api_key=None, llm_model=None, runs_dir=Path("unused"), embedding_model=None)
ID_TOKEN = re.compile(r"ev-[a-z0-9-]+|C-\d{2}")
ACCUSATIONS = ("fraudulent", "fraude averee", "coupable", "guilty", "frauduleu", "escroquerie", "committed fraud")


@pytest.fixture(scope="module")
def pipeline():
    return Orchestrator.full(policies=load_policies(), settings=SETTINGS)


@pytest.fixture(scope="module")
def decisions(pipeline):
    return {r.claim_id: r.decision for r in pipeline.process_file(CLAIMS_FILE)}


def folded(text):
    return unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode("ascii")


@pytest.mark.parametrize("claim_id, decision, route", [
    ("CLM-SYN-001", "covered", "automatic"),
    ("CLM-SYN-002", "undetermined", "human_review"),
    ("CLM-SYN-003", "undetermined", "fraud_review"),
    ("CLM-SYN-004", "not_covered", "automatic"),
])
def test_letter_restates_the_decision_and_invents_no_id(decisions, claim_id, decision, route):
    record = decisions[claim_id]
    assert (record.decision, record.route) == (decision, route)
    letter = render_letter(record)
    assert letter == render_letter(record)  # deterministic
    assert letter.startswith(f"# Projet de lettre de décision — dossier {claim_id}")

    cited_in_letter = set(ID_TOKEN.findall(letter))
    assert cited_in_letter <= set(record.citations)
    assert set(record.citations) <= cited_in_letter  # every citation is shown
    for statement in record.reasoning:
        assert statement.statement in letter
        assert "Références : " + ", ".join(f"`{c}`" for c in statement.cites) in letter
    assert not any(term in folded(letter) for term in ACCUSATIONS)
    assert (SAFEGUARD in letter) == (record.route == "fraud_review" or record.fraud_score > 0)


def test_covered_letter_states_the_eligible_amount(decisions):
    letter = render_letter(decisions["CLM-SYN-001"])
    assert decisions["CLM-SYN-001"].eligible_amount_eur == 1550.0
    assert "| Montant éligible | 1 550,00 EUR |" in letter and "Prise en charge" in letter


def test_not_covered_letter_has_no_amount(decisions):
    letter = render_letter(decisions["CLM-SYN-004"])
    assert "| Montant éligible | sans objet |" in letter and "Refus de prise en charge" in letter
    assert "`C-02`" in letter


def test_fraud_review_letter_carries_the_c04_safeguard(decisions):
    letter = render_letter(decisions["CLM-SYN-003"])
    assert f"{SAFEGUARD} (C-04)" in letter
    assert "Revue par un enquêteur" in letter and "| Motif de revue |" in letter


def test_human_review_letter_names_the_review_reason(decisions):
    letter = render_letter(decisions["CLM-SYN-002"])
    assert "| Motif de revue | pièce manquante ou illisible |" in letter
    assert "`C-03`" in letter and "C-04" not in letter


def test_a_statement_mentioning_an_uncited_id_is_redacted(decisions):
    record = decisions["CLM-SYN-001"]
    first = record.reasoning[0].model_copy(update={"statement": "Also see ev-fake-999 and C-99."})
    tampered = record.model_copy(update={"reasoning": [first, *record.reasoning[1:]]})
    letter = render_letter(tampered)
    assert "ev-fake-999" not in letter and "C-99" not in letter
    assert set(ID_TOKEN.findall(letter)) <= set(record.citations)


# --- persistence -----------------------------------------------------------------------------------

def test_save_result_writes_the_letter_next_to_a_validated_decision(pipeline, tmp_path):
    result = pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent)
    output = save_result(result, tmp_path)
    assert output.decision.name == DECISION_FILE and output.letter == output.directory / LETTER_FILE
    assert output.letter.read_text(encoding="utf-8") == render_letter(result.decision)


def test_rejected_decision_removes_a_stale_letter(decisions, tmp_path):
    record = decisions["CLM-SYN-001"]
    save_decision(record, tmp_path)
    assert (tmp_path / LETTER_FILE).exists()
    rejected = RejectedDecision(claim_id=record.claim_id, error_state="citation_invalid",
                                problems=[CitationProblem(code="unknown_evidence", message="ev-fake-999 is not in "
                                                          "the EvidenceStore", citation="ev-fake-999")],
                                decision=record.model_dump(mode="json"))
    assert save_decision(rejected, tmp_path).name == REJECTED_DECISION_FILE
    assert not (tmp_path / LETTER_FILE).exists() and not (tmp_path / DECISION_FILE).exists()


def test_run_without_a_decision_removes_a_stale_letter(pipeline, tmp_path):
    previous = save_result(pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent), tmp_path)
    assert previous.letter.exists()
    extract_only = Orchestrator(policies=load_policies(), settings=SETTINGS)
    output = save_result(extract_only.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent),
                         tmp_path)
    assert output.letter is None and not (output.directory / LETTER_FILE).exists()


def test_failed_run_removes_a_stale_letter(pipeline, tmp_path):
    previous = save_result(pipeline.process_claim(RAW_CLAIMS["CLM-SYN-001"], base_dir=CLAIMS_FILE.parent), tmp_path)
    assert previous.letter.exists()
    invalid = pipeline.process_claim({"claim_id": "CLM-SYN-001", "policy_id": "POL-SYN-AUTO-001"},
                                     base_dir=CLAIMS_FILE.parent)
    output = save_result(invalid, tmp_path)
    assert output.letter is None and not (output.directory / LETTER_FILE).exists()
