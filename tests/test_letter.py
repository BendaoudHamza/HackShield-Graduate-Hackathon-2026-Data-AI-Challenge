"""Exercise the drafts through the same pipeline used in the demo."""
import asyncio

import pytest

from vericlaim import arbiter
from vericlaim.demo import DATA, _load
from vericlaim.orchestrator import process_claim

SPLIT = "synthetic-dataset"


@pytest.fixture(autouse=True)
def mock_images(monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")


def run(claim, policy):
    return asyncio.run(process_claim(claim, policy, DATA / SPLIT))


@pytest.mark.parametrize("cid, text, refs", [
    ("CLM-SYN-001", "1 550,00 €", "C-01, C-05"),
    ("CLM-SYN-002", "un devis de réparation", "C-03"),
    ("CLM-SYN-003", "vérifications complémentaires", "C-01, C-04"),
    ("CLM-SYN-004", "panne mécanique", "C-02"),
])
def test_drafts(cid, text, refs):
    result = run(*_load(SPLIT, cid))
    letter = result.letter
    assert letter and cid in letter and text in letter and refs in letter
    assert "PROJET À VALIDER" in letter
    assert result.decision.explanation not in letter
    assert all(word not in letter.lower() for word in ("fraud", "score", "ev-", "signal"))
    if result.decision.needs_human_review:
        assert "€" not in letter and "Refus" not in letter
    if cid == "CLM-SYN-002":
        assert "photo" not in letter and "description" not in letter


@pytest.mark.parametrize("deductible, expected", [(300.25, "1 549,75 €"), (2000, "0,00 €")])
def test_draft_uses_the_calculated_amount(deductible, expected):
    claim, policy = _load(SPLIT, "CLM-SYN-001")
    policy["deductible_eur"] = deductible
    assert expected in run(claim, policy).letter


def test_request_matches_missing_items():
    claim, policy = _load(SPLIT, "CLM-SYN-001")
    claim["incident"]["description"] = ""
    claim["attachments"] = ["../sample-claim/repair-estimate.txt", "missing.svg"]
    letter = run(claim, policy).letter
    assert "une photo" in letter and "une description" in letter
    assert "devis" not in letter and "missing.svg" not in letter


def test_other_exclusions_do_not_mention_mechanical_failure():
    claim, policy = _load(SPLIT, "CLM-SYN-001")
    policy["coverage"] = ["glass"]
    letter = run(claim, policy).letter
    assert "Refus" in letter and "C-01" in letter and "panne" not in letter


def test_invalid_input_has_no_draft():
    claim, policy = _load(SPLIT, "CLM-SYN-001")
    del claim["incident"]
    assert run(claim, policy).letter is None


def test_rejected_citation_withholds_draft(monkeypatch):
    original = arbiter.arbitrate

    def bad_citation(store):
        decision = original(store)
        decision.citations.append("C-99")
        return decision

    monkeypatch.setattr(arbiter, "arbitrate", bad_citation)
    result = run(*_load(SPLIT, "CLM-SYN-001"))
    assert result.status == "citation_invalid" and result.letter is None
