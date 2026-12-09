"""Run the pipeline over the dev, hidden and perturbation sets and compute every metric.

Outputs: results/metrics.json, results/metrics.md and results/figures/*.png.
Also exposed as `python -m vericlaim evaluate`. See docs/eval-protocol.md.
"""

import json
import math
import shutil
import statistics
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval.perturb import KINDS, build_perturbations, check_case
from vericlaim.config import RESULTS_DIR, SAMPLE_CLAIM, SYNTHETIC_CLAIMS, SYNTHETIC_EXPECTED
from vericlaim.contract import load_contract
from vericlaim.facts import extract_facts
from vericlaim.models import EvidenceStore
from vericlaim.orchestrator import run_claim
from vericlaim.validator import check_citations

REPO_ROOT = Path(__file__).resolve().parents[1]
HIDDEN_DIR = REPO_ROOT / "data" / "hidden-eval"
VISION_METRICS = RESULTS_DIR / "vision" / "test_metrics.json"
ROUTES = ["automatic", "human_review", "fraud_review"]

_DEV_ESTIMATE = {
    "estimate_amount_eur": 1850.0,
    "estimate_date": "2026-11-18",
    "estimate_zone": "aile avant gauche et portiere avant gauche",
    "estimate_layout": "fr",
}
DEV_GROUND_TRUTH = {"CLM-SYN-001": _DEV_ESTIMATE, "CLM-SYN-003": _DEV_ESTIMATE, "CLM-SYN-004": _DEV_ESTIMATE}
# Label of the sample claim from the approved decision "unknown policy period -> human review, C-01".
DEV_SAMPLE_EXPECTED = {
    "claim_id": "CLM-DEMO-001",
    "scenario": "dev_sample_unknown_policy_period",
    "coverage_decision": "undetermined",
    "route": "human_review",
    "fraud_risk": "low",
    "required_citations": ["C-01"],
    "eligible_amount_eur": None,
    "ground_truth": _DEV_ESTIMATE,
}


@dataclass
class ClaimRun:
    """One pipeline run with its expected label."""

    set_name: str
    claim_id: str
    expected: dict[str, Any]
    decision: dict[str, Any]
    store: EvidenceStore
    trace: dict[str, Any]
    cpu_s: float
    citation_report: dict[str, Any]
    decision_file: bool


def _run(
    set_name: str, claims_path: Path, claim_id: str | None, expected: dict[str, Any], out: Path
) -> ClaimRun:
    clause_ids = set(load_contract().all_clause_ids())
    cpu0 = time.process_time()
    res = run_claim(claims_path, claim_id=claim_id, out_root=out)
    cpu = time.process_time() - cpu0
    report = check_citations(res.decision, res.store, clause_ids)
    return ClaimRun(
        set_name=set_name,
        claim_id=res.claim_id,
        expected=expected,
        decision=res.decision.model_dump(mode="json"),
        store=res.store,
        trace=res.trace,
        cpu_s=cpu,
        citation_report=report.model_dump(),
        decision_file=bool(res.files.get("decision")) and res.files["decision"].is_file(),
    )


def _dev_items() -> list[tuple[Path, str | None, dict[str, Any]]]:
    items: list[tuple[Path, str | None, dict[str, Any]]] = []
    for e in json.loads(SYNTHETIC_EXPECTED.read_text(encoding="utf-8")):
        exp = {**e, "scenario": f"dev_{e['claim_id']}", "ground_truth": DEV_GROUND_TRUTH.get(e["claim_id"])}
        exp.setdefault("eligible_amount_eur", 1550.0 if e["claim_id"] == "CLM-SYN-001" else None)
        items.append((SYNTHETIC_CLAIMS, e["claim_id"], exp))
    items.append((SAMPLE_CLAIM, None, DEV_SAMPLE_EXPECTED))
    return items


def _hidden_items(hidden_dir: Path, limit: int | None) -> list[tuple[Path, str | None, dict[str, Any]]]:
    expected = json.loads((hidden_dir / "expected.json").read_text(encoding="utf-8"))
    return [(hidden_dir / "claims.json", e["claim_id"], e) for e in expected[:limit]]


# ---------------------------------------------------------------- metrics


