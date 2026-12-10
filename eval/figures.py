"""Figures for the report, drawn from <run>/metrics.json (written by eval/run_eval.py).

    python -m eval.figures results/eval/dev

Needs matplotlib (pip install matplotlib). Writes PNG files next to metrics.json in <run>/figures/.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROUTES = ["automatic", "human_review", "fraud_review"]


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def routing_matrix(plt, m: dict, out: Path) -> None:
    matrix = m["routing"]["matrix"]
    grid = [[matrix[t][p] for p in ROUTES] for t in ROUTES]
    fig, ax = plt.subplots(figsize=(5, 4))
    im = ax.imshow(grid, cmap="Greys")
    ax.set_xticks(range(3), ROUTES, rotation=20)
    ax.set_yticks(range(3), ROUTES)
    ax.set_xlabel("predicted route")
    ax.set_ylabel("expected route")
    for i in range(3):
        for j in range(3):
            colour = "white" if grid[i][j] > max(max(r) for r in grid) / 2 else "black"
            ax.text(j, i, grid[i][j], ha="center", va="center", color=colour)
    fig.colorbar(im, ax=ax, fraction=0.046)
    ax.set_title("Routing confusion matrix")
    fig.tight_layout()
    fig.savefig(out / "routing_confusion.png", dpi=150)
    plt.close(fig)


def fraud_threshold(plt, m: dict, out: Path) -> None:
    curve = m["fraud"]["threshold_curve"]
    thresholds = [c["threshold"] for c in curve]
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.plot(thresholds, [c["precision"] or 0 for c in curve], marker="o", color="black", label="precision")
    ax.plot(thresholds, [c["recall"] or 0 for c in curve], marker="s", color="grey", label="recall")
    ax.set_xlabel("fraud score threshold")
    ax.set_ylabel("value")
    ax.set_ylim(-0.02, 1.02)
    ax.legend()
    ax.set_title("Fraud review threshold curve")
    fig.tight_layout()
    fig.savefig(out / "fraud_threshold.png", dpi=150)
    plt.close(fig)


def fraud_histogram(plt, m: dict, out: Path) -> None:
    hist = m["fraud"]["score_histogram"]
    bins = [f"{i / 10:.1f}" for i in range(10)]
    xs = range(10)
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar([x - 0.2 for x in xs], hist["not_fraud"], width=0.4, color="grey", label="not fraud scenario")
    ax.bar([x + 0.2 for x in xs], hist["fraud"], width=0.4, color="black", label="fraud scenario")
    ax.set_xticks(list(xs), bins)
    ax.set_xlabel("fraud score (bucket start)")
    ax.set_ylabel("cases")
    ax.legend()
    ax.set_title("Fraud score distribution")
    fig.tight_layout()
    fig.savefig(out / "fraud_score_histogram.png", dpi=150)
    plt.close(fig)


def stage_latency(plt, m: dict, out: Path) -> None:
    stages = m["stages"]
    names = list(stages)
    means = [stages[n]["mean_ms"] for n in names]
    p95 = [stages[n]["p95_ms"] or 0 for n in names]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(names, means, color="grey", label="mean")
    ax.barh(names, p95, height=0.3, color="black", label="p95")
    ax.set_xlabel("milliseconds")
    ax.legend()
    ax.set_title("Latency per stage")
    fig.tight_layout()
    fig.savefig(out / "stage_latency.png", dpi=150)
    plt.close(fig)


def perturbation_table(plt, m: dict, out: Path) -> None:
    rows = [(k, v) for k, v in m["by_perturbation"].items() if k != "-"]
    names = [k for k, _ in rows]
    acc = [v["decision_accuracy"] or 0 for _, v in rows]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(names, acc, color="black")
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("decision accuracy")
    ax.set_title("Accuracy per perturbation")
    fig.tight_layout()
    fig.savefig(out / "perturbation_accuracy.png", dpi=150)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Draw report figures from metrics.json.")
    ap.add_argument("run", type=Path, help="run folder containing metrics.json")
    args = ap.parse_args(argv)
    m = json.loads((args.run / "metrics.json").read_text(encoding="utf-8"))
    out = args.run / "figures"
    out.mkdir(exist_ok=True)
    plt = _plt()
    routing_matrix(plt, m, out)
    fraud_threshold(plt, m, out)
    fraud_histogram(plt, m, out)
    stage_latency(plt, m, out)
    perturbation_table(plt, m, out)
    print(f"figures written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
