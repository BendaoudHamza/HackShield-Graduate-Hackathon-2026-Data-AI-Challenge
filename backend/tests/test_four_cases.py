"""Plan step 1 is done when "the 4 cases pass with no ML": the synthetic dataset is loaded into Postgres, every step
runs on each claim, and each decision matches data/synthetic-dataset/expected-results.json. The image and document
models are stand-ins (no YOLO weights, no Ollama): the drawings are read from their caption, and the document model
answers what NuExtract3 reads from the sample estimate.

Skipped when Postgres is not reachable.
"""

from __future__ import annotations

import pytest

from conftest import EXPECTED, fake_models, needs_postgres, query
from vericlaim.__main__ import differences
from vericlaim.citations import unknown_citations
from vericlaim.config import get_settings
from vericlaim.db import ClaimRow, new_session
from vericlaim.models import DecisionRecord
from vericlaim.orchestrator import build_store, contract_clauses, run_claim
from vericlaim.store import load_dataset

pytestmark = needs_postgres


@pytest.fixture()
def decided(client) -> dict[str, DecisionRecord]:
    """The four claims, loaded and run through every step, by claim id."""
    settings = get_settings()
    with new_session() as session:
        ids = [row.claim_id for row in load_dataset(session, settings)]
        models = fake_models()
        return {claim_id: run_claim(session, claim_id, models, settings) for claim_id in ids}


def test_the_four_cases_get_their_expected_decisions(decided):
    """Decision, route, fraud risk and the clauses cited, for each case, each settled by a different rule."""
    assert {claim_id: differences(decided[claim_id], expected) for claim_id, expected in EXPECTED.items()} == {
        claim_id: [] for claim_id in EXPECTED}
    assert {claim_id: record.rule for claim_id, record in decided.items()} == {
        "CLM-SYN-001": 7, "CLM-SYN-002": 4, "CLM-SYN-003": 5, "CLM-SYN-004": 3}


def test_the_figures_behind_the_decisions(decided):
    """001 pays the lower of the claimed amount and the estimate minus the deductible. 003 has the three review
    signals of the plan (score 0.88). 004 is excluded first: its two signals are found but not weighed (D1).
    """
    covered = decided["CLM-SYN-001"]
    assert covered.eligible_amount_eur == 1550.0  # min(1850, 1850) - 300
    assert covered.confidence == 0.5  # the drawing is read from its caption (D2)

    fraud = decided["CLM-SYN-003"]
    assert fraud.fraud_score == 0.88
    assert sorted(s.split(" (")[0] for s in fraud.fraud_signals) == [
        "amount_far_above_estimate", "attachment_reused", "estimate_before_incident"]
    assert fraud.eligible_amount_eur is None

    excluded = decided["CLM-SYN-004"]
    assert (excluded.fraud_score, excluded.fraud_signals) == (0.0, [])
    with new_session() as session:
        store = build_store(session, "CLM-SYN-004")
    assert sorted(s.split(" (")[0] for s in store.fraud.signals) == ["attachment_reused", "estimate_before_incident"]
    assert "not weighed" in excluded.explanation


def test_every_citation_exists_and_every_decision_is_stored(decided):
    """No decision cites an id that is not a record of its EvidenceStore or a clause of its general conditions, and
    each one is in the decisions table with its rule.
    """
    with new_session() as session:
        for claim_id, record in decided.items():
            _, clause_ids = contract_clauses(session, session.get(ClaimRow, claim_id))
            assert unknown_citations(record, build_store(session, claim_id), clause_ids) == []
    assert sorted(query("select claim_id, rule from decisions")) == [
        ("CLM-SYN-001", 7), ("CLM-SYN-002", 4), ("CLM-SYN-003", 5), ("CLM-SYN-004", 3)]