def _ratio(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = max(0, math.ceil(q * len(ordered)) - 1)
    return round(ordered[k], 2)


def decision_metrics(runs: list[ClaimRun]) -> dict[str, Any]:
    """Decision, routing, citation and fraud metrics against expected labels."""
    n = len(runs)
    confusion = {e: dict.fromkeys(ROUTES, 0) for e in ROUTES}
    hits: Counter[str] = Counter()
    req_total = req_present = ev_cited = ev_exist = 0
    eligible_total = eligible_ok = 0
    invalid = 0
    mismatches = []
    tp = fp = fn = tn = 0
    fps, fns, scores = [], [], []
    for r in runs:
        d, e = r.decision, r.expected
        confusion[e["route"]][d["route"]] += 1
        checks = {
            "decision": d["decision"] == e["coverage_decision"],
            "route": d["route"] == e["route"],
            "fraud_risk": d["fraud_risk"] == e["fraud_risk"],
            "citations": set(e["required_citations"]) <= set(d["citations"]),
        }
        hits.update(k for k, ok in checks.items() if ok)
        if all(checks.values()):
            hits["all"] += 1
        else:
            mismatches.append(
                {
                    "claim_id": r.claim_id,
                    "scenario": e.get("scenario"),
                    "expected": {
                        k: e[k] for k in ("coverage_decision", "route", "fraud_risk", "required_citations")
                    },
                    "got": {k: d[k] for k in ("decision", "route", "fraud_risk", "rule_fired")},
                    "failed_checks": [k for k, ok in checks.items() if not ok],
                    "error_states": d["error_states"],
                    "explanation": d["explanation"],
                }
            )
        req_total += len(e["required_citations"])
        req_present += sum(c in d["citations"] for c in e["required_citations"])
        cited = [c for c in d["citations"] if c.startswith("ev-")]
        known = r.store.ids()
        ev_cited += len(cited)
        ev_exist += sum(c in known for c in cited)
        rep = r.citation_report
        if rep["unknown_evidence"] or rep["unknown_clauses"] or rep["malformed"]:
            invalid += 1
        if e["coverage_decision"] == "covered" and e.get("eligible_amount_eur") is not None:
            eligible_total += 1
            got = d.get("eligible_amount_eur")
            eligible_ok += got is not None and abs(got - e["eligible_amount_eur"]) < 0.005
        pos_exp, pos_got = e["route"] == "fraud_review", d["route"] == "fraud_review"
        scores.append({"claim_id": r.claim_id, "score": d["fraud_score"], "expected_positive": pos_exp})
        item = {
            "claim_id": r.claim_id,
            "scenario": e.get("scenario"),
            "score": d["fraud_score"],
            "route": d["route"],
            "signals": [s["name"] for s in d["fraud_signals"]],
        }
        if pos_exp and pos_got:
            tp += 1
        elif pos_got:
            fp += 1
            fps.append(item)
        elif pos_exp:
            fn += 1
            fns.append(item)
        else:
            tn += 1
    per_route = {}
    for route in ROUTES:
        col = sum(confusion[e][route] for e in ROUTES)
        row = sum(confusion[route].values())
        per_route[route] = {
            "precision": _ratio(confusion[route][route], col),
            "recall": _ratio(confusion[route][route], row),
            "support": row,
        }
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision and recall else 0.0
    return {
        "n": n,
        "decision_accuracy": _ratio(hits["decision"], n),
        "route_accuracy": _ratio(hits["route"], n),
        "fraud_risk_accuracy": _ratio(hits["fraud_risk"], n),
        "all_fields_match": _ratio(hits["all"], n),
        "route_confusion": confusion,
        "per_route": per_route,
        "human_review_rate": _ratio(sum(r.decision["route"] != "automatic" for r in runs), n),
        "expected_human_review_rate": _ratio(sum(r.expected["route"] != "automatic" for r in runs), n),
        "eligible_amount_exact_match": _ratio(eligible_ok, eligible_total),
        "eligible_amount_cases": eligible_total,
        "invalid_citation_rate": _ratio(invalid, n),
        "required_citation_recall": _ratio(req_present, req_total),
        "cited_evidence_exists_rate": _ratio(ev_exist, ev_cited),
        "fraud": {
            "positive_class": "route == fraud_review",
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
            "false_positives": fps,
            "false_negatives": fns,
            "scores": scores,
        },
        "mismatches": mismatches,
    }


def extraction_metrics(runs: list[ClaimRun]) -> dict[str, Any]:
    """Exact match of the extracted estimate amount/date/zone against ground truth."""
    fields = {"amount": 0, "date": 0, "zone": 0}
    n = 0
    by_layout: dict[str, Counter[str]] = defaultdict(Counter)
    misses = []
    for r in runs:
        gt = r.expected.get("ground_truth") or {}
        if gt.get("estimate_amount_eur") is None:
            continue
        n += 1
        est = extract_facts(r.store).estimate
        got = {
            "amount": est.amount,
            "date": est.issued.isoformat() if est.issued else None,
            "zone": est.zone.strip().lower() if est.zone else None,
        }
        want = {
            "amount": gt["estimate_amount_eur"],
            "date": gt["estimate_date"],
            "zone": gt["estimate_zone"].strip().lower(),
        }
        ok = {
            "amount": got["amount"] is not None and abs(got["amount"] - want["amount"]) < 0.005,
            "date": got["date"] == want["date"],
            "zone": got["zone"] == want["zone"],
        }
        layout = gt.get("estimate_layout") or "unknown"
        by_layout[layout]["n"] += 1
        for k, hit in ok.items():
            fields[k] += hit
            by_layout[layout][k] += hit
        if not all(ok.values()):
            misses.append({"claim_id": r.claim_id, "layout": layout, "expected": want, "got": got})
    return {
        "n_documents": n,
        "exact_match": {k: _ratio(v, n) for k, v in fields.items()},
        "by_layout": {
            lay: {"n": c["n"], **{k: _ratio(c[k], c["n"]) for k in fields}}
            for lay, c in sorted(by_layout.items())
        },
        "misses": misses,
    }


def ops_metrics(runs: list[ClaimRun]) -> dict[str, Any]:
    """Latency, CPU time, per-agent failures, schema errors, regenerations, vision usage."""
    totals = [r.trace["total_duration_ms"] for r in runs]
    cpu = [r.cpu_s * 1000 for r in runs]
    steps: dict[str, list[float]] = defaultdict(list)
    agent_runs: Counter[str] = Counter()
    agent_fail: Counter[str] = Counter()
    methods: Counter[str] = Counter()
    schema_errors = regenerations = forced = fallback_claims = 0
    for r in runs:
        for s in r.trace["steps"]:
            steps[s["name"]].append(s["duration_ms"])
            if s["name"] in {"evidence_store", "store_validation"} and s["status"] == "failed":
                schema_errors += 1
        for a in r.trace["agents"]:
            agent_runs[a["agent"]] += 1
            agent_fail[a["agent"]] += a["status"] == "failed"
        regenerations += r.trace["validation"]["regenerations"]
        forced += r.trace["validation"]["forced_review"]
        vision = r.trace["vision"]
        methods.update(vision["methods_used"])
        fallback_claims += vision["fallback_used"]
    return {
        "n": len(runs),
        "latency_ms": {
            "mean": round(statistics.fmean(totals), 2) if totals else 0,
            "p95": _pct(totals, 0.95),
        },
        # process_time ticks every ~15.6 ms on Windows: only the aggregate mean is meaningful.
        "cpu_ms_per_claim": {
            "mean": round(sum(cpu) / len(cpu), 2) if cpu else 0,
            "total_s": round(sum(cpu) / 1000, 3),
        },
        "per_step_ms": {
            name: {"mean": round(statistics.fmean(v), 3), "p95": _pct(v, 0.95), "n": len(v)}
            for name, v in steps.items()
        },
        "agent_failure_rate": {a: _ratio(agent_fail[a], agent_runs[a]) for a in sorted(agent_runs)},
        "schema_errors": schema_errors,
        "regenerations": regenerations,
        "forced_reviews": forced,
        "vision": {
            "image_analysis_methods": dict(methods),
            "claims_using_svg_fallback": fallback_claims,
            "vision_model_used": any(m.startswith("yolo") for m in methods),
        },
        "cost": {
            "api_cost_eur_per_claim": 0.0,
            "note": "everything runs locally (rules + optional local YOLO); cost is CPU time only",
        },
    }


def perturbation_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Pass/fail per perturbation type."""
    per_kind = {}
    for kind in KINDS:
        sub = [r for r in rows if r["kind"] == kind]
        if sub:
            per_kind[kind] = {
                "n": len(sub),
                "pass": sum(r["pass"] for r in sub),
                "usable": sum(r["usable"] for r in sub),
                "explained": sum(r["explained"] for r in sub),
            }
    return {
        "n": len(rows),
        "pass_rate": _ratio(sum(r["pass"] for r in rows), len(rows)),
        "usable_rate": _ratio(sum(r["usable"] for r in rows), len(rows)),
        "explained_rate": _ratio(sum(r["explained"] for r in rows), len(rows)),
        "per_kind": per_kind,
        "failures": [r for r in rows if not r["pass"]],
        "cases": rows,
    }


# ---------------------------------------------------------------- figures

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE_RAMP = ["#ffffff", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]


def _style(ax: Any) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def write_figures(
    hidden: dict[str, Any], scores: list[dict[str, Any]], ops: dict[str, Any], out: Path
) -> list[str]:
    """Route confusion matrix, fraud score histogram, latency per step."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    out.mkdir(parents=True, exist_ok=True)
    written = []

    cm = hidden["route_confusion"]
    data = [[cm[e][g] for g in ROUTES] for e in ROUTES]
    fig, ax = plt.subplots(figsize=(5.2, 4.2), dpi=150)
    cmap = LinearSegmentedColormap.from_list("blue", BLUE_RAMP)
    vmax = max(max(row) for row in data) or 1
    ax.imshow(data, cmap=cmap, vmin=0, vmax=vmax)
    for i, row in enumerate(data):
        for j, v in enumerate(row):
            ax.text(
                j,
                i,
                str(v),
                ha="center",
                va="center",
                fontsize=12,
                color="#ffffff" if v > vmax * 0.55 else INK,
            )
    labels = [r.replace("_", "\n") for r in ROUTES]
    ax.set_xticks(range(3), labels)
    ax.set_yticks(range(3), labels)
    ax.set_xlabel("Predicted route", color=INK2)
    ax.set_ylabel("Expected route", color=INK2)
    ax.set_title(f"Route confusion, hidden split (n={hidden['n']})", color=INK, fontsize=11, loc="left")
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "route_confusion_hidden.png")
    plt.close(fig)
    written.append("route_confusion_hidden.png")

    bins = [i / 20 for i in range(21)]
    pos = [s["score"] for s in scores if s["expected_positive"]]
    neg = [s["score"] for s in scores if not s["expected_positive"]]
    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=150)
    ax.hist(
        [neg, pos],
        bins=bins,
        stacked=True,
        color=[BLUE, ORANGE],
        edgecolor="#ffffff",
        linewidth=1.5,
        label=["expected: not fraud review", "expected: fraud review"],
    )
    for x, name in ((0.25, "0.25 medium"), (0.50, "0.50 high")):
        ax.axvline(x, color=INK2, linestyle="--", linewidth=1)
        ax.text(x + 0.01, ax.get_ylim()[1] * 0.92, name, color=INK2, fontsize=8)
    ax.set_xlim(0, 1)
    ax.set_xlabel("Fraud risk score", color=INK2)
    ax.set_ylabel("Claims", color=INK2)
    ax.set_title(
        f"Fraud score distribution, dev + hidden (n={len(scores)})", color=INK, fontsize=11, loc="left"
    )
    _style(ax)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)
    fig.tight_layout()
    fig.savefig(out / "fraud_score_histogram.png")
    plt.close(fig)
    written.append("fraud_score_histogram.png")

    steps = sorted(ops["per_step_ms"].items(), key=lambda kv: kv[1]["mean"])
    fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=150)
    names = [k for k, _ in steps]
    means = [v["mean"] for _, v in steps]
    p95 = [v["p95"] for _, v in steps]
    ax.barh(names, means, color=BLUE, height=0.6, label="mean")
    ax.scatter(p95, names, color=INK, marker="|", s=120, label="p95", zorder=3)
    ax.set_xlabel("Milliseconds per claim", color=INK2)
    ax.set_title("Latency per pipeline step (dev + hidden)", color=INK, fontsize=11, loc="left")
    _style(ax)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower right")
    fig.tight_layout()
    fig.savefig(out / "latency_per_step.png")
    plt.close(fig)
    written.append("latency_per_step.png")
    return written


