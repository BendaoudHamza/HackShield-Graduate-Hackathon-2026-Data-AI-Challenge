"""Tests of the evaluation tooling: the split generator and the metrics (no pipeline run needed here)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("pydantic")

from eval.generator.generate import BASE_SCENARIOS, PERTURBATIONS, build_split, write_split  # noqa: E402
from eval.metrics import compute  # noqa: E402
from vericlaim.models.decision import CaseLabel  # noqa: E402


def test_split_counts_match_the_design():
    drafts, counts = build_split(seed=7, base_draws=4, pert_draws=3)
    assert len(drafts) == len(BASE_SCENARIOS) * 4 + len(PERTURBATIONS) * 3
    assert sum(counts.values()) == len(drafts)


def test_split_is_reproducible_for_the_same_seed():
    a, _ = build_split(seed=7, base_draws=2, pert_draws=1)
    b, _ = build_split(seed=7, base_draws=2, pert_draws=1)
    assert [d.label for d in a] == [d.label for d in b]
    assert [d.claim for d in a] == [d.claim for d in b]


def test_every_label_is_a_valid_case_label_and_every_attachment_exists(tmp_path):
    drafts, counts = build_split(seed=11, base_draws=1, pert_draws=1, variant_draws=1, prefix="HID")
    write_split(tmp_path, drafts, counts, seed=11, split="hidden")
    labels = json.loads((tmp_path / "labels.json").read_text(encoding="utf-8"))
    claims = json.loads((tmp_path / "claims.json").read_text(encoding="utf-8"))
    assert len(labels) == len(claims) == len(drafts)
    for label in labels:
        CaseLabel(**label)
    for claim in claims:
        for rel in claim["attachments"]:
            assert (tmp_path / rel).is_file(), rel


def test_no_label_is_a_fraud_accusation_without_a_contradiction():
    drafts, _ = build_split(seed=3, base_draws=2, pert_draws=2)
    for d in drafts:
        if d.label["is_fraud_scenario"]:
            assert d.label["route"] == "fraud_review"
            assert "C-04" in d.label["required_citations"]


def _label(cid, decision, route, fraud=False, citations=(), eligible=None, errors=()):
    return {"claim_id": cid, "coverage_decision": decision, "route": route, "fraud_risk": "low",
            "required_citations": list(citations), "eligible_amount_eur": eligible,
            "expected_error_states": list(errors), "is_fraud_scenario": fraud}


def _result(cid, decision, route, score=0.0, citations=(), eligible=None, errors=(), valid=True, ms=5.0):
    return {"decision": {"claim_id": cid, "decision": decision, "route": route, "fraud_score": score,
                         "citations": list(citations), "eligible_amount_eur": eligible,
                         "needs_human_review": route != "automatic", "error_states": list(errors)},
            "trace": {"validation": {"valid": valid}, "total_ms": ms, "cost_eur": 0.0,
                      "stages": [{"stage": "intake", "status": "ok", "duration_ms": 1.0}]}}


def test_metrics_count_a_wrong_route_and_a_missed_fraud():
    labels = [
        _label("A", "covered", "automatic", citations=["C-01"], eligible=1000),
        _label("B", "undetermined", "fraud_review", fraud=True, citations=["C-04"]),
        _label("C", "undetermined", "human_review", citations=["C-03"], errors=["invalid_input"]),
    ]
    results = {
        "A": _result("A", "covered", "automatic", citations=["C-01"], eligible=1000),
        "B": _result("B", "undetermined", "human_review", score=0.9, citations=["C-04"]),  # fraud missed
        "C": _result("C", "undetermined", "human_review", citations=["C-03"], errors=["invalid_input"]),
    }
    m = compute(labels, results)
    assert m["decision_accuracy"] == 1.0
    assert m["route_accuracy"] == pytest.approx(2 / 3, abs=1e-4)
    assert m["fraud"]["recall"] == 0.0
    assert m["fraud"]["fn"] == 1
    assert m["false_negatives"] == ["B"]
    assert m["ambiguous_routed_to_review"] == 1.0  # both ambiguous cases still reach a human
    assert m["error_state_recall"] == 1.0
    assert m["wrong_decisions"][0]["claim_id"] == "B"


def test_unanswered_case_counts_as_wrong_and_invalid_citation_is_visible():
    labels = [_label("A", "covered", "automatic", citations=["C-01"], eligible=500)]
    results = {"A": _result("A", "covered", "automatic", citations=["C-01"], eligible=500, valid=False)}
    m = compute(labels, results)
    assert m["citation_validity_rate"] == 0.0
    labels2 = labels + [_label("Z", "covered", "automatic")]
    m2 = compute(labels2, results)
    assert m2["answered"] == 1
    assert m2["decision_accuracy"] == 0.5


def test_latency_p95_and_stage_failure_rate():
    labels = [_label(f"C{i}", "covered", "automatic") for i in range(20)]
    results = {f"C{i}": _result(f"C{i}", "covered", "automatic", ms=float(i + 1)) for i in range(20)}
    m = compute(labels, results)
    assert m["latency_ms"]["p95"] == 19.0
    assert m["stages"]["intake"]["failure_rate"] == 0.0
