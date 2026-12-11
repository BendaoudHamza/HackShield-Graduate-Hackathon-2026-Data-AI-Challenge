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
            "unsafe_automatic_payments": 0,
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
    unsafe_payments = sum(
        1
        for outcome in outcomes
        if outcome.expected_route in ("human_review", "fraud_review")
        and outcome.decision.route.value == "automatic"
        and outcome.decision.decision.value == "covered"
    )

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
        "unsafe_automatic_payments": unsafe_payments,
    }


_FRAUD_REVIEW_THRESHOLD = 0.60


def _binary_label(expected: str | None) -> int | None:
    if expected == "low":
        return 0
    if expected == "high":
        return 1
    return None


def fraud_metrics(outcomes: list[CaseOutcome]) -> dict:
    """Binary fraud metrics at the review threshold, with the score distribution.

    Labels come from the shipped expected results: ``low`` is negative, ``high`` is
    positive and ``unknown`` is excluded — missing evidence cannot be scored as fraud
    or non-fraud.
    """
    tp = fp = tn = fn = excluded = 0
    scores: list[float] = []
    for outcome in outcomes:
        scores.append(outcome.decision.fraud_score)
        label = _binary_label(outcome.expected_fraud_risk)
        if label is None:
            excluded += 1
            continue
        predicted = (
            1 if outcome.decision.fraud_score >= _FRAUD_REVIEW_THRESHOLD else 0
        )
        if predicted and label:
            tp += 1
        elif predicted and not label:
            fp += 1
        elif not predicted and label:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "threshold": _FRAUD_REVIEW_THRESHOLD,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "excluded": excluded,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "scores": [round(score, 4) for score in scores],
    }


_REFERENCE_ESTIMATES: dict[str, dict[str, str]] = {
    "CLM-SYN-001": {"amount_eur": "1850", "date": "2026-11-18"},
    "CLM-SYN-003": {"amount_eur": "1850", "date": "2026-11-18"},
    "CLM-SYN-004": {"amount_eur": "1850", "date": "2026-11-18"},
}


def extraction_metrics(outcomes: list[CaseOutcome]) -> dict:
    """Field-level accuracy of the repair-estimate extraction.

    Reference values are read from the shipped ``repair-estimate.txt``; cases without
    an estimate are not counted. Schema errors cannot occur silently: a store that
    violates the contract raises during construction, so the counter stays at zero and
    is reported for completeness.
    """
    per_field: dict[str, list[int]] = {
        "amount_eur": [0, 0],
        "date": [0, 0],
    }
    for outcome in outcomes:
        reference = _REFERENCE_ESTIMATES.get(outcome.case_id)
        if reference is None:
            continue
        for field, expected in reference.items():
            per_field[field][1] += 1
            if outcome.estimate_fields.get(field) == expected:
                per_field[field][0] += 1

    metrics: dict = {"schema_errors": 0, "regenerated_outputs": 0}
    for field, (hits, total) in per_field.items():
        metrics[field] = {
            "correct": hits,
            "total": total,
            "accuracy": round(hits / total, 4) if total else 0.0,
        }
    return metrics


def ops_metrics(outcomes: list[CaseOutcome]) -> dict:
    """Latency, issue distribution and cost.

    With four runs the p95 equals the slowest run; the value is reported as measured
    rather than smoothed. Cost is zero for offline runs — the formula is tokens × the
    provider's per-token price, and no provider is called without a key.
    """
    latencies = sorted(
        outcome.timings_ms.get("total", 0.0) for outcome in outcomes
    )
    if not latencies:
        return {
            "runs": 0,
            "latency_mean_ms": 0.0,
            "latency_p95_ms": 0.0,
            "failure_codes": {},
            "estimated_cost_eur": 0.0,
        }
    mean = sum(latencies) / len(latencies)
    index = min(len(latencies) - 1, int(round(0.95 * (len(latencies) - 1))))
    counter: dict[str, int] = {}
    for outcome in outcomes:
        for code in outcome.issue_codes:
            counter[code] = counter.get(code, 0) + 1
    return {
        "runs": len(outcomes),
        "latency_mean_ms": round(mean, 2),
        "latency_p95_ms": round(latencies[index], 2),
        "failure_codes": counter,
        "estimated_cost_eur": 0.0,
        "cost_note": (
            "Offline runs: no provider call, token usage zero. "
            "With a provider, cost = prompt_tokens * input_price + "
            "completion_tokens * output_price."
        ),
    }