# ---------------------------------------------------------------- report


def _f(v: float | None, pct: bool = True) -> str:
    if v is None:
        return "n/a"
    return f"{v * 100:.1f}%" if pct else f"{v:g}"


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


DECISION_ROWS = [
    ("Decision accuracy", "decision_accuracy"),
    ("Route accuracy", "route_accuracy"),
    ("Fraud-risk label accuracy", "fraud_risk_accuracy"),
    ("All fields match", "all_fields_match"),
    ("Human-review rate (predicted)", "human_review_rate"),
    ("Human-review rate (expected)", "expected_human_review_rate"),
    ("Eligible amount exact match", "eligible_amount_exact_match"),
    ("Invalid-citation rate (must be 0)", "invalid_citation_rate"),
    ("Required-citation recall", "required_citation_recall"),
    ("Cited evidence that exists", "cited_evidence_exists_rate"),
]


def render_markdown(m: dict[str, Any]) -> str:
    """Report-ready Markdown tables."""
    sets = m["decisions"]
    lines = [
        "# VeriClaim evaluation",
        "",
        f"Generated {m['generated_at']} · hidden split seed {m['config']['hidden_seed']} · perturbation seed "
        f"{m['config']['perturbation_seed']} · protocol: docs/eval-protocol.md",
        "",
        "The dev set (4 synthetic cases + sample claim) was used to build the rules. The hidden split was "
        "generated once from scenario templates and never used for tuning. Labels come from templates based "
        "on the same contract the rules implement (circularity risk, see the protocol).",
        "",
        "## Decisions and routing",
        "",
        _table(
            ["Metric", *sets],
            [["Claims", *(sets[s]["n"] for s in sets)]]
            + [[label, *(_f(sets[s][key]) for s in sets)] for label, key in DECISION_ROWS],
        ),
        "",
    ]
    if "hidden" in sets:
        h = sets["hidden"]
        lines += [
            "### Routes on the hidden split",
            "",
            _table(
                ["Expected \\ predicted", *ROUTES, "Recall"],
                [
                    [e, *(h["route_confusion"][e][g] for g in ROUTES), _f(h["per_route"][e]["recall"])]
                    for e in ROUTES
                ]
                + [["Precision", *(_f(h["per_route"][g]["precision"]) for g in ROUTES), ""]],
            ),
            "",
            "![Route confusion](figures/route_confusion_hidden.png)",
            "",
        ]
    lines += ["## Fraud review (positive = route `fraud_review`)", ""]
    lines.append(
        _table(
            ["Set", "Precision", "Recall", "F1", "TP", "FP", "FN", "TN"],
            [
                [
                    s,
                    _f(v["fraud"]["precision"]),
                    _f(v["fraud"]["recall"]),
                    _f(v["fraud"]["f1"]),
                    *v["fraud"]["confusion"].values(),
                ]
                for s, v in sets.items()
            ],
        )
    )
    lines += ["", "![Fraud score histogram](figures/fraud_score_histogram.png)", ""]
    fp_fn = [
        [
            s,
            kind,
            i["claim_id"],
            i["scenario"],
            f"{i['score']:.2f}",
            i["route"],
            ", ".join(i["signals"]) or "-",
        ]
        for s, v in sets.items()
        for kind, key in (("FP", "false_positives"), ("FN", "false_negatives"))
        for i in v["fraud"][key]
    ]
    lines += (
        [_table(["Set", "Type", "Claim", "Scenario", "Score", "Route", "Signals"], fp_fn), ""]
        if fp_fn
        else ["No false positives or false negatives.", ""]
    )

    ex = m["extraction"]
    lines += [
        "## Extraction (repair estimate vs ground truth)",
        "",
        _table(
            ["Layout", "Documents", "Amount", "Date", "Zone"],
            [
                [lay, v["n"], _f(v["amount"]), _f(v["date"]), _f(v["zone"])]
                for lay, v in ex["by_layout"].items()
            ]
            + [
                [
                    "**all**",
                    ex["n_documents"],
                    _f(ex["exact_match"]["amount"]),
                    _f(ex["exact_match"]["date"]),
                    _f(ex["exact_match"]["zone"]),
                ]
            ],
        ),
        "",
    ]

    p = m["perturbations"]
    if p["n"]:
        lines += [
            "## Perturbations (explains its failure and keeps a usable state)",
            "",
            _table(
                ["Perturbation", "Cases", "Pass", "Usable", "Explained"],
                [[k, v["n"], v["pass"], v["usable"], v["explained"]] for k, v in p["per_kind"].items()]
                + [["**all**", p["n"], _f(p["pass_rate"]), _f(p["usable_rate"]), _f(p["explained_rate"])]],
            ),
            "",
        ]
        if p["failures"]:
            lines += [
                _table(
                    ["Case", "Expected", "Got", "Why"],
                    [
                        [
                            f["case_id"],
                            json.dumps(f["expected"]),
                            f"{f['got']['route']} ({f['got']['rule_fired']})",
                            "; ".join(f["reasons"]),
                        ]
                        for f in p["failures"]
                    ],
                ),
                "",
            ]

    o = m["operations"]
    lines += [
        "## Operations (dev + hidden, CPU only)",
        "",
        _table(
            ["Metric", "Value"],
            [
                ["Latency per claim, mean / p95", f"{o['latency_ms']['mean']} / {o['latency_ms']['p95']} ms"],
                [
                    "CPU time per claim (total CPU / claims)",
                    f"{o['cpu_ms_per_claim']['mean']} ms "
                    f"({o['cpu_ms_per_claim']['total_s']} s for {o['n']} claims)",
                ],
                ["API cost per claim", "0 EUR (local only)"],
                ["Schema errors", o["schema_errors"]],
                ["Citation regenerations / forced reviews", f"{o['regenerations']} / {o['forced_reviews']}"],
                ["Image analysis methods", json.dumps(o["vision"]["image_analysis_methods"])],
                ["Claims using the SVG fallback", o["vision"]["claims_using_svg_fallback"]],
                ["Vision model used", o["vision"]["vision_model_used"]],
            ],
        ),
        "",
        _table(
            ["Agent", "Failure rate (dev + hidden)", "Failure rate (perturbations)"],
            [
                [a, _f(r), _f(m["operations_perturbations"]["agent_failure_rate"].get(a))]
                for a, r in o["agent_failure_rate"].items()
            ],
        ),
        "",
        _table(
            ["Step", "Mean ms", "p95 ms"],
            [
                [k, v["mean"], v["p95"]]
                for k, v in sorted(o["per_step_ms"].items(), key=lambda kv: -kv[1]["mean"])
            ],
        ),
        "",
        "![Latency per step](figures/latency_per_step.png)",
        "",
    ]

    v = m.get("vision")
    lines += ["## Vision (YOLO11s on the VehiDE test split)", ""]
    if v:
        lines += [
            _table(
                ["mAP50", "mAP50-95", "Precision", "Recall"],
                [[v["mAP50"], v["mAP50_95"], v["precision"], v["recall"]]],
            ),
            "",
            _table(
                ["Class", "AP50", "AP50-95"],
                [[c, x["ap50"], x["ap50_95"]] for c, x in v.get("per_class", {}).items()],
            ),
            "",
        ]
    else:
        lines += [
            "Not available yet (results/vision/test_metrics.json is written by training/eval_yolo.py).",
            "",
        ]

    mism = [(s, x) for s, v in sets.items() for x in v["mismatches"]]
    lines += ["## Mismatches", ""]
    if mism:
        lines.append(
            _table(
                ["Set", "Claim", "Scenario", "Failed", "Expected", "Got", "Rule"],
                [
                    [
                        s,
                        x["claim_id"],
                        x["scenario"],
                        ", ".join(x["failed_checks"]),
                        f"{x['expected']['coverage_decision']}/{x['expected']['route']}/{x['expected']['fraud_risk']}",
                        f"{x['got']['decision']}/{x['got']['route']}/{x['got']['fraud_risk']}",
                        x["got"]["rule_fired"],
                    ]
                    for s, x in mism
                ],
            )
        )
    else:
        lines.append("None.")
    lines += ["", "## Limits", "", *(f"- {x}" for x in m["limits"]), ""]
    return "\n".join(lines)


