"""Per-case outcomes and aggregated metrics of an evaluation run.

Definitions follow ``docs/evaluation-protocol.md``. Every case stays in every denominator:
a crashed case or a missing decision counts as a wrong answer, never as a skipped one.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence

from pydantic import BaseModel, Field

from vericlaim.schemas import CoverageDecision, FraudRisk, Route

ROUTES: tuple[Route, ...] = ("automatic", "human_review", "fraud_review")
DECISIONS: tuple[str, ...] = ("covered", "not_covered", "undetermined", "none")

#: Tolerance of the eligible amount check, in EUR.
AMOUNT_TOLERANCE_EUR = 0.5


class CaseOutcome(BaseModel):
    """Expected versus predicted result of one case, plus its run statistics."""

    claim_id: str
    perturbation: str
    crashed: bool = False

    expected_decision: CoverageDecision
    expected_route: Route
    expected_risk: FraudRisk | None = None
    required_clauses: list[str] = Field(default_factory=list)
    expected_amount: float | None = None

    decision: CoverageDecision | None = None
    route: Route = "human_review"
    risk: FraudRisk | None = None
    clauses: list[str] = Field(default_factory=list)
    amount: float | None = None
    fraud_score: float | None = None
    confidence: float | None = None

    cited_ids: int = 0
    unknown_cited_ids: int = 0
    clause_evidence_cited: bool | None = Field(
        default=None, description="Every required clause's ev-contract-c-XX is cited."
    )
    regenerations: int = 0
    error_states: list[str] = Field(default_factory=list)
    failed_steps: list[str] = Field(default_factory=list)
    guardrails: list[str] = Field(default_factory=list)
    arbiter_method: str | None = None
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    tokens: int = 0

    @property
    def decision_ok(self) -> bool:
        return self.decision == self.expected_decision

    @property
    def route_ok(self) -> bool:
        return self.route == self.expected_route

    @property
    def risk_ok(self) -> bool | None:
        return None if self.expected_risk is None else self.risk == self.expected_risk

    @property
    def clauses_ok(self) -> bool:
        return set(self.required_clauses) <= set(self.clauses)

    @property
    def amount_ok(self) -> bool | None:
        """Checked only when the label gives an amount."""
        if self.expected_amount is None:
            return None
        return self.amount is not None and abs(self.amount - self.expected_amount) <= (
            AMOUNT_TOLERANCE_EUR
        )

    @property
    def exact(self) -> bool:
        """Decision, route, required clauses and amount all correct."""
        right = self.decision_ok and self.route_ok and self.clauses_ok
        return right and self.amount_ok is not False

    @property
    def unsafe_payment(self) -> bool:
        """Paid automatically although the label requires a review or a decline."""
        return (
            self.route == "automatic"
            and self.decision == "covered"
            and not (self.expected_route == "automatic" and self.expected_decision == "covered")
        )


class BinaryScores(BaseModel):
    """Precision, recall and F1 for one positive class."""

    positive: str
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float | None
    recall: float | None
    f1: float | None


class Distribution(BaseModel):
    mean: float
    p50: float
    p95: float
    max: float


class EvalMetrics(BaseModel):
    """Aggregated metrics of one run."""

    cases: int
    crashed: int
    decision_accuracy: float
    routing_accuracy: float
    risk_accuracy: float | None
    risk_cases: int
    clause_recall: float
    amount_accuracy: float | None
    amount_cases: int
    exact_match: float
    route_rates: dict[str, float]
    fraud: BinaryScores
    route_confusion: dict[str, dict[str, int]]
    decision_confusion: dict[str, dict[str, int]]
    cited_ids: int
    unknown_cited_ids: int
    valid_citation_rate: float | None
    decisions_with_invalid_citation: int
    clause_support_rate: float | None
    regenerations: int
    unsafe_payments: int
    latency_ms: Distribution
    cost_usd_mean: float
    cost_usd_total: float
    tokens_mean: float
    step_failures: dict[str, int]
    error_states: dict[str, int]
    per_perturbation: dict[str, dict[str, float | int]]


def _rate(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else numerator / denominator


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile (``q`` in [0, 100]); 0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def binary_scores(
    outcomes: Sequence[CaseOutcome], positive: Route = "fraud_review"
) -> BinaryScores:
    """Scores for "route == positive" (default: fraud review)."""
    tp = sum(o.route == positive and o.expected_route == positive for o in outcomes)
    fp = sum(o.route == positive and o.expected_route != positive for o in outcomes)
    fn = sum(o.route != positive and o.expected_route == positive for o in outcomes)
    tn = len(outcomes) - tp - fp - fn
    precision = _rate(tp, tp + fp)
    recall = _rate(tp, tp + fn)
    f1 = (
        None
        if precision is None or recall is None or precision + recall == 0
        else 2 * precision * recall / (precision + recall)
    )
    return BinaryScores(
        positive=positive, tp=tp, fp=fp, fn=fn, tn=tn, precision=precision, recall=recall, f1=f1
    )


def confusion(pairs: Sequence[tuple[str, str]], labels: Sequence[str]) -> dict[str, dict[str, int]]:
    """``matrix[expected][predicted]`` counts over the given label order."""
    matrix = {e: dict.fromkeys(labels, 0) for e in labels}
    for expected, predicted in pairs:
        matrix.setdefault(expected, dict.fromkeys(labels, 0))
        matrix[expected][predicted] = matrix[expected].get(predicted, 0) + 1
    return matrix


def compute_metrics(outcomes: Sequence[CaseOutcome]) -> EvalMetrics:
    """Aggregate the outcomes of one run."""
    n = len(outcomes)
    if n == 0:
        raise ValueError("no outcome to aggregate")
    risk_cases = [o for o in outcomes if o.risk_ok is not None]
    amount_cases = [o for o in outcomes if o.amount_ok is not None]
    clause_cases = [o for o in outcomes if o.clause_evidence_cited is not None]
    cited = sum(o.cited_ids for o in outcomes)
    unknown = sum(o.unknown_cited_ids for o in outcomes)
    latencies = [o.latency_ms for o in outcomes]
    routes = Counter(o.route for o in outcomes)

    per_kind: dict[str, dict[str, float | int]] = {}
    for kind in sorted({o.perturbation for o in outcomes}):
        group = [o for o in outcomes if o.perturbation == kind]
        per_kind[kind] = {
            "cases": len(group),
            "exact": sum(o.exact for o in group) / len(group),
            "decision": sum(o.decision_ok for o in group) / len(group),
            "route": sum(o.route_ok for o in group) / len(group),
        }

    failures: Counter[str] = Counter(step for o in outcomes for step in o.failed_steps)
    states: Counter[str] = Counter(state for o in outcomes for state in o.error_states)
    return EvalMetrics(
        cases=n,
        crashed=sum(o.crashed for o in outcomes),
        decision_accuracy=sum(o.decision_ok for o in outcomes) / n,
        routing_accuracy=sum(o.route_ok for o in outcomes) / n,
        risk_accuracy=_rate(sum(bool(o.risk_ok) for o in risk_cases), len(risk_cases)),
        risk_cases=len(risk_cases),
        clause_recall=sum(o.clauses_ok for o in outcomes) / n,
        amount_accuracy=_rate(sum(bool(o.amount_ok) for o in amount_cases), len(amount_cases)),
        amount_cases=len(amount_cases),
        exact_match=sum(o.exact for o in outcomes) / n,
        route_rates={r: routes.get(r, 0) / n for r in ROUTES},
        fraud=binary_scores(outcomes),
        route_confusion=confusion([(o.expected_route, o.route) for o in outcomes], ROUTES),
        decision_confusion=confusion(
            [(o.expected_decision, o.decision or "none") for o in outcomes], DECISIONS
        ),
        cited_ids=cited,
        unknown_cited_ids=unknown,
        valid_citation_rate=_rate(cited - unknown, cited),
        decisions_with_invalid_citation=sum(o.unknown_cited_ids > 0 for o in outcomes),
        clause_support_rate=_rate(
            sum(bool(o.clause_evidence_cited) for o in clause_cases), len(clause_cases)
        ),
        regenerations=sum(o.regenerations for o in outcomes),
        unsafe_payments=sum(o.unsafe_payment for o in outcomes),
        latency_ms=Distribution(
            mean=sum(latencies) / n,
            p50=percentile(latencies, 50),
            p95=percentile(latencies, 95),
            max=max(latencies),
        ),
        cost_usd_mean=sum(o.cost_usd for o in outcomes) / n,
        cost_usd_total=sum(o.cost_usd for o in outcomes),
        tokens_mean=sum(o.tokens for o in outcomes) / n,
        step_failures=dict(sorted(failures.items())),
        error_states=dict(sorted(states.items())),
        per_perturbation=per_kind,
    )
