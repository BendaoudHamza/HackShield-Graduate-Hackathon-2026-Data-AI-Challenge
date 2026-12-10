"""Run the pipeline over the dev, hidden (v1 and v2) and perturbation sets and compute every metric.

Two-round protocol (docs/eval-protocol.md): v1 was the first hidden split; its results with the old
extractor are frozen in results/eval_v1/. The extractor was then changed after seeing v1, so v1 is no
longer independent. v2 was generated before that change and is the number to report. metrics.md shows
all three side by side.

Outputs: results/metrics.json, results/metrics.md and results/figures/*.png.
Also exposed as `python -m vericlaim evaluate`.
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

from eval.generate_hidden import NEW_V2_FAMILIES, VERSIONS
from eval.perturb import EVAL_PROCESSING_DATE, KINDS, build_perturbations, check_case
from vericlaim.config import RESULTS_DIR, SAMPLE_CLAIM, SYNTHETIC_CLAIMS, SYNTHETIC_EXPECTED
from vericlaim.contract import load_contract
from vericlaim.facts import FRAUD_HIGH, FRAUD_MEDIUM, extract_facts
from vericlaim.models import EvidenceStore
from vericlaim.orchestrator import run_claim
from vericlaim.traceability import check_support
from vericlaim.validator import check_citations

REPO_ROOT = Path(__file__).resolve().parents[1]
HIDDEN_DIR = VERSIONS["v1"]["out"]
HIDDEN_V2_DIR = VERSIONS["v2"]["out"]
DEFAULT_HIDDEN_SETS = {"hidden_v1": HIDDEN_DIR, "hidden_v2": HIDDEN_V2_DIR}
PRIMARY_SET = "hidden_v2"  # the independent split: figures and headline numbers use it
BASELINE_V1 = RESULTS_DIR / "eval_v1" / "metrics.json"
SET_NOTES = {
    "dev": "built the rules",
    "hidden_v1": "round 1; the extractor was changed after seeing it: NOT independent",
    "hidden_v2": "round 2; generated before the extractor change: the independent number",
}
ROUND1_LAYOUTS = {"fr", "en", "fr_alt"}
VISION_METRICS = RESULTS_DIR / "vision" / "test_metrics.json"
VISION_IMAGE_LEVEL = RESULTS_DIR / "vision" / "image_level_metrics.json"
VISION_LATENCY = RESULTS_DIR / "vision" / "latency_cpu.json"
VISION_COMPARISON = RESULTS_DIR / "vision" / "model_comparison.json"
LLM_WRITER_METRICS = RESULTS_DIR / "llm_writer_metrics.json"  # written by eval/llm_writer_eval.py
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
    # The optional LLM writer never runs here (llm=False): it has its own measurement script.
    res = run_claim(
        claims_path, claim_id=claim_id, out_root=out, processing_date=EVAL_PROCESSING_DATE, llm=False
    )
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
    support_ok = 0
    support_failures = []
    for r in runs:
        d, e = r.decision, r.expected
        sc = check_support(d, r.store)
        support_ok += sc.supported
        if not sc.supported:
            support_failures.append(
                {
                    "claim_id": r.claim_id,
                    "rule": sc.rule,
                    "unsupported_citations": sc.unsupported_citations,
                    "missing_required": sc.missing_required,
                }
            )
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
        "citation_support_rate": _ratio(support_ok, n),
        "citation_support_failures": support_failures,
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
    hidden: dict[str, Any],
    scores: list[dict[str, Any]],
    ops: dict[str, Any],
    out: Path,
    set_label: str = "hidden v2",
    scores_label: str = "dev + hidden v1 + v2",
    confusion_name: str = "route_confusion_hidden_v2.png",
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
    ax.set_title(f"Route confusion, {set_label} (n={hidden['n']})", color=INK, fontsize=11, loc="left")
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(out / confusion_name)
    plt.close(fig)
    written.append(confusion_name)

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
    for x, name in ((FRAUD_MEDIUM, f"{FRAUD_MEDIUM:.2f} medium"), (FRAUD_HIGH, f"{FRAUD_HIGH:.2f} high")):
        ax.axvline(x, color=INK2, linestyle="--", linewidth=1)
        ax.text(x + 0.01, ax.get_ylim()[1] * 0.92, name, color=INK2, fontsize=8)
    ax.set_xlim(0, 1)
    ax.set_xlabel("Fraud risk score", color=INK2)
    ax.set_ylabel("Claims", color=INK2)
    ax.set_title(
        f"Fraud score distribution, {scores_label} (n={len(scores)})", color=INK, fontsize=11, loc="left"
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
    ax.set_title(f"Latency per pipeline step ({scores_label})", color=INK, fontsize=11, loc="left")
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
    ("Citations supporting the conclusion", "citation_support_rate"),
]


def _count(rate: float | None, n: int) -> str:
    return "n/a" if rate is None else f"{_f(rate)} ({round(rate * n)}/{n})"


def _label(name: str) -> str:
    return name.replace("hidden_", "hidden ")


def _before_after(m: dict[str, Any]) -> list[str]:
    base, sets, ex = m.get("baseline_v1"), m["decisions"], m["extraction"]
    if not base or "hidden_v1" not in sets or "hidden_v2" not in sets:
        return []
    cols = [
        ("v1, old extractor", base["decisions"], base["extraction"]),
        ("v1, new extractor", sets["hidden_v1"], ex["hidden_v1"]),
        ("v2, new extractor", sets["hidden_v2"], ex["hidden_v2"]),
    ]
    rows: list[list[Any]] = [["Claims", *(d["n"] for _, d, _ in cols)]]
    rows.append(
        ["**All fields match**", *(f"**{_count(d['all_fields_match'], d['n'])}**" for _, d, _ in cols)]
    )
    for label, key in DECISION_ROWS[:3] + DECISION_ROWS[6:9]:
        rows.append([label, *(_f(d[key]) for _, d, _ in cols)])
    rows.append(["Fraud-review F1", *(_f(d["fraud"]["f1"]) for _, d, _ in cols)])
    for field in ("amount", "date", "zone"):
        rows.append(
            [f"Estimate {field} extracted exactly", *(_f(e["exact_match"][field]) for _, _, e in cols)]
        )
    return [
        "## Before / after the extractor change (two-round protocol)",
        "",
        _table(["Metric", *(c for c, _, _ in cols)], rows),
        "",
        f"- **v1, old extractor**: the original honest number, frozen in `{base['source']}` "
        f"({base['generated_at']}). Extraction recomputed on the v1 documents only from its miss list.",
        "- **v1, new extractor**: *not independent*. The extractor was changed after seeing the three v1 "
        "failures, so this column is partly tuned on.",
        "- **v2, new extractor**: **the independent number to report.** v2 (seed 2027) was generated and "
        "committed before the extractor change, and nothing was tuned on it.",
        "",
    ]


def render_markdown(m: dict[str, Any]) -> str:
    """Report-ready Markdown tables."""
    sets = m["decisions"]
    seeds = ", ".join(
        f"{_label(k)} seed {v['seed']}"
        for k, v in m["config"]["hidden_sets"].items()
        if v["seed"] is not None
    )
    lines = [
        "# VeriClaim evaluation",
        "",
        f"Generated {m['generated_at']} · {seeds} · perturbation seed "
        f"{m['config']['perturbation_seed']} · protocol: docs/eval-protocol.md",
        "",
        "The dev set (4 synthetic cases + sample claim) was used to build the rules. Hidden splits are "
        "generated from scenario templates; labels come from templates based on the same contract the "
        "rules implement (circularity risk, see the protocol).",
        "",
        *_before_after(m),
        "## Decisions and routing",
        "",
        _table(
            ["Metric", *(_label(s) for s in sets)],
            [["Role", *(SET_NOTES.get(s, "") for s in sets)], ["Claims", *(sets[s]["n"] for s in sets)]]
            + [[label, *(_f(sets[s][key]) for s in sets)] for label, key in DECISION_ROWS],
        ),
        "",
    ]
    primary = m.get("primary_set")
    if primary in sets:
        h = sets[primary]
        lines += [
            f"### Routes on {_label(primary)}",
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
            f"![Route confusion](figures/route_confusion_{primary}.png)",
            "",
        ]
    lines += [
        "## Citations supporting the conclusion",
        "",
        "For every rule R1-R7, `vericlaim/traceability.py` defines the evidence the conclusion depends "
        "on (e.g. R7 covered: policy period, coverage, incident date and type, estimate amount, deductible "
        "and a damaged image; R5/R6: the evidence IDs of each fraud signal and consistency issue; R2: "
        "incident type and policy coverage; R4: the evidence showing what is present, plus C-03). A "
        "decision passes when (a) every cited `ev-*` is in that supporting set and (b) all required "
        "evidence and the rule's clauses are cited. Metric only: no decision is changed by it.",
        "",
        _table(
            ["Set", "Decisions", "Supported", "Rate"],
            [
                [
                    _label(s),
                    v["n"],
                    v["n"] - len(v["citation_support_failures"]),
                    _f(v["citation_support_rate"]),
                ]
                for s, v in sets.items()
            ]
            + (
                [
                    [
                        "perturbations",
                        m["perturbation_citation_support"]["n"],
                        m["perturbation_citation_support"]["n"]
                        - len(m["perturbation_citation_support"]["failures"]),
                        _f(m["perturbation_citation_support"]["rate"]),
                    ]
                ]
                if m.get("perturbation_citation_support", {}).get("n")
                else []
            ),
        ),
        "",
    ]
    support_fail = [(s, x) for s, v in sets.items() for x in v["citation_support_failures"]] + [
        ("perturbations", x) for x in m.get("perturbation_citation_support", {}).get("failures", [])
    ]
    lines += (
        [
            _table(
                ["Set", "Claim", "Rule", "Unsupported citations", "Missing required"],
                [
                    [
                        _label(s),
                        x["claim_id"],
                        x["rule"],
                        ", ".join(x["unsupported_citations"]) or "-",
                        ", ".join(x["missing_required"]) or "-",
                    ]
                    for s, x in support_fail
                ],
            ),
            "",
        ]
        if support_fail
        else ["Every decision passes both checks.", ""]
    )
    lines += ["## Fraud review (positive = route `fraud_review`)", ""]
    lines.append(
        _table(
            ["Set", "Precision", "Recall", "F1", "TP", "FP", "FN", "TN"],
            [
                [
                    _label(s),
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
            _label(s),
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
            ["Set", "Documents", "Amount", "Date", "Zone"],
            [
                [
                    _label(s),
                    e["n_documents"],
                    _f(e["exact_match"]["amount"]),
                    _f(e["exact_match"]["date"]),
                    _f(e["exact_match"]["zone"]),
                ]
                for s, e in ex.items()
            ],
        ),
        "",
    ]
    for s, e in ex.items():
        if not s.startswith("hidden"):
            continue
        lines += [
            f"### {_label(s)} extraction per layout family",
            "",
            _table(
                ["Layout", "Status", "Documents", "Amount", "Date", "Zone"],
                [
                    [lay, layout_status(lay), v["n"], _f(v["amount"]), _f(v["date"]), _f(v["zone"])]
                    for lay, v in e["by_layout"].items()
                ],
            ),
            "",
        ]
        if e["misses"]:
            lines += [
                _table(
                    ["Claim", "Layout", "Field", "Expected", "Got"],
                    [
                        [x["claim_id"], x["layout"], f, x["expected"][f], x["got"][f]]
                        for x in e["misses"]
                        for f in ("amount", "date", "zone")
                        if not _field_ok(f, x["got"][f], x["expected"][f])
                    ],
                ),
                "",
            ]

    p = m["perturbations"]
    if p["n"]:
        lines += [
            "## Perturbations (explains its failure and keeps a usable state)",
            "",
            f"Bases: {m['config']['perturbation_bases']}.",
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
    scope = " + ".join(_label(s) for s in sets)
    lines += [
        f"## Operations ({scope}, CPU only)",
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
            ["Agent", "Failure rate (clean sets)", "Failure rate (perturbations)"],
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

    lines += _vision_section(m)
    lines += _writer_section(m.get("llm_writer"))

    mism = [(s, x) for s, v in sets.items() for x in v["mismatches"]]
    lines += ["## Mismatches", ""]
    if mism:
        lines.append(
            _table(
                ["Set", "Claim", "Scenario", "Failed", "Expected", "Got", "Rule"],
                [
                    [
                        _label(s),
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


def _writer_section(w: dict[str, Any] | None) -> list[str]:
    """Explanation writer (optional LLM): read from results/llm_writer_metrics.json, never re-run here."""
    lines = ["## Explanation writer (optional LLM)", ""]
    if not w:
        return [*lines, "Not measured (run `python -m eval.llm_writer_eval` with Ollama running).", ""]
    o = w["overall"]
    lines += [
        f"A local LLM ({w['model']}, Ollama, `num_gpu={w['num_gpu']}`, processor reported by `ollama ps`: "
        f"{w['processor']}) rewrites the **final** decision into a short explanation and a draft letter. "
        "It never changes the decision: `decision.explanation` stays the template, and the LLM text goes to "
        "the optional `explanation_natural` / `letter_natural` fields only after the validator accepts it "
        "(citation IDs, required clauses, numbers and dates present in the input, forbidden wording, DRAFT "
        "marking; at most 2 regenerations, then the template). Measured on the 4 dev cases and "
        f"{w['sets']['hidden_v2']} hidden-v2 claims (seed {w['sets']['hidden_v2_seed']}), outside "
        "`evaluate`; nothing in the decision metrics above depends on it.",
        "",
        _table(
            ["Metric", "Value"],
            [
                ["Claims", o["n"]],
                ["Accepted on the first try", _f(o["accepted_first_try"])],
                ["Accepted after regeneration", _f(o["accepted_after_regeneration"])],
                ["Regenerated at least once", _f(o["regenerated"])],
                ["Fell back to the template", _f(o["fallback"])],
                ["Backend failures (timeout, unreachable)", o["backend_failures"]],
                ["Mean attempts per claim", f"{o['mean_attempts']:.2f}"],
                [
                    "Writer latency per claim, mean / p95",
                    f"{o['latency_ms']['mean'] / 1000:.1f} s / {o['latency_ms']['p95'] / 1000:.1f} s",
                ],
                ["Latency per attempt (CPU)", f"{o['latency_per_attempt_ms'] / 1000:.1f} s"],
            ],
        ),
        "",
        "Rejection reasons (all attempts): "
        + (", ".join(f"`{k}` {v}" for k, v in o["rejection_reasons"].items()) or "none")
        + ".",
        "",
    ]
    return lines


def _vision_section(m: dict[str, Any]) -> list[str]:
    v, il, lat = m.get("vision"), m.get("vision_image_level"), m.get("vision_latency")
    lines = ["## Vision (YOLO11s fine-tuned on VehiDE, test split)", ""]
    if not v:
        return [
            *lines,
            "Not available (results/vision/test_metrics.json is written by training/eval_yolo.py).",
            "",
        ]
    lines += [
        "### Box level (strict benchmark)",
        "",
        _table(
            ["Split", "imgsz", "mAP50", "mAP50-95", "Precision", "Recall"],
            [
                [
                    v.get("split", "-"),
                    v.get("imgsz", "-"),
                    v["mAP50"],
                    v["mAP50_95"],
                    v["precision"],
                    v["recall"],
                ]
            ],
        ),
        "",
        _table(
            ["Class", "Precision", "Recall", "AP50", "AP50-95"],
            [
                [c, x.get("precision", "-"), x.get("recall", "-"), x["ap50"], x["ap50_95"]]
                for c, x in v.get("per_class", {}).items()
            ],
        ),
        "",
    ]
    if il:
        dp = il["damage_present"]
        lines += [
            "### Image level (how the pipeline uses the detector)",
            "",
            f"The pipeline asks whether a photo shows damage and of which kinds, not where each box is, so "
            f"these per-image numbers match its use; mAP50 above is the strict box-level benchmark. "
            f"Threshold "
            f"{il['confidence_threshold']}. {il['images_with_ground_truth_damage']} of {il['n_images']} test "
            f"images have labelled damage, so 'damage present' precision says little about false alarms on "
            f"undamaged cars.",
            "",
            _table(
                ["Damage present", "Precision", "Recall", "F1", "TP", "FP", "FN", "TN"],
                [
                    [
                        "any detection vs any ground-truth box",
                        _f(dp["precision"]),
                        _f(dp["recall"]),
                        _f(dp["f1"]),
                        dp["tp"],
                        dp["fp"],
                        dp["fn"],
                        dp["tn"],
                    ]
                ],
            ),
            "",
            _table(
                ["Class present in image", "Images with class", "Precision", "Recall", "F1"],
                [
                    [c, x["images_with_class"], _f(x["precision"]), _f(x["recall"]), _f(x["f1"])]
                    for c, x in il["per_class_presence"].items()
                ],
            ),
            "",
        ]
    lines += _comparison_section(m.get("vision_comparison"))
    if lat:
        lines += [
            "### CPU inference latency (separate benchmark, shipped model)",
            "",
            _table(
                ["Device", "Images (warm)", "Mean ms", "p95 ms", "Torch threads"],
                [[lat["device"], lat["n_images"], lat["mean_ms"], lat["p95_ms"], lat["torch_threads"]]],
            ),
            "",
            lat.get("note", ""),
            "",
        ]
    return lines


def _secs(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _comparison_section(c: dict[str, Any] | None) -> list[str]:
    """Three detectors on the same test split, with CPU latency (results/vision/model_comparison.json)."""
    models = [x for x in (c or {}).get("models", []) if x.get("test")]
    if not models:
        return []
    classes = list(models[0]["test"].get("per_class_mAP50", {}))
    lines = [
        "### Detector comparison (test split)",
        "",
        f"{c.get('test_split', '')}. CPU latency: {c.get('latency_protocol', '')}",
        "",
        _table(
            [
                "Model",
                "mAP50",
                "mAP50-95",
                "Precision",
                "Recall",
                "CPU mean s",
                "CPU p95 s",
                "GPU ms",
                "Size MB",
                "Shipped",
            ],
            [
                [
                    x["label"],
                    round(x["test"]["mAP50"], 3),
                    round(x["test"]["mAP50_95"], 3),
                    round(x["test"]["precision"], 3),
                    round(x["test"]["recall"], 3),
                    _secs(x.get("latency", {}).get("cpu_mean_s")),
                    _secs(x.get("latency", {}).get("cpu_p95_s")),
                    x.get("latency", {}).get("gpu_ms", "-"),
                    x.get("latency", {}).get("size_mb", "-"),
                    "yes" if x.get("shipped") else "no",
                ]
                for x in models
            ],
        ),
        "",
        _table(
            ["Class (mAP50)", *(x["label"] for x in models)],
            [[cls, *(round(x["test"]["per_class_mAP50"][cls], 3) for x in models)] for cls in classes],
        ),
        "",
    ]
    if c.get("decision"):
        lines += [f"**Decision:** {c['decision']}", ""]
    if c.get("finding"):
        lines += [f"**Finding:** {c['finding']}", ""]
    return lines


LIMITS = [
    "Hidden labels come from templates written against the same contract the rules implement, so high "
    "accuracy shows the rules are implemented as specified, not that they generalise to real claims.",
    "The v2 estimate layouts and the new extractor were written by the same person, so v2 is independent "
    "of the tuning but not of the author's idea of what an estimate looks like.",
    "Estimate zone extraction (unchanged in round 2) fails on every v2 document in the new layout "
    "families (table, en_garage, fr_letter) and on the unusual layout: it only reads a 'Zone:' / "
    "'Damaged area:' label line. Decisions are unaffected on v2 because the zone only feeds the "
    "estimate-relevance check (body vs mechanical), and mechanical failures are excluded under C-02 "
    "anyway. A real gap remains: a body-work estimate on a non-body incident in one of these layouts would "
    "not be flagged as not applicable. Reported, not fixed (no tuning on v2).",
    "Images in all synthetic sets are SVG illustrations read through their embedded text (SVG fallback). "
    "This is not vision; vision quality is reported separately on VehiDE photos.",
    "Estimates are generated in a few text layouts; real PDFs and scans (OCR) are not covered.",
    "Format B has no declaration date, so the late-declaration signal is only exercised on format A.",
    "Pipeline latency is measured on one laptop CPU with warm caches on SVG claims, so it excludes YOLO "
    "inference; YOLO CPU latency per photo is reported in the Vision section.",
]


def layout_status(layout: str) -> str:
    """How much the extractor author had seen of a layout family before the v2 run."""
    if layout in ROUND1_LAYOUTS:
        return "round 1 (dev / v1)"
    if layout == "unusual":
        return "v1 failure, tuned on"
    if layout in NEW_V2_FAMILIES:
        return "new in v2"
    return "-"


def _field_ok(field: str, got: Any, want: Any) -> bool:
    if field == "amount":
        return got is not None and abs(got - want) < 0.005
    return got == want


def load_baseline(path: Path = BASELINE_V1, hidden_dir: Path = HIDDEN_DIR) -> dict[str, Any] | None:
    """The frozen round-1 numbers (v1 with the old extractor) from results/eval_v1/metrics.json.

    Round 1 published extraction over dev + hidden combined; the v1-only figures are recomputed from its
    miss list and the frozen v1 labels, so nothing is re-run with the old code.
    """
    if not path.is_file() or not (hidden_dir / "expected.json").is_file():
        return None
    b = json.loads(path.read_text(encoding="utf-8"))
    dec = b.get("decisions", {}).get("hidden")
    if not dec:
        return None
    labels = json.loads((hidden_dir / "expected.json").read_text(encoding="utf-8"))
    ids = {
        e["claim_id"] for e in labels if (e.get("ground_truth") or {}).get("estimate_amount_eur") is not None
    }
    misses = [x for x in b["extraction"]["misses"] if x["claim_id"] in ids]
    exact = {
        f: _ratio(len(ids) - sum(not _field_ok(f, x["got"][f], x["expected"][f]) for x in misses), len(ids))
        for f in ("amount", "date", "zone")
    }
    keys = ["n", *(k for _, k in DECISION_ROWS)]
    return {
        "source": path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else path.name,
        "generated_at": b["generated_at"],
        "decisions": {
            **{k: dec.get(k) for k in keys},
            "fraud": {k: dec["fraud"][k] for k in ("precision", "recall", "f1", "confusion")},
            "mismatches": [x["claim_id"] for x in dec["mismatches"]],
        },
        "extraction": {"n_documents": len(ids), "exact_match": exact},
    }


def _support_summary(runs: list[ClaimRun]) -> dict[str, Any]:
    checks = [check_support(r.decision, r.store) for r in runs]
    return {
        "n": len(checks),
        "rate": _ratio(sum(c.supported for c in checks), len(checks)),
        "failures": [
            {
                "claim_id": c.claim_id,
                "rule": c.rule,
                "unsupported_citations": c.unsupported_citations,
                "missing_required": c.missing_required,
            }
            for c in checks
            if not c.supported
        ],
    }


def _load_json(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def set_name_for(path: Path) -> str:
    """hidden_v1 / hidden_v2 for the frozen splits, hidden_<folder> otherwise."""
    for name, d in DEFAULT_HIDDEN_SETS.items():
        if Path(path).resolve() == d.resolve():
            return name
    return f"hidden_{Path(path).name}"


def _seed_for(path: Path) -> int | None:
    return next((v["seed"] for v in VERSIONS.values() if Path(path).resolve() == v["out"].resolve()), None)


def _rel(path: Path) -> str:
    path = Path(path).resolve()
    return path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else path.name


def run_evaluation(
    hidden_sets: dict[str, Path] | None = None,
    out_dir: Path = RESULTS_DIR,
    include_dev: bool = True,
    hidden_limit: int | None = None,
    perturb: bool = True,
    perturb_n_hidden: int = 10,
    perturb_dev_ids: list[str] | None = None,
    perturb_hidden_dir: Path = HIDDEN_DIR,
    work_dir: Path | None = None,
    keep_work: bool = False,
    figures: bool = True,
    baseline: Path | None = BASELINE_V1,
) -> dict[str, Any]:
    """Run every set, write metrics.json / metrics.md / figures, return the metrics dict.

    `hidden_sets` maps a set name to a hidden split folder (default: hidden_v1 and hidden_v2).
    Perturbations stay on round-1 bases (4 dev + 10 seeded v1 claims) so they compare like for like.
    """
    hidden_sets = dict(DEFAULT_HIDDEN_SETS if hidden_sets is None else hidden_sets)
    tmp = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="vericlaim-eval-"))
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        runs: dict[str, list[ClaimRun]] = {}
        if include_dev:
            runs["dev"] = [_run("dev", p, cid, e, tmp / "dev") for p, cid, e in _dev_items()]
        for name, folder in hidden_sets.items():
            runs[name] = [
                _run(name, p, cid, e, tmp / name) for p, cid, e in _hidden_items(Path(folder), hidden_limit)
            ]

        rows, pert_runs = [], []
        if perturb:
            cases = build_perturbations(
                tmp / "perturbations-input",
                perturb_hidden_dir,
                n_hidden=perturb_n_hidden,
                dev_ids=perturb_dev_ids,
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
        hidden_names = [n for n in runs if n != "dev"]
        primary = PRIMARY_SET if PRIMARY_SET in runs else (hidden_names[-1] if hidden_names else None)
        n_dev_bases = len(perturb_dev_ids) if perturb_dev_ids is not None else 4
        metrics: dict[str, Any] = {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "config": {
                "hidden_sets": {n: {"dir": _rel(d), "seed": _seed_for(d)} for n, d in hidden_sets.items()},
                "perturbation_seed": 2026,
                "perturbation_bases": f"{n_dev_bases} dev + {perturb_n_hidden if perturb else 0} "
                f"seeded claims from {_rel(perturb_hidden_dir)}",
                "hidden_limit": hidden_limit,
                "perturb_n_hidden": perturb_n_hidden if perturb else 0,
            },
            "primary_set": primary,
            "baseline_v1": load_baseline(baseline) if baseline else None,
            "decisions": decisions,
            "extraction": {name: extraction_metrics(rs) for name, rs in runs.items()},
            "operations": ops_metrics(clean),
            "operations_perturbations": ops_metrics(pert_runs) if pert_runs else {"agent_failure_rate": {}},
            "perturbations": perturbation_metrics(rows),
            "perturbation_citation_support": _support_summary(pert_runs),
            "vision": _load_json(VISION_METRICS),
            "vision_image_level": _load_json(VISION_IMAGE_LEVEL),
            "vision_latency": _load_json(VISION_LATENCY),
            "vision_comparison": _load_json(VISION_COMPARISON),
            "llm_writer": _load_json(LLM_WRITER_METRICS),
            "limits": LIMITS,
        }
        out_dir.mkdir(parents=True, exist_ok=True)
        if figures and primary:
            metrics["figures"] = write_figures(
                decisions[primary],
                scores,
                metrics["operations"],
                out_dir / "figures",
                set_label=_label(primary),
                scores_label=" + ".join(_label(n) for n in runs),
                confusion_name=f"route_confusion_{primary}.png",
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
    """Command-line entry point (same as `python -m vericlaim evaluate`)."""
    import argparse

    ap = argparse.ArgumentParser(description="VeriClaim evaluation")
    ap.add_argument(
        "--hidden", type=Path, nargs="*", default=None, help="hidden split folders (default v1+v2)"
    )
    ap.add_argument("--out", type=Path, default=RESULTS_DIR)
    ap.add_argument("--limit", type=int, default=None, help="only the first N claims of each hidden split")
    ap.add_argument("--no-perturb", action="store_true")
    args = ap.parse_args()
    sets = {set_name_for(p): p for p in args.hidden} if args.hidden else None
    m = run_evaluation(sets, args.out, hidden_limit=args.limit, perturb=not args.no_perturb)
    for name, d in m["decisions"].items():
        print(f"{name:10s} all-fields match {d['all_fields_match']}")
    print(f"wrote {args.out / 'metrics.md'}")


if __name__ == "__main__":
    main()
