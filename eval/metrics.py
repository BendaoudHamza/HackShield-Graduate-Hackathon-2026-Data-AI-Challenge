"""Metrics for one pipeline run on a labelled split (docs/PLAN.md section 6.3).

Inputs are plain dictionaries so the functions can be tested without running the pipeline:
    labels:  list of CaseLabel dicts (vericlaim.models.decision.CaseLabel)
    results: {claim_id: {"decision": Decision dict, "trace": trace dict}}

A label without a pipeline result counts as a wrong decision (the pipeline must always answer).
"""

from __future__ import annotations

import math
from collections import defaultdict

ROUTES = ["automatic", "human_review", "fraud_review"]


def _safe_div(num: float, den: float) -> float | None:
    return None if den == 0 else round(num / den, 4)


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def _is_fraud(label: dict) -> bool:
    flag = label.get("is_fraud_scenario")
    return flag if flag is not None else label["route"] == "fraud_review"


def _rows(labels: list[dict], results: dict) -> list[dict]:
    """One row per label with the pipeline's answer next to the expected one."""
    rows = []
    for lab in labels:
        cid = lab["claim_id"]
        res = results.get(cid)
        dec = res["decision"] if res else None
        trace = res["trace"] if res else {}
        citations = set(dec["citations"]) if dec else set()
        rows.append({
            "claim_id": cid,
            "scenario": lab.get("scenario"),
            "perturbation": lab.get("perturbation"),
            "expected_decision": lab["coverage_decision"],
            "predicted_decision": dec["decision"] if dec else None,
            "expected_route": lab["route"],
            "predicted_route": dec["route"] if dec else None,
            "fraud_score": dec["fraud_score"] if dec else None,
            "eligible_expected": lab.get("eligible_amount_eur"),
            "eligible_predicted": dec.get("eligible_amount_eur") if dec else None,
            "required_citations": lab.get("required_citations", []),
            "citations_ok": set(lab.get("required_citations", [])) <= citations,
            "expected_errors": lab.get("expected_error_states", []),
            "predicted_errors": dec.get("error_states", []) if dec else [],
            "needs_review": dec["needs_human_review"] if dec else True,
            "citation_valid": bool(trace.get("validation", {}).get("valid", False)) if dec else False,
            "is_fraud": _is_fraud(lab),
            "total_ms": trace.get("total_ms"),
            "cost_eur": trace.get("cost_eur", 0.0),
            "stages": trace.get("stages", []),
            "answered": dec is not None,
        })
    return rows


def _binary(y_true: list[bool], y_pred: list[bool]) -> dict:
    tp = sum(t and p for t, p in zip(y_true, y_pred, strict=True))
    fp = sum((not t) and p for t, p in zip(y_true, y_pred, strict=True))
    fn = sum(t and (not p) for t, p in zip(y_true, y_pred, strict=True))
    tn = sum((not t) and (not p) for t, p in zip(y_true, y_pred, strict=True))
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = None if precision is None or recall is None or precision + recall == 0 else \
        round(2 * precision * recall / (precision + recall), 4)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": f1}


def _route_confusion(rows: list[dict]) -> dict:
    matrix = {t: {p: 0 for p in ROUTES} for t in ROUTES}
    for r in rows:
        if r["predicted_route"] in ROUTES:
            matrix[r["expected_route"]][r["predicted_route"]] += 1
    per_route = {}
    for route in ROUTES:
        tp = matrix[route][route]
        predicted = sum(matrix[t][route] for t in ROUTES)
        expected = sum(matrix[route].values())
        per_route[route] = {"precision": _safe_div(tp, predicted), "recall": _safe_div(tp, expected),
                            "support": expected}
    return {"matrix": matrix, "per_route": per_route}


def _group(rows: list[dict], key: str) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r[key] or "-"].append(r)
    out = {}
    for name, members in sorted(groups.items()):
        out[name] = {
            "n": len(members),
            "decision_accuracy": _safe_div(sum(m["predicted_decision"] == m["expected_decision"] for m in members),
                                           len(members)),
            "route_accuracy": _safe_div(sum(m["predicted_route"] == m["expected_route"] for m in members),
                                        len(members)),
        }
    return out


