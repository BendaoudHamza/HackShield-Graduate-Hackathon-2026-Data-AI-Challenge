"""Metric computation over evaluation outcomes.

The functions are pure: they take harness outcomes and return plain dictionaries ready
for the generated metrics report. Every formula is stated where it is implemented.
"""

from __future__ import annotations

from vericlaim.evaluation.harness import CaseOutcome


def decision_metrics(outcomes: list[CaseOutcome]) -> dict:
    """Decision accuracy, routing quality, abstention and citation existence.

    - decision accuracy: share of cases whose decision and route match the expected
      results of the shipped dataset;
    - automatic precision: share of automatic decisions that were correct;
    - review recall: share of cases expected in review that were routed to review;
    - abstention rate: share of cases routed to human or fraud review;
    - citation existence rate: share of decisions whose citations all resolve.
    """
    total = len(outcomes)
    if total == 0:
        return {
            "total": 0,
            "correct": 0,
            "decision_accuracy": 0.0,
            "abstention_rate": 0.0,
            "automatic_precision": 0.0,
            "review_recall": 0.0,
            "invalid_citation_decisions": 0,
            "citation_existence_rate": 1.0,
        }

    correct = sum(1 for outcome in outcomes if outcome.matches)
    automatic = [
        outcome
        for outcome in outcomes
        if outcome.decision.route.value == "automatic"
    ]
    automatic_correct = sum(1 for outcome in automatic if outcome.matches)
    expected_review = [
        outcome
        for outcome in outcomes
        if outcome.expected_route in ("human_review", "fraud_review")
    ]
    review_hit = sum(
        1
        for outcome in expected_review
        if outcome.decision.route.value in ("human_review", "fraud_review")
    )
    invalid = sum(1 for outcome in outcomes if not outcome.citation_existence_ok)
    abstention = sum(
        1 for outcome in outcomes if outcome.decision.route.value != "automatic"
    ) / total

    return {
        "total": total,
        "correct": correct,
        "decision_accuracy": round(correct / total, 4),
        "abstention_rate": round(abstention, 4),
        "automatic_precision": (
            round(automatic_correct / len(automatic), 4) if automatic else 1.0
        ),
        "review_recall": (
            round(review_hit / len(expected_review), 4)
            if expected_review
            else 1.0
        ),
        "invalid_citation_decisions": invalid,
        "citation_existence_rate": round(1.0 - invalid / total, 4),
    }
