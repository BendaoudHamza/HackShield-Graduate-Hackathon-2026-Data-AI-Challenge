"""S11 - Run the evaluation from scratch and write ``results/eval-*.json`` and ``results/figures/*.png``.

    python -m evaluation.run_eval all                 dev + test + perturbations (+ figures)
    python -m evaluation.run_eval dev                 results/eval-dev.json
    python -m evaluation.run_eval test                results/eval-test.json, figures
    python -m evaluation.run_eval perturbations       results/eval-perturbations.json

Options: ``--n-claims`` (claims per split, default 100), ``--n-perturbed`` (claims per perturbation kind,
default 20), ``--out`` (default ``results``), ``--workdir`` (generated datasets, default
``evaluation/generated``; regenerate-able, keep it out of Git), ``--data-dir`` (default ``data``).

Protocol (BUILD_GUIDE S11)
--------------------------
* Every run regenerates the datasets from their fixed seeds (``generate_dataset.SEEDS``): nothing is reused.
* ``dev`` is the split you may tune on. The fraud threshold with the best F1 is chosen on ``dev`` and only
  APPLIED on ``test`` (``fraud.at_dev_threshold``); ``test`` never chooses anything.
* The perturbation study runs on claims of the ``test`` split.
* The pipeline is the real one, rules-only arbiter, no network, no API key.

Gates: the exit code is 1 when a hard requirement fails (citation-valid rate below 100 %, a pipeline crash,
or a perturbation criterion not met). The JSON files are written before the exit code is decided.

The numbers quoted in the README must be copied from these files, not typed by hand.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from evaluation import generate_dataset as gen
from evaluation import metrics, perturbations
from vericlaim.orchestrator import Pipeline, RunResult
from vericlaim.schemas import FRAUD_HIGH_THRESHOLD, FRAUD_MEDIUM_THRESHOLD

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS_DIR = REPO_ROOT / "results"

LIMITS = [
    "The data is synthetic and was written by us: small and circular (the same authors wrote the generator and the rules).",
    "The fraud signal weights and thresholds are set by hand, not learned. A score is a hint for a human, never a verdict.",
    "The 'contradictory' (high) and 'single_contradiction' (medium) labels depend on those weights; the threshold choice is tuned on dev only.",
    "No real photos, real customers or real fraud prevalence were measured; the vision detector has its own evaluation (S4c).",
    "Latency is measured on one machine with no network; cost is 0 for the rules-only arbiter and unknown for the LLM arbiter.",
]


# --------------------------------------------------------------------------- #
# Running one split
# --------------------------------------------------------------------------- #


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def run_split(split: str, n_claims: int, workdir: Path, data_dir: Path, dev_threshold: float | None = None) -> tuple[dict[str, Any], list[metrics.EvalRecord], list[dict]]:
    paths = gen.generate(split, n_claims, workdir, data_dir)
    labels = gen.load_labels(paths.root)
    pipeline = Pipeline(contract_path=paths.contract, policies_path=paths.policies)

    records: list[metrics.EvalRecord] = []
    crashes: list[dict[str, str]] = []
    for label in labels:
        try:
            result: RunResult = pipeline.run(paths.claims, label["claim_id"])
        except Exception as exc:  # Pipeline.run is documented never to raise: a crash is a bug to report, not to hide
            crashes.append({"claim_id": label["claim_id"], "exception": type(exc).__name__})
            continue
        records.append(metrics.build_record(label, result))

    report: dict[str, Any] = {
        "split": split,
        "seed": gen.SEEDS[split],
        "n_claims": len(labels),
        "scenario_counts": dict(sorted(Counter(label["scenario"] for label in labels).items())),
        "dataset": _display_path(paths.root),
        "arbiter": "rules (no LLM, no network)",
        "pipeline_crashes": crashes,
        "limits": LIMITS,
        **metrics.evaluate(records, dev_threshold=dev_threshold),
        "per_claim": [_claim_row(r) for r in records],
    }
    return report, records, labels


def _claim_row(record: metrics.EvalRecord) -> dict[str, Any]:
    d = record.result.decision
    return {
        "claim_id": record.claim_id,
        "scenario": record.label["scenario"],
        "variant": record.label["variant"],
        "expected": {"decision": record.label["coverage_decision"], "route": record.label["route"], "fraud_risk": record.label["fraud_risk"]},
        "got": {"decision": d.decision, "route": d.route, "fraud_risk": record.result.store.fraud.risk_level},
        "fraud_score": d.fraud_score,
        "fraud_signals": list(d.fraud_signals),
        "eligible_amount_eur": d.eligible_amount_eur,
        "citations_valid": not record.violations,
    }  # fmt: skip


def _read_dev_threshold(results_dir: Path) -> tuple[float | None, str]:
    path = results_dir / "eval-dev.json"
    try:
        chosen = json.loads(path.read_text(encoding="utf-8"))["fraud"]["threshold_selected_on_this_split"]["threshold"]
        return float(chosen), "chosen on the dev split (results/eval-dev.json)"
    except (OSError, ValueError, KeyError, TypeError):
        return None, "no dev result found: run 'dev' first to get a dev-chosen threshold"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# Figures (drawn from the JSON reports, so they always match the numbers in the files)
# --------------------------------------------------------------------------- #


def _pyplot():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("matplotlib is required for the figures: pip install matplotlib") from exc
    return plt


def plot_fraud_histogram(report: dict[str, Any], path: Path) -> None:
    plt = _pyplot()
    hist = report["fraud"]["score_histogram"]
    edges = hist["bin_edges"]
    width = edges[1] - edges[0]
    centers = [e + width / 2 for e in edges[:-1]]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    other, expected = hist["counts"]["other"], hist["counts"]["fraud_review_expected"]
    ax.bar(centers, other, width=width * 0.92, label="other claims", color="#4c78a8")
    ax.bar(centers, expected, width=width * 0.92, bottom=other, label="fraud review expected", color="#e45756")
    ax.axvline(FRAUD_MEDIUM_THRESHOLD, color="gray", linestyle=":", label=f"medium threshold ({FRAUD_MEDIUM_THRESHOLD})")
    ax.axvline(FRAUD_HIGH_THRESHOLD, color="black", linestyle="--", label=f"high threshold ({FRAUD_HIGH_THRESHOLD})")
    tuned = report["fraud"].get("at_dev_threshold")
    if tuned:
        ax.axvline(tuned["threshold"], color="#54a24b", linestyle="-.", label=f"threshold chosen on dev ({tuned['threshold']})")
    ax.set_xlabel("fraud score (a hint for a human, not a verdict)")
    ax.set_ylabel("claims")
    ax.set_title(f"Fraud score distribution - {report['split']} split (n={report['n_claims']})")
    ax.set_xlim(0, 1)
    ax.legend(fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_route_confusion(report: dict[str, Any], path: Path) -> None:
    plt = _pyplot()
    conf = report["decisions"]["route_confusion"]
    labels, matrix = conf["labels"], conf["matrix"]
    fig, ax = plt.subplots(figsize=(5.8, 5))
    image = ax.imshow(matrix, cmap="Blues")
    ax.set_xticks(range(len(labels)), labels, rotation=20)
    ax.set_yticks(range(len(labels)), labels)
    top = max((max(row) for row in matrix), default=0) or 1
    for i, row in enumerate(matrix):
        for j, value in enumerate(row):
            ax.text(j, i, str(value), ha="center", va="center", color="white" if value > top / 2 else "black", fontsize=12)
    ax.set_xlabel("predicted route")
    ax.set_ylabel("expected route")
    accuracy = report["decisions"]["routing_accuracy"]
    ax.set_title(f"Route confusion - {report['split']} split\nrouting accuracy {accuracy if accuracy is not None else 'n/a'}")
    fig.colorbar(image, ax=ax, fraction=0.046)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_step_latency(report: dict[str, Any], path: Path) -> None:
    plt = _pyplot()
    steps = report["latency"]["steps"]
    names = [name for name in metrics.LATENCY_STEPS if name in steps]
    means = [steps[name]["mean_ms"] for name in names]
    p95s = [steps[name]["p95_ms"] for name in names]
    positions = list(range(len(names)))
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.barh([p + 0.2 for p in positions], means, height=0.38, label="mean", color="#4c78a8")
    ax.barh([p - 0.2 for p in positions], p95s, height=0.38, label="p95", color="#f58518")
    ax.set_yticks(positions, names)
    ax.invert_yaxis()
    ax.set_xscale("log")
    ax.set_xlabel("milliseconds (log scale)")
    ax.set_title(f"Latency per pipeline step - {report['split']} split (n={report['n_claims']})")
    ax.legend()
    fig.text(0.01, 0.005, "form/policy/document/image run in parallel inside 'specialists'", fontsize=7, color="gray")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def make_figures(test_report: dict[str, Any], figures_dir: Path) -> list[Path]:
    targets = [
        (plot_fraud_histogram, figures_dir / "fraud_score_hist.png"),
        (plot_route_confusion, figures_dir / "route_confusion_matrix.png"),
        (plot_step_latency, figures_dir / "step_latency.png"),
    ]
    for draw, path in targets:
        draw(test_report, path)
    return [path for _, path in targets]


# --------------------------------------------------------------------------- #
# Console summary (plain ASCII)
# --------------------------------------------------------------------------- #


def _fmt(value: Any) -> str:
    return "n/a" if value is None else (f"{value:.3f}" if isinstance(value, float) else str(value))


def print_split_summary(report: dict[str, Any]) -> None:
    d, c, f, x = report["decisions"], report["citations"], report["fraud"], report["extraction"]
    print(f"\n[{report['split']}] {report['n_claims']} claims (seed {report['seed']})")
    print(f"  decision accuracy {_fmt(d['decision_accuracy'])} | routing accuracy {_fmt(d['routing_accuracy'])} | joint {_fmt(d['joint_accuracy'])}")
    print(f"  human-review rate {_fmt(d['human_review_rate'])} (expected {_fmt(d['expected_human_review_rate'])})")
    print(f"  citation-valid rate {_fmt(c['citation_valid_rate'])} (gate: 1.000) | required-citation recall {_fmt(c['required_citation_recall'])}")
    op = f["operational"]
    print(f"  fraud (risk high): precision {_fmt(op['precision'])} recall {_fmt(op['recall'])} F1 {_fmt(op['f1'])} {op['confusion_matrix']}")
    print("  extraction exact match: " + ", ".join(f"{k} {_fmt(v['exact_match_rate'])}" for k, v in x.items() if isinstance(v, dict) and "exact_match_rate" in v))
    total = report["latency"]["steps"].get("total")
    if total:
        print(f"  latency total: mean {total['mean_ms']:.1f} ms, p95 {total['p95_ms']:.1f} ms")
    print(f"  wrong decisions by stage: {report['error_attribution']['by_stage']}")


def print_perturbation_summary(report: dict[str, Any]) -> None:
    overall = report["overall"]
    print(f"\n[perturbations] {overall['n']} perturbed claims")
    print(f"  false auto-approval rate {_fmt(overall['false_auto_approval_rate'])} (must be 0) | explicit error state {_fmt(overall['explicit_error_state_rate'])} (must be 1) | completion {_fmt(overall['completion_rate'])} (must be 1)")
    for kind, row in report["per_kind"].items():
        ok = all(row["criteria_met"].values())
        print(f"  {kind:<18} n={row['n']:<3} auto={_fmt(row['false_auto_approval_rate'])} explicit={_fmt(row['explicit_error_state_rate'])} completed={_fmt(row['completion_rate'])} {'OK' if ok else 'FAIL'}")


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evaluation.run_eval", description="VeriClaim evaluation (BUILD_GUIDE S11).")
    parser.add_argument("what", choices=["dev", "test", "perturbations", "all"])
    parser.add_argument("--n-claims", type=int, default=100, help="claims per split (default 100)")
    parser.add_argument("--n-perturbed", type=int, default=20, help="claims per perturbation kind (default 20)")
    parser.add_argument("--out", default=str(DEFAULT_RESULTS_DIR), help="results folder (default: results)")
    parser.add_argument("--workdir", default=str(gen.DEFAULT_OUT_DIR), help="where datasets are generated")
    parser.add_argument("--data-dir", default=str(gen.DEFAULT_DATA_DIR), help="organizer data folder (default: data)")
    args = parser.parse_args(argv)

    # The pipeline logs one warning per degraded input (hundreds in the perturbation study); they are counted in
    # the metrics already. Real internal errors (log.exception) stay visible.
    logging.getLogger("vericlaim").setLevel(logging.ERROR)

    out, workdir, data_dir = Path(args.out), Path(args.workdir), Path(args.data_dir)
    run_dev = args.what in ("dev", "all")
    run_test = args.what in ("test", "all")
    run_perturb = args.what in ("perturbations", "all")
    failed: list[str] = []
    written: list[Path] = []

    dev_threshold: float | None = None
    threshold_source = ""
    if run_dev:
        report, _, _ = run_split("dev", args.n_claims, workdir, data_dir)
        _write_json(out / "eval-dev.json", report)
        written.append(out / "eval-dev.json")
        print_split_summary(report)
        dev_threshold = report["fraud"]["threshold_selected_on_this_split"]["threshold"]
        threshold_source = "chosen on the dev split"
        failed += _split_gates(report)

    if run_test:
        if dev_threshold is None:
            dev_threshold, threshold_source = _read_dev_threshold(out)
        report, _, _ = run_split("test", args.n_claims, workdir, data_dir, dev_threshold)
        report["fraud"]["dev_threshold_source"] = threshold_source
        _write_json(out / "eval-test.json", report)
        written.append(out / "eval-test.json")
        print_split_summary(report)
        written += make_figures(report, out / "figures")
        failed += _split_gates(report)

    if run_perturb:
        paths = gen.generate("test", args.n_claims, workdir, data_dir)  # held-out split, regenerated from its seed
        study = perturbations.run_study(paths.root, gen.load_labels(paths.root), args.n_perturbed, workdir / "perturbed")
        study["dataset"] = _display_path(paths.root)
        _write_json(out / "eval-perturbations.json", study)
        written.append(out / "eval-perturbations.json")
        print_perturbation_summary(study)
        if not study["overall"]["all_criteria_met"]:
            failed.append("perturbation criteria not met (see failures in eval-perturbations.json)")

    print("\nwritten:")
    for path in written:
        print(f"  {_display_path(path)}")
    if failed:
        print("\nGATE FAILED:", file=sys.stderr)
        for reason in failed:
            print(f"  - {reason}", file=sys.stderr)
        return 1
    return 0


def _split_gates(report: dict[str, Any]) -> list[str]:
    problems = []
    if not report["citations"]["gate_100_percent"]:
        problems.append(f"{report['split']}: citation-valid rate is {report['citations']['citation_valid_rate']}, must be 1.0")
    if report["pipeline_crashes"]:
        problems.append(f"{report['split']}: {len(report['pipeline_crashes'])} pipeline crash(es)")
    return problems


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())