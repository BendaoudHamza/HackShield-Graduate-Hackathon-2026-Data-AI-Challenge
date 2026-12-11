"""The citation validator: an invented citation never survives (RESULTS_EXPECTATIONS, spec 003 AC3)."""

from __future__ import annotations

from conftest import CLAUSES, claim_records, store_of
from vericlaim.arbiter import decide
from vericlaim.citations import checked, unknown_citations


def test_a_decision_citing_only_existing_ids_is_unchanged():
    store = store_of(claim_records())
    record = decide(store, CLAUSES)
    assert unknown_citations(record, store, CLAUSES) == []
    assert checked(record, store, CLAUSES) == record


def test_an_invented_evidence_id_or_clause_sends_the_claim_to_a_person():
    store = store_of(claim_records())
    proposed = decide(store, CLAUSES)
    forged = proposed.model_copy(update={"citations": [*proposed.citations, "ev-pdf-invented", "C-99"]})
    record = checked(forged, store, CLAUSES)
    assert (record.decision, record.route, record.error_state) == ("undetermined", "human_review", "citation_invalid")
    assert record.needs_human_review and record.eligible_amount_eur is None
    assert record.citations == proposed.citations  # only the valid ones are kept
    assert record.explanation.startswith("A person must decide this claim: the decision cited ev-pdf-invented, C-99")


def test_a_clause_of_another_version_is_unknown():
    store = store_of(claim_records())
    record = decide(store, CLAUSES)
    assert unknown_citations(record, store, {"C-01"}) == ["C-05"]
