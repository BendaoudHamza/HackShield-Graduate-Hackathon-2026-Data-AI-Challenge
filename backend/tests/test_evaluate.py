"""Spec 004: the measures of `python -m vericlaim eval`, on hand-made results (no database, no model)."""

from __future__ import annotations

from pathlib import Path

import pytest

from vericlaim.evaluate import CaseResult, accuracy, citations, fraud, latency, main, p95, photos, routes

PAID = {"coverage_decision": "covered", "route": "automatic", "fraud_risk": "low",
        "required_citations": ["C-01", "C-05"]}
FRAUD = {"coverage_decision": "undetermined", "route": "fraud_review", "fraud_risk": "high",
         "required_citations": ["C-01", "C-04"]}
PERSON = {"coverage_decision": "undetermined", "route": "human_review", "fraud_risk": "unknown",
          "required_citations": ["C-03"]}


def result(claim_id, expected, decided, problems=(), group="edge", suspicious=False, flagged=False, score=0.0,
           **extra):
    decision = {"decision": decided["coverage_decision"], "route": decided["route"],
                "citations": decided["required_citations"], "error_state": None}
    return CaseResult(claim_id, group, "s", expected, suspicious, decision=decision, problems=list(problems),
                      flagged=flagged, store_score=score, **extra)


def test_a_wrong_automatic_payment_is_counted_and_lowers_the_automatic_precision():
    rows = [result("A", PAID, PAID), result("B", FRAUD, PAID, ["route: expected fraud_review, got automatic"]),
            result("C", PERSON, PERSON)]
    measured = routes(rows)
    assert measured["wrong_automatic_payments"] == ["B"]
    assert measured["automatic"] == {"precision": 0.5, "recall": 1.0, "decided": 2, "labelled": 1}
    assert measured["fraud_review"]["recall"] == 0.0
    assert measured["review_rate"] == 0.333
    assert accuracy(rows)["correct"] == 2
    assert accuracy(rows)["per_field"]["route"] == 0.667


def test_no_automatic_decision_gives_no_precision_rather_than_a_division_by_zero():
    assert routes([result("C", PERSON, PERSON)])["automatic"]["precision"] is None


def test_fraud_is_measured_on_the_store_flag_against_the_planted_label():
    rows = [result("A", FRAUD, FRAUD, suspicious=True, flagged=True, score=0.88),
            result("B", PAID, PAID, suspicious=False, flagged=True, score=0.6),
            result("C", FRAUD, PAID, suspicious=True, flagged=False, score=0.4),
            result("D", PAID, PAID)]
    measured = fraud(rows)
    assert measured["confusion"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1}
    assert (measured["precision"], measured["recall"], measured["f1"]) == (0.5, 0.5, 0.5)
    assert measured["false_positive"]["claim_id"] == "B" and measured["false_negative"]["claim_id"] == "C"
    assert measured["score_histogram"]["0.8-0.9"] == 1 and measured["score_histogram"]["0.0-0.1"] == 1


def test_without_any_suspicious_case_the_f1_is_empty():
    assert fraud([result("D", PAID, PAID)])["f1"] is None


def test_a_skipped_claim_is_left_out_of_every_rate():
    rows = [result("A", PAID, PAID, group="photo", damage_found=True),
            CaseResult("B", "photo", "s", PAID, False, skipped="photo not downloaded: x.jpg")]
    assert accuracy(rows)["of"] == 1
    assert photos(rows) == {"damaged_found": 1, "damaged": 1, "clean_without_damage": 0, "clean": 0, "skipped": 1}


def test_citations_exist_and_support_the_label():
    rows = [result("A", PAID, PAID), result("B", FRAUD, {**PERSON, "required_citations": ["C-01"]},
                                            unknown_citations=1)]
    measured = citations(rows)
    assert measured["existence_rate"] == 0.667  # 2 of 3 cited ids exist
    assert measured["support_rate"] == 0.5  # B does not cite C-04


def test_latency_and_agent_failures():
    rows = [result("A", PAID, PAID, seconds=2.0, agent_seconds={"document_agent": 1.5}),
            result("B", PAID, PAID, seconds=10.0, agent_errors=["document_agent"])]
    measured = latency(rows)
    assert (measured["claim_mean_s"], measured["claim_p95_s"]) == (6.0, 10.0)
    assert measured["per_agent"]["document_agent"]["failure_rate"] == 0.5
    assert p95([3.0]) == 3.0 and p95([]) is None


@pytest.mark.parametrize("name", ["vericlaim", "vericlaim_test", "evaluation"])
def test_the_eval_refuses_a_database_it_must_not_empty(monkeypatch, name, capsys):
    """AC9: the eval empties its database, so it refuses one whose name does not start with vericlaim_eval."""
    from vericlaim.config import get_settings

    monkeypatch.setattr(get_settings(), "database_url", f"postgresql+psycopg://u:p@localhost:5432/{name}")
    assert main(Path("data/mock-dataset/dev")) == 2
    assert "refused" in capsys.readouterr().out


def test_damaged_parts_are_scored_against_the_list():
    """A part on the list is found or missed; a part found that the list neither calls damaged nor unsure is
    wrong; an unsure part found counts for nothing.
    """
    from vericlaim.photo_eval import score_parts

    labels = {"a.jpg": {"damaged": ["hood", "front-bumper"], "unsure": ["grille"]},
              "b.jpg": {"damaged": [], "unsure": []}}
    result = score_parts({"a.jpg": {"hood", "grille", "left_mirror"}, "b.jpg": {"trunk"}}, labels)
    assert (result["found"], result["damaged_parts"], result["recall"], result["wrong"]) == (1, 2, 0.5, 2)
    assert result["photos"]["a.jpg"] == {"correct": ["hood"], "wrong": ["left_mirror"], "missed": ["front-bumper"]}
