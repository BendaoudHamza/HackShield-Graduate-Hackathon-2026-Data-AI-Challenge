"""Tests for the reviewer queue and review log."""

import pytest

from vericlaim.contracts.decision import ClaimDecision, DecisionKind, Route
from vericlaim.persistence import RunStore
from vericlaim.review import (
    ReviewEntry,
    load_reviews,
    pending_reviews,
    record_review,
)


def _decision(claim_id: str, route: Route) -> ClaimDecision:
    return ClaimDecision(
        claim_id=claim_id,
        decision=DecisionKind.UNDETERMINED,
        route=route,
        fraud_score=0.5,
        citations=[],
        confidence=0.7,
        explanation="decision de test",
    )


def test_pending_reviews_filters_and_sorts():
    runs = [
        {"claim_id": "A", "route": "automatic", "created_at": "2026-12-11T10:00:00"},
        {"claim_id": "B", "route": "human_review", "created_at": "2026-12-11T09:00:00"},
        {"claim_id": "C", "route": "fraud_review", "created_at": "2026-12-11T11:00:00"},
    ]

    pending = pending_reviews(runs)

    assert [run["claim_id"] for run in pending] == ["C", "B"]


def test_record_and_load_reviews(tmp_path):
    path = tmp_path / "reviews.jsonl"
    assert load_reviews(path) == []

    entry = ReviewEntry(
        claim_id="CLM-1",
        reviewer="reviewer",
        outcome="covered",
        reason="piece fournie apres revue",
    )
    record_review(path, entry)

    loaded = load_reviews(path)
    assert len(loaded) == 1
    assert loaded[0].claim_id == "CLM-1"
    assert loaded[0].outcome == "covered"


def test_record_rejects_unknown_outcome(tmp_path):
    entry = ReviewEntry(
        claim_id="CLM-1",
        reviewer="reviewer",
        outcome="invalid",
        reason="test",
    )

    with pytest.raises(ValueError):
        record_review(tmp_path / "reviews.jsonl", entry)


def test_run_store_lists_runs_newest_first(tmp_path):
    with RunStore(tmp_path / "runs.db") as store:
        store.record(_decision("CLM-1", Route.AUTOMATIC))
        store.record(_decision("CLM-2", Route.HUMAN_REVIEW))
        runs = store.list_runs()

    assert [run["claim_id"] for run in runs] == ["CLM-2", "CLM-1"]
    assert runs[0]["route"] == "human_review"
    assert "created_at" in runs[0]
