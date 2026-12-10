"""Render evaluation metrics as standalone, offline report graphics."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter
import numpy as np

from vericlaim.fraud import THRESHOLD_HIGH


_SLATE = "#102c41"
_TEAL = "#127872"
_ORANGE = "#c2410c"
_MUTED = "#475c69"
_GRID = "#dbe5e9"
_STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "text.color": _SLATE,
    "axes.labelcolor": _MUTED,
    "axes.titleweight": "bold",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.spines.left": False,
    "axes.spines.bottom": False,
    "axes.axisbelow": True,
    "xtick.color": _MUTED,
    "ytick.color": _MUTED,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "grid.color": _GRID,
    "legend.frameon": False,
}


def _confusion_matrix(metrics: dict) -> Figure:
    panels = [
        ("Development", metrics["splits"]["dev"]),
        ("Frozen Held-Out", metrics["splits"]["heldout"]),
    ]
    largest = max(count for _, split in panels for row in split["confusion_matrix"]["matrix"] for count in row)
    colors = LinearSegmentedColormap.from_list("clause_counts", ["#f0f5f6", _TEAL])
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 4))
    fig.suptitle("Coverage decision confusion matrices", fontsize=15, fontweight="bold")
    for ax, (title, split) in zip(axes, panels, strict=True):
        confusion = split["confusion_matrix"]
        labels = [label.replace("_", " ").capitalize() for label in confusion["labels"]]
        matrix = np.array(confusion["matrix"])
        ax.imshow(matrix, cmap=colors, vmin=0, vmax=max(1, largest))
        ax.set_title(f"{title} (n={split['case_count']})", pad=10)
        ax.set_xticks(range(len(labels)), labels, fontsize=9)
        ax.set_yticks(range(len(labels)), labels)
        ax.set(xlabel="Predicted decision", ylabel="Expected decision")
        for (row, column), count in np.ndenumerate(matrix):
            ax.text(column, row, str(count), ha="center", va="center", fontweight="bold",
                    color="white" if count > 0.65 * largest else _SLATE)
    return fig


def _threshold_sweep(metrics: dict) -> Figure:
    rows = sorted(metrics["threshold_sweep"], key=lambda row: row["threshold"])
    thresholds = [row["threshold"] for row in rows]
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.set_title("Fraud referral by score cutoff", loc="left", fontsize=15, pad=35)
    for key, label, color, marker in (
        ("precision", "Precision", _TEAL, "o"), ("recall", "Recall", _ORANGE, "s"), ("f1", "F1", _SLATE, "D"),
    ):
        values = [row[key] if row[key] is not None else np.nan for row in rows]
        ax.plot(thresholds, values, marker=marker, markersize=5, linewidth=1.8, color=color, label=label)
    ax.axvline(THRESHOLD_HIGH, color=_MUTED, linestyle="--", linewidth=1.2,
               label=f"High-band cutoff ({THRESHOLD_HIGH:.2f})")
    ax.set_xticks(thresholds, [f"{threshold:.2f}" for threshold in thresholds])
    ax.set(xlabel="Fraud score cutoff", ylim=(-0.04, 1.08))
    ax.set_yticks(np.linspace(0, 1, 5))
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    ax.grid(axis="y")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.005), ncol=4, borderaxespad=0)
    return fig


def _image_ablation(metrics: dict) -> Figure:
    fig, ax = plt.subplots(figsize=(8.5, 3.7))
    positions = np.arange(4)
    width = 0.34
    ax.set_title("Image checks on the frozen held-out split", loc="left", fontsize=15, pad=35)
    for key, label, offset, color in (
        ("with_image", "With Image", -width / 2, _TEAL), ("without_image", "Without Image", width / 2, _MUTED),
    ):
        variant = metrics["image_ablation"][key]
        caught, total = variant["ablation_sensitive_caught"], variant["ablation_sensitive_total"]
        values = [variant["decision_accuracy"], variant["route_accuracy"], variant["fraud_review_f1"],
                  caught / total if total else None]
        bar_labels = ["N/A" if value is None else f"{value:.1%}" for value in values[:3]]
        bar_labels.append(f"{caught}/{total}" if total else "N/A")
        bars = ax.bar(positions + offset, [value or 0 for value in values], width, label=label, color=color)
        ax.bar_label(bars, labels=bar_labels, padding=3, fontsize=9)
    ax.set_xticks(positions, ["Decision accuracy", "Route accuracy", "Fraud-review F1", "Ablation-sensitive\nrecall"])
    ax.set(ylim=(0, 1.14))
    ax.set_yticks(np.linspace(0, 1, 5))
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    ax.grid(axis="y")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.005), ncol=2, borderaxespad=0)
    return fig


def _latency_breakdown(metrics: dict) -> Figure:
    fig, ax = plt.subplots(figsize=(8.5, 3.5))
    positions = np.arange(3)
    width = 0.34
    labels = ("p50", "p95", "mean")
    ax.set_title("End-to-end claim latency", loc="left", fontsize=15, pad=35)
    for key, label, offset, color in (
        ("dev", "Development", -width / 2, _TEAL), ("heldout", "Frozen Held-Out", width / 2, _MUTED),
    ):
        latency = metrics["splits"][key]["latency_ms"]
        values = [latency[metric] for metric in labels]
        bars = ax.bar(positions + offset, values, width, color=color, label=label)
        ax.bar_label(bars, fmt="%.1f", padding=3, fontsize=9)
    ax.set_xticks(positions, labels)
    ax.set_ylabel("Milliseconds per claim")
    ax.margins(y=0.17)
    ax.grid(axis="y")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.005), ncol=2, borderaxespad=0)
    return fig


def write_charts(metrics: dict, charts_dir: Path) -> dict[str, Path]:
    """Write the four report charts and return their local paths."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    with matplotlib.rc_context(_STYLE):
        for name, draw in (
            ("confusion_matrix", _confusion_matrix),
            ("threshold_sweep", _threshold_sweep),
            ("image_ablation", _image_ablation),
            ("latency_breakdown", _latency_breakdown),
        ):
            fig = draw(metrics)
            path = charts_dir / f"{name}.png"
            try:
                fig.tight_layout()
                fig.savefig(path, dpi=150, facecolor="white")
            finally:
                plt.close(fig)
            paths[name] = path
    return paths
