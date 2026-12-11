"""S11 - Metrics over labelled runs (pure functions, no I/O, no plotting).

Input: a list of ``EvalRecord`` (one label from ``labels.json`` + the ``RunResult`` the pipeline produced
for that claim). Output: plain JSON-ready dicts. A ratio with an empty denominator is ``None`` (JSON
``null``), never a made-up 0.0 or 1.0.

What is computed (BUILD_GUIDE S11 / RESULTS_EXPECTATIONS list)
-------------------------------------------------------------
``decisions``     decision accuracy, routing accuracy, joint accuracy, per-route precision / recall / F1,
                  route and decision confusion matrices, human-review rate (and the expected rate), per-scenario accuracy
``citations``     citation-valid rate (the validator re-run on the FINAL decision; the gate is 100 %),
                  required-citation recall, share of decisions replaced by the safe fallback, share of arbiter
                  outputs the validator had to reject
``fraud``         precision / recall / F1 + 2x2 confusion matrix for "fraud review expected" (positive = risk level
                  ``high``), 4-level risk accuracy, score histogram data, threshold sweep, the F1-optimal threshold,
                  false-positive / false-negative examples
``extraction``    exact match of the incident date, declared amount, estimate amount and estimate date
``latency``       mean / p95 / max per pipeline step in milliseconds (p95 = nearest rank)
``agent_failures`` share of runs in which each stage recorded an explicit error
``error_attribution`` for every wrong decision, the stage held responsible (heuristic, see ``attribute_stage``)
``cost``          0 for the rules-only arbiter; unknown (None) when the LLM arbiter was used, because
                  ``RunResult`` does not carry token usage

Not measured here: vision quality (S4c has its own file), real-world fraud prevalence, real customers.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import Counter
from dataclasses import dataclass
from typing import Any

from vericlaim import validator
from vericlaim.orchestrator import RunResult
from vericlaim.schemas import FRAUD_HIGH_THRESHOLD, FRAUD_MEDIUM_THRESHOLD

__all__ = [
    "DECISIONS",
    "ROUTES",
    "RISK_LEVELS",
    "EvalRecord",
    "attribute_stage",
    "build_record",
    "choose_threshold",
    "evaluate",
    "fraud_at_threshold",
    "p95",
    "threshold_sweep",
]

ROUTES: tuple[str, ...] = ("automatic", "human_review", "fraud_review")
DECISIONS: tuple[str, ...] = ("covered", "not_covered", "undetermined")
RISK_LEVELS: tuple[str, ...] = ("low", "medium", "high", "unknown")
STAGES: tuple[str, ...] = (
    "intake", "form", "policy", "document", "image", "consistency", "contract_load", "contract", "fraud", "arbiter", "validator",
)  # fmt: skip
LATENCY_STEPS: tuple[str, ...] = (
    "load", "intake", "form", "policy", "document", "image", "specialists", "consistency", "contract_load", "contract",
    "fraud", "arbiter", "validator", "letter", "total",
)  # fmt: skip
MAX_EXAMPLES = 10

_WHERE_PREFIX_TO_STAGE = (("ev-form-", "form"), ("ev-policy-", "policy"), ("ev-pdf-", "document"), ("ev-image-", "image"))


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #


@dataclass
class EvalRecord:
    label: dict[str, Any]
    result: RunResult
    #: Violations the citation validator reports for the FINAL decision (``[]`` = every citation traces).
    violations: list[str]

    @property
    def claim_id(self) -> str:
        return str(self.label["claim_id"])


def build_record(label: dict[str, Any], result: RunResult) -> EvalRecord:
    """Pair a label with its result and re-run the citation validator on the final decision."""
    try:
        violations = validator.validate_decision(result.decision, result.store, result.clauses)
    except Exception as exc:  # the validator itself must not break the evaluation: count it as a violation
        violations = [f"validator could not run ({type(exc).__name__})"]
    return EvalRecord(label=label, result=result, violations=list(violations))


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def _ratio(numerator: float, denominator: float, digits: int = 4) -> float | None:
    return None if denominator == 0 else round(numerator / denominator, digits)


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None or precision + recall == 0:
        return None
    return round(2 * precision * recall / (precision + recall), 4)


def p95(values: list[float]) -> float | None:
    """95th percentile by the nearest-rank method (no interpolation); None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def _confusion(records: list[EvalRecord], truth: Any, predicted: Any, labels: tuple[str, ...]) -> dict[str, Any]:
    index = {name: i for i, name in enumerate(labels)}
    matrix = [[0] * len(labels) for _ in labels]
    for record in records:
        actual, guess = truth(record), predicted(record)
        if actual in index and guess in index:
            matrix[index[actual]][index[guess]] += 1
    return {"labels": list(labels), "rows": "expected", "columns": "predicted", "matrix": matrix}