def compute(labels: list[dict], results: dict) -> dict:
    rows = _rows(labels, results)
    n = len(rows)
    answered = [r for r in rows if r["answered"]]

    decision_ok = [r["predicted_decision"] == r["expected_decision"] for r in rows]
    route_ok = [r["predicted_route"] == r["expected_route"] for r in rows]

    ambiguous = [r for r in rows if r["expected_route"] != "automatic"]
    eligible_rows = [r for r in rows if r["eligible_expected"] is not None]
    cited_rows = [r for r in rows if r["required_citations"]]
    error_rows = [r for r in rows if r["expected_errors"]]

    fraud = _binary([r["is_fraud"] for r in rows], [r["predicted_route"] == "fraud_review" for r in rows])
    threshold_curve = []
    for t in [round(0.1 * i, 1) for i in range(1, 10)]:
        scores = [(r["fraud_score"] or 0.0) >= t for r in rows]
        b = _binary([r["is_fraud"] for r in rows], scores)
        threshold_curve.append({"threshold": t, "precision": b["precision"], "recall": b["recall"]})
    histogram = {"fraud": [0] * 10, "not_fraud": [0] * 10}
    for r in rows:
        if r["fraud_score"] is None:
            continue
        bucket = min(int(r["fraud_score"] * 10), 9)
        histogram["fraud" if r["is_fraud"] else "not_fraud"][bucket] += 1

    times = [r["total_ms"] for r in rows if r["total_ms"] is not None]
    stage_stats: dict[str, dict] = defaultdict(lambda: {"durations": [], "failed": 0, "degraded": 0, "runs": 0})
    for r in rows:
        for s in r["stages"]:
            st = stage_stats[s["stage"]]
            st["runs"] += 1
            st["durations"].append(s.get("duration_ms") or 0.0)
            st["failed"] += s["status"] == "failed"
            st["degraded"] += s["status"] == "degraded"
    stages = {
        name: {"runs": st["runs"], "mean_ms": round(sum(st["durations"]) / len(st["durations"]), 3),
               "p95_ms": _p95(st["durations"]), "failure_rate": _safe_div(st["failed"], st["runs"]),
               "degraded_rate": _safe_div(st["degraded"], st["runs"])}
        for name, st in sorted(stage_stats.items())
    }

    return {
        "n_cases": n,
        "answered": len(answered),
        "decision_accuracy": _safe_div(sum(decision_ok), n),
        "route_accuracy": _safe_div(sum(route_ok), n),
        "routing": _route_confusion(rows),
        "human_review_rate": _safe_div(sum(r["needs_review"] for r in rows), n),
        "ambiguous_routed_to_review": _safe_div(sum(r["needs_review"] for r in ambiguous), len(ambiguous)),
        "citation_validity_rate": _safe_div(sum(r["citation_valid"] for r in rows), n),
        "required_citation_recall": _safe_div(sum(r["citations_ok"] for r in cited_rows), len(cited_rows)),
        "eligible_amount_accuracy": _safe_div(
            sum(r["eligible_predicted"] is not None and abs(r["eligible_predicted"] - r["eligible_expected"]) < 0.01
                for r in eligible_rows), len(eligible_rows)),
        "error_state_recall": _safe_div(
            sum(all(e in r["predicted_errors"] for e in r["expected_errors"]) for r in error_rows), len(error_rows)),
        "fraud": {**fraud, "threshold_curve": threshold_curve, "score_histogram": histogram},
        "latency_ms": {"mean": round(sum(times) / len(times), 2) if times else None, "p95": _p95(times)},
        "stages": stages,
        "cost_eur_total": round(sum(r["cost_eur"] for r in rows), 4),
        "cost_eur_per_claim": _safe_div(sum(r["cost_eur"] for r in rows), n),
        "by_scenario": _group(rows, "scenario"),
        "by_perturbation": _group(rows, "perturbation"),
        "false_positives": [r["claim_id"] for r in rows if r["is_fraud"] is False and
                            r["predicted_route"] == "fraud_review"],
        "false_negatives": [r["claim_id"] for r in rows if r["is_fraud"] and r["predicted_route"] != "fraud_review"],
        "wrong_decisions": [{"claim_id": r["claim_id"], "scenario": r["scenario"], "perturbation": r["perturbation"],
                             "expected": f"{r['expected_decision']}/{r['expected_route']}",
                             "predicted": f"{r['predicted_decision']}/{r['predicted_route']}"}
                            for r in rows
                            if r["predicted_decision"] != r["expected_decision"]
                            or r["predicted_route"] != r["expected_route"]],
        "cases": rows,
    }