LIMITS = [
    "Hidden labels come from templates written against the same contract the rules implement, so high "
    "accuracy shows the rules are implemented as specified, not that they generalise to real claims.",
    "Images in all synthetic sets are SVG illustrations read through their embedded text (SVG fallback). "
    "This is not vision; vision quality is reported separately on VehiDE photos.",
    "Estimates are generated in a few text layouts; real PDFs and scans (OCR) are not covered.",
    "Format B has no declaration date, so the late-declaration signal is only exercised on format A.",
    "Latency is measured on one laptop CPU with warm caches; it excludes YOLO inference.",
]


def run_evaluation(
    hidden_dir: Path = HIDDEN_DIR,
    out_dir: Path = RESULTS_DIR,
    include_dev: bool = True,
    hidden_limit: int | None = None,
    perturb: bool = True,
    perturb_n_hidden: int = 10,
    perturb_dev_ids: list[str] | None = None,
    work_dir: Path | None = None,
    keep_work: bool = False,
    figures: bool = True,
) -> dict[str, Any]:
    """Run every set, write metrics.json / metrics.md / figures, return the metrics dict."""
    tmp = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="vericlaim-eval-"))
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        runs: dict[str, list[ClaimRun]] = {}
        if include_dev:
            runs["dev"] = [_run("dev", p, cid, e, tmp / "dev") for p, cid, e in _dev_items()]
        runs["hidden"] = [
            _run("hidden", p, cid, e, tmp / "hidden") for p, cid, e in _hidden_items(hidden_dir, hidden_limit)
        ]

        rows, pert_runs = [], []
        if perturb:
            cases = build_perturbations(
                tmp / "perturbations-input", hidden_dir, n_hidden=perturb_n_hidden, dev_ids=perturb_dev_ids
            )
            for case in cases:
                r = _run("perturbation", case.claims_path, case.claim_id, {}, tmp / "perturbations-output")
                pert_runs.append(r)
                valid = not (
                    r.citation_report["unknown_evidence"]
                    or r.citation_report["unknown_clauses"]
                    or r.citation_report["malformed"]
                )
                rows.append(check_case(case, r.decision if r.decision_file else None, r.trace, valid))

        clean = [r for s in runs.values() for r in s]
        decisions = {name: decision_metrics(rs) for name, rs in runs.items()}
        scores = [s for d in decisions.values() for s in d["fraud"]["scores"]]
        metrics: dict[str, Any] = {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "config": {
                "hidden_dir": hidden_dir.relative_to(REPO_ROOT).as_posix()
                if hidden_dir.is_relative_to(REPO_ROOT)
                else hidden_dir.name,
                "hidden_seed": 2026,
                "perturbation_seed": 2026,
                "hidden_limit": hidden_limit,
                "perturb_n_hidden": perturb_n_hidden if perturb else 0,
            },
            "decisions": decisions,
            "extraction": extraction_metrics(clean),
            "operations": ops_metrics(clean),
            "operations_perturbations": ops_metrics(pert_runs) if pert_runs else {"agent_failure_rate": {}},
            "perturbations": perturbation_metrics(rows),
            "vision": json.loads(VISION_METRICS.read_text(encoding="utf-8"))
            if VISION_METRICS.is_file()
            else None,
            "limits": LIMITS,
        }
        out_dir.mkdir(parents=True, exist_ok=True)
        if figures and "hidden" in decisions:
            metrics["figures"] = write_figures(
                decisions["hidden"], scores, metrics["operations"], out_dir / "figures"
            )
        (out_dir / "metrics.json").write_text(
            json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (out_dir / "metrics.md").write_text(render_markdown(metrics), encoding="utf-8")
        return metrics
    finally:
        if not keep_work and work_dir is None:
            shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="VeriClaim evaluation")
    ap.add_argument("--hidden", type=Path, default=HIDDEN_DIR)
    ap.add_argument("--out", type=Path, default=RESULTS_DIR)
    ap.add_argument("--limit", type=int, default=None, help="only the first N hidden claims")
    ap.add_argument("--no-perturb", action="store_true")
    args = ap.parse_args()
    m = run_evaluation(args.hidden, args.out, hidden_limit=args.limit, perturb=not args.no_perturb)
    print(
        f"wrote {args.out / 'metrics.md'} "
        f"(hidden all-fields match {m['decisions']['hidden']['all_fields_match']})"
    )


if __name__ == "__main__":
    main()