def _day(value: Any) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _attribute(record: EvalRecord, evidence_id: str, *keys: str) -> Any:
    evidence = record.result.store.get(evidence_id)
    if evidence is None:
        return None
    for key in keys:
        if evidence.attributes.get(key) is not None:
            return evidence.attributes[key]
    return None


def _decision_ok(record: EvalRecord) -> bool:
    return record.result.decision.decision == record.label["coverage_decision"]


def _route_ok(record: EvalRecord) -> bool:
    return record.result.decision.route == record.label["route"]


# --------------------------------------------------------------------------- #
# Decisions and routing
# --------------------------------------------------------------------------- #


def _per_class(records: list[EvalRecord], truth: Any, predicted: Any, classes: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in classes:
        tp = sum(1 for r in records if truth(r) == name and predicted(r) == name)
        fp = sum(1 for r in records if truth(r) != name and predicted(r) == name)
        fn = sum(1 for r in records if truth(r) == name and predicted(r) != name)
        precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
        out[name] = {"precision": precision, "recall": recall, "f1": _f1(precision, recall), "support": tp + fn, "predicted": tp + fp}
    return out


def decision_metrics(records: list[EvalRecord]) -> dict[str, Any]:
    n = len(records)
    by_scenario: dict[str, dict[str, Any]] = {}
    for scenario in sorted({r.label["scenario"] for r in records}):
        group = [r for r in records if r.label["scenario"] == scenario]
        by_scenario[scenario] = {
            "n": len(group),
            "decision_accuracy": _ratio(sum(_decision_ok(r) for r in group), len(group)),
            "routing_accuracy": _ratio(sum(_route_ok(r) for r in group), len(group)),
        }
    expected_route = lambda r: r.label["route"]  # noqa: E731
    got_route = lambda r: r.result.decision.route  # noqa: E731
    return {
        "n": n,
        "decision_accuracy": _ratio(sum(_decision_ok(r) for r in records), n),
        "routing_accuracy": _ratio(sum(_route_ok(r) for r in records), n),
        "joint_accuracy": _ratio(sum(_decision_ok(r) and _route_ok(r) for r in records), n),
        "per_route": _per_class(records, expected_route, got_route, ROUTES),
        "per_decision": _per_class(records, lambda r: r.label["coverage_decision"], lambda r: r.result.decision.decision, DECISIONS),
        "route_confusion": _confusion(records, expected_route, got_route, ROUTES),
        "decision_confusion": _confusion(records, lambda r: r.label["coverage_decision"], lambda r: r.result.decision.decision, DECISIONS),
        "human_review_rate": _ratio(sum(r.result.decision.needs_human_review for r in records), n),
        "expected_human_review_rate": _ratio(sum(bool(r.label["needs_human_review"]) for r in records), n),
        "by_scenario": by_scenario,
    }


# --------------------------------------------------------------------------- #
# Citations
# --------------------------------------------------------------------------- #


def citation_metrics(records: list[EvalRecord]) -> dict[str, Any]:
    n = len(records)
    valid = [r for r in records if not r.violations]
    required_ok = [r for r in records if set(r.label["required_citations"]) <= set(r.result.decision.citations)]
    invalid = [{"claim_id": r.claim_id, "violations": r.violations[:3]} for r in records if r.violations]
    return {
        "citation_valid_rate": _ratio(len(valid), n),
        "gate_100_percent": len(valid) == n,
        "required_citation_recall": _ratio(len(required_ok), n),
        "fallback_rate": _ratio(sum(r.result.arbiter_source == "fallback" for r in records), n),
        # The final decision always passes the validator, so also count how often it had to REJECT the arbiter's output.
        "rejected_by_validator_rate": _ratio(
            sum(any(e.state.value == "citation_invalid" for e in r.result.store.errors) for r in records), n
        ),
        "invalid_examples": invalid[:MAX_EXAMPLES],
    }


# --------------------------------------------------------------------------- #
# Fraud
# --------------------------------------------------------------------------- #


def _positive(record: EvalRecord) -> bool:
    return bool(record.label["fraud_review_expected"])


def fraud_at_threshold(records: list[EvalRecord], threshold: float) -> dict[str, Any]:
    """Binary fraud-review metrics when "predicted positive" means ``fraud score >= threshold``."""
    return _binary(records, lambda r: r.result.decision.fraud_score >= threshold)


def _binary(records: list[EvalRecord], predicted: Any) -> dict[str, Any]:
    tp = sum(1 for r in records if _positive(r) and predicted(r))
    fp = sum(1 for r in records if not _positive(r) and predicted(r))
    fn = sum(1 for r in records if _positive(r) and not predicted(r))
    tn = len(records) - tp - fp - fn
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    return {
        "precision": precision, "recall": recall, "f1": _f1(precision, recall),
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }  # fmt: skip


def threshold_sweep(records: list[EvalRecord], thresholds: list[float] | None = None) -> list[dict[str, Any]]:
    grid = thresholds if thresholds is not None else [round(0.05 * i, 2) for i in range(1, 20)]
    return [{"threshold": t, **fraud_at_threshold(records, t)} for t in grid]


def choose_threshold(sweep: list[dict[str, Any]], default: float = FRAUD_HIGH_THRESHOLD) -> dict[str, Any]:
    """Threshold with the best F1; ties go to the one closest to ``default``. Call this on DEV only."""
    scored = [row for row in sweep if row["f1"] is not None]
    if not scored:
        return {"threshold": default, "f1": None, "reason": "no threshold gives a defined F1 (no positives predicted)"}
    best = max(scored, key=lambda row: (row["f1"], -abs(row["threshold"] - default)))
    return {"threshold": best["threshold"], "f1": best["f1"], "reason": "max F1 on the dev split"}


def _example(record: EvalRecord) -> dict[str, Any]:
    d = record.result.decision
    return {
        "claim_id": record.claim_id, "scenario": record.label["scenario"], "variant": record.label["variant"],
        "fraud_score": d.fraud_score, "risk_level": record.result.store.fraud.risk_level,
        "signals": list(d.fraud_signals), "route": d.route,
    }  # fmt: skip


def fraud_metrics(records: list[EvalRecord], tuned_threshold: float | None = None) -> dict[str, Any]:
    """Operational metrics (positive = risk level ``high``), sweep, histogram data and error examples."""
    predicted_high = lambda r: r.result.store.fraud.risk_level == "high"  # noqa: E731
    sweep = threshold_sweep(records)
    out: dict[str, Any] = {
        "positive_class": "fraud review expected (contradictory scenario)",
        "operational_rule": f"predicted positive when risk level is 'high' (score >= {FRAUD_HIGH_THRESHOLD}, evidence sufficient)",
        "thresholds": {"medium": FRAUD_MEDIUM_THRESHOLD, "high": FRAUD_HIGH_THRESHOLD},
        "operational": _binary(records, predicted_high),
        "risk_accuracy": _ratio(sum(r.result.store.fraud.risk_level == r.label["fraud_risk"] for r in records), len(records)),
        "risk_confusion": _confusion(records, lambda r: r.label["fraud_risk"], lambda r: r.result.store.fraud.risk_level, RISK_LEVELS),
        "threshold_sweep": sweep,
        "threshold_selected_on_this_split": choose_threshold(sweep),
        "false_positive_examples": [_example(r) for r in records if not _positive(r) and predicted_high(r)][:MAX_EXAMPLES],
        "false_negative_examples": [_example(r) for r in records if _positive(r) and not predicted_high(r)][:MAX_EXAMPLES],
        "score_histogram": _histogram(records),
    }
    if tuned_threshold is not None:
        out["at_dev_threshold"] = {"threshold": tuned_threshold, **fraud_at_threshold(records, tuned_threshold)}
    return out


def _histogram(records: list[EvalRecord], bins: int = 20) -> dict[str, Any]:
    edges = [round(i / bins, 4) for i in range(bins + 1)]
    counts = {"fraud_review_expected": [0] * bins, "other": [0] * bins}
    for r in records:
        slot = min(bins - 1, int(r.result.decision.fraud_score * bins))
        counts["fraud_review_expected" if _positive(r) else "other"][slot] += 1
    return {"bin_edges": edges, "counts": counts}


# --------------------------------------------------------------------------- #
# Extraction
# --------------------------------------------------------------------------- #

_FIELDS: tuple[tuple[str, str, tuple[str, ...], str, str], ...] = (
    # (name, evidence id, attribute keys, truth key, kind)
    ("incident_date", "ev-form-incident-date", ("incident_date", "date"), "incident_date", "date"),
    ("declared_amount", "ev-form-declared-amount", ("declared_amount_eur", "amount_eur"), "declared_amount_eur", "amount"),
    ("estimate_amount", "ev-pdf-estimate-amount", ("amount_eur",), "estimate_amount_eur", "amount"),
    ("estimate_date", "ev-pdf-estimate-date", ("estimate_date",), "estimate_date", "date"),
)


def _field_matches(record: EvalRecord, evidence_id: str, keys: tuple[str, ...], truth_key: str, kind: str) -> tuple[bool, bool]:
    """``(applicable, exact)``: applicable when the ground truth has a value for this field."""
    truth = record.label["truth"].get(truth_key)
    if truth is None:
        return False, False
    raw = _attribute(record, evidence_id, *keys)
    if kind == "date":
        got, want = _day(raw), _day(truth)
        return True, got is not None and got == want
    got_n, want_n = _number(raw), _number(truth)
    return True, got_n is not None and want_n is not None and abs(got_n - want_n) < 1e-9


def extraction_metrics(records: list[EvalRecord]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    misses: list[dict[str, Any]] = []
    for name, evidence_id, keys, truth_key, kind in _FIELDS:
        applicable = exact = 0
        for record in records:
            is_applicable, is_exact = _field_matches(record, evidence_id, keys, truth_key, kind)
            applicable += is_applicable
            exact += is_exact
            if is_applicable and not is_exact and len(misses) < MAX_EXAMPLES:
                misses.append({"claim_id": record.claim_id, "field": name, "expected": record.label["truth"][truth_key],
                               "got": _attribute(record, evidence_id, *keys)})  # fmt: skip
        out[name] = {"exact_match_rate": _ratio(exact, applicable), "n_evaluated": applicable, "n_exact": exact}
    # Evidence that should not exist: an estimate value extracted although no estimate was attached.
    phantom = sum(
        1 for r in records
        if r.label["truth"].get("estimate_amount_eur") is None and r.result.store.get("ev-pdf-estimate-amount") is not None
    )  # fmt: skip
    out["phantom_estimate_extractions"] = phantom
    out["mismatch_examples"] = misses
    return out


# --------------------------------------------------------------------------- #
# Latency, failures
# --------------------------------------------------------------------------- #


def latency_metrics(records: list[EvalRecord]) -> dict[str, Any]:
    steps: dict[str, Any] = {}
    for step in LATENCY_STEPS:
        values = [r.result.timings[step] * 1000.0 for r in records if step in r.result.timings]
        if values:
            steps[step] = {
                "n": len(values), "mean_ms": round(sum(values) / len(values), 3),
                "p95_ms": round(p95(values) or 0.0, 3), "max_ms": round(max(values), 3),
            }  # fmt: skip
    return {
        "unit": "milliseconds",
        "p95_method": "nearest rank",
        "note": "form/policy/document/image run in parallel threads: their durations overlap inside 'specialists'",
        "steps": steps,
    }


def _stage_of(where: str) -> str:
    for prefix, stage in _WHERE_PREFIX_TO_STAGE:
        if where.startswith(prefix):
            return stage
    return where


def agent_failure_metrics(records: list[EvalRecord]) -> dict[str, Any]:
    n = len(records)
    failed: Counter[str] = Counter()
    states: Counter[str] = Counter()
    for record in records:
        seen = {_stage_of(e.where) for e in record.result.store.errors}
        failed.update(seen)
        states.update(e.state.value for e in record.result.store.errors)
    stages = sorted(set(STAGES) | set(failed))
    return {
        "definition": "share of runs in which the stage recorded at least one explicit error state",
        "per_stage": {stage: {"runs_with_error": failed[stage], "failure_rate": _ratio(failed[stage], n)} for stage in stages},
        "any_error_rate": _ratio(sum(bool(r.result.store.errors) for r in records), n),
        "error_states": dict(sorted(states.items())),
        "arbiter_sources": dict(sorted(Counter(r.result.arbiter_source for r in records).items())),
    }


# --------------------------------------------------------------------------- #
# Per-stage error attribution
# --------------------------------------------------------------------------- #


def attribute_stage(record: EvalRecord) -> tuple[str, str]:
    """Which stage is responsible for a wrong decision? Heuristic, first match wins.

    1. ``intake``      the intake rejected a claim that the generator built as valid
    2. ``extraction``  a specialist recorded an error, or an extracted value (dates, amounts) differs from the ground truth
    3. ``retrieval``   a clause the label requires was not judged applicable (``store.clause_ids``)
    4. ``fraud``       the fraud risk level differs from the expected one
    5. ``arbiter``     everything upstream matches the label, so the decision rule itself is at fault
    """
    store = record.result.store
    if any(e.state.value == "invalid_input" for e in store.errors):
        return "intake", "invalid_input recorded for a claim built as valid"
    bad_fields = [
        name for name, evidence_id, keys, truth_key, kind in _FIELDS
        if (lambda applicable_exact: applicable_exact[0] and not applicable_exact[1])(_field_matches(record, evidence_id, keys, truth_key, kind))
    ]  # fmt: skip
    specialist_errors = sorted({_stage_of(e.where) for e in store.errors} & {"form", "policy", "document", "image"})
    if bad_fields or specialist_errors:
        return "extraction", "; ".join([*(f"{f} differs from truth" for f in bad_fields), *(f"{s} agent error" for s in specialist_errors)])
    missing_clauses = sorted(set(record.label["required_citations"]) - set(store.clause_ids))
    if missing_clauses:
        return "retrieval", f"clauses not judged applicable: {missing_clauses}"
    if store.fraud.risk_level != record.label["fraud_risk"]:
        return "fraud", f"risk level {store.fraud.risk_level!r}, expected {record.label['fraud_risk']!r}"
    return "arbiter", "evidence, clauses and risk level match the label"


def error_attribution(records: list[EvalRecord]) -> dict[str, Any]:
    wrong = [r for r in records if not (_decision_ok(r) and _route_ok(r))]
    stages = Counter()
    examples = []
    for record in wrong:
        stage, reason = attribute_stage(record)
        stages[stage] += 1
        if len(examples) < MAX_EXAMPLES:
            d = record.result.decision
            examples.append({
                "claim_id": record.claim_id, "scenario": record.label["scenario"], "variant": record.label["variant"],
                "expected": [record.label["coverage_decision"], record.label["route"]], "got": [d.decision, d.route],
                "stage": stage, "reason": reason,
            })  # fmt: skip
    return {
        "n_wrong": len(wrong),
        "heuristic": "intake > extraction > retrieval > fraud > arbiter (first stage whose output disagrees with the label)",
        "by_stage": {stage: stages.get(stage, 0) for stage in ("intake", "extraction", "retrieval", "fraud", "arbiter")},
        "examples": examples,
    }


# --------------------------------------------------------------------------- #
# Cost
# --------------------------------------------------------------------------- #


def cost_metrics(records: list[EvalRecord]) -> dict[str, Any]:
    sources = Counter(r.result.arbiter_source for r in records)
    if sources.get("llm", 0) == 0:
        return {"estimated_cost_per_claim_usd": 0.0, "basis": "rules-only arbiter: no model call, no token cost", "arbiter_sources": dict(sources)}
    return {
        "estimated_cost_per_claim_usd": None,
        "basis": "the LLM arbiter was used but RunResult does not carry token usage; read it from llm_arbiter.ArbiterRun",
        "arbiter_sources": dict(sources),
    }


# --------------------------------------------------------------------------- #
# Everything
# --------------------------------------------------------------------------- #


def evaluate(records: list[EvalRecord], *, dev_threshold: float | None = None) -> dict[str, Any]:
    """All metrics for one split. ``dev_threshold`` (chosen on dev) is applied, not re-chosen, on test."""
    return {
        "decisions": decision_metrics(records),
        "citations": citation_metrics(records),
        "fraud": fraud_metrics(records, tuned_threshold=dev_threshold),
        "extraction": extraction_metrics(records),
        "latency": latency_metrics(records),
        "agent_failures": agent_failure_metrics(records),
        "error_attribution": error_attribution(records),
        "cost": cost_metrics(records),
    }