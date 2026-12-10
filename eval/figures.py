"""Figures for the report, drawn from <run>/metrics.json (written by eval/run_eval.py).

    python -m eval.figures results/eval/dev

Needs matplotlib (pip install matplotlib). Writes each figure twice in <run>/figures/: PNG (200 dpi) and SVG (text
kept as text, set in IBM Plex Sans when the page provides it, as docs/report does).

Style: the review UI's brand palette (ui/dashboard.py): categorical slots 1-2 = brand blue, brand green, in that
fixed order (validated: adjacent and all-pairs CVD and normal-vision separation, contrast >= 3:1 on white); the
navy ramp for magnitude. Thin bars with a rounded data end, 2 px lines, hairline grid, text in ink colours only.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

ROUTES = ["automatic", "human_review", "fraud_review"]
STAGES = ["intake", "form_agent", "image_agent", "document_agent", "contract_reasoner", "consistency_auditor",
          "fraud_aggregator", "arbiter", "citation_validator"]  # pipeline order

SERIES = ["#37579e", "#0e9f74"]  # categorical slots 1-2 (brand blue, brand green), fixed order
SEQ = ["#dfe8f9", "#aebedf", "#6e86b7", "#3b5487", "#14213d"]  # brand navy ramp, light -> dark (magnitude)
INK, INK2 = "#191919", "#666666"
GRID, AXIS, SURFACE = "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = ["IBM Plex Sans", "DejaVu Sans"]


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # Plex is usually not installed
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": FONT, "font.size": 9, "svg.fonttype": "none",
        "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
        "axes.edgecolor": AXIS, "axes.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False,
        "axes.titlesize": 10, "axes.titleweight": "semibold", "axes.titlelocation": "left", "axes.titlepad": 12,
        "xtick.major.size": 0, "ytick.major.size": 0, "xtick.major.pad": 4, "ytick.major.pad": 4,
        "legend.frameon": False, "legend.fontsize": 8.5, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
    })
    return plt


def _save(fig, out: Path, name: str) -> None:
    fig.savefig(out / f"{name}.png", dpi=200, metadata={"Software": None})
    fig.savefig(out / f"{name}.svg", metadata={"Date": None, "Creator": None})


def _hgrid(ax, axis: str = "y") -> None:
    ax.grid(axis=axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _legend(ax, labels_colors: list[tuple[str, str]], marker: str = "s") -> None:
    from matplotlib.lines import Line2D

    handles = [Line2D([], [], marker=marker, linestyle="none", markersize=7, markerfacecolor=c,
                      markeredgecolor=c, label=lab) for lab, c in labels_colors]
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=len(handles), borderaxespad=0.2,
              handletextpad=0.4, columnspacing=1.4)


def bars(ax, positions, values, thickness, color, horizontal=False, radius_px=4.0) -> None:
    """Bars from a zero baseline with a rounded data end (radius in pixels) and a square base.

    Call after the axes limits and the layout are final: the rounding is computed in display space.
    """
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath

    ax.figure.canvas.draw()
    inv = ax.transData.inverted()
    (x0, y0), (x1, y1) = inv.transform([(0, 0), (1, 1)])
    ux, uy = abs(x1 - x0), abs(y1 - y0)  # data units per pixel
    k = 0.5523  # cubic Bezier quarter-circle constant
    for p, v in zip(positions, values, strict=True):
        if not v:
            continue
        lo, hi = p - thickness / 2, p + thickness / 2
        rpx = min(radius_px, abs(v) / (ux if horizontal else uy), thickness / (uy if horizontal else ux) / 2)
        if horizontal:  # (length along x, across y): one path, rounded at the data end only
            rx, ry = rpx * ux, rpx * uy
            pts = [(0, lo), (v - rx, lo), (v - rx + k * rx, lo), (v, lo + ry - k * ry), (v, lo + ry),
                   (v, hi - ry), (v, hi - ry + k * ry), (v - rx + k * rx, hi), (v - rx, hi), (0, hi), (0, lo)]
        else:
            rx, ry = rpx * ux, rpx * uy
            pts = [(lo, 0), (lo, v - ry), (lo, v - ry + k * ry), (lo + rx - k * rx, v), (lo + rx, v),
                   (hi - rx, v), (hi - rx + k * rx, v), (hi, v - ry + k * ry), (hi, v - ry), (hi, 0), (lo, 0)]
        codes = [MPath.MOVETO, MPath.LINETO, MPath.CURVE4, MPath.CURVE4, MPath.CURVE4, MPath.LINETO,
                 MPath.CURVE4, MPath.CURVE4, MPath.CURVE4, MPath.LINETO, MPath.CLOSEPOLY]
        ax.add_patch(PathPatch(MPath(pts, codes), facecolor=color, edgecolor="none", linewidth=0))


def thickness(ax, slot: float, n_per_slot: int, horizontal: bool, gap_px: float = 2.0) -> tuple[float, float]:
    """Bar thickness in data units (<= 24 px, <= 70 % of the slot shared by n bars) and the 2 px gap."""
    ax.figure.canvas.draw()
    inv = ax.transData.inverted()
    (x0, y0), (x1, y1) = inv.transform([(0, 0), (1, 1)])
    unit = abs(y1 - y0) if horizontal else abs(x1 - x0)
    return min(24 * unit, slot * 0.7 / n_per_slot), gap_px * unit


def routing_matrix(plt, m: dict, out: Path) -> None:
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap

    matrix = m["routing"]["matrix"]
    grid = np.array([[matrix[t][p] for p in ROUTES] for t in ROUTES])
    top = grid.max() or 1
    fig, ax = plt.subplots(figsize=(4.6, 3.6))
    cmap = LinearSegmentedColormap.from_list("navy", SEQ)
    ax.pcolormesh(grid, cmap=cmap, vmin=0, vmax=top, edgecolors=SURFACE, linewidth=2)
    names = [r.replace("_", " ") for r in ROUTES]
    ax.set_xticks([0.5, 1.5, 2.5], names)
    ax.set_yticks([0.5, 1.5, 2.5], names)
    ax.invert_yaxis()
    ax.xaxis.set_ticks_position("top")
    ax.xaxis.set_label_position("top")
    ax.set_xlabel("predicted route", labelpad=8)
    ax.set_ylabel("expected route")
    for s in ax.spines.values():
        s.set_visible(False)
    for i in range(3):
        for j in range(3):
            ax.text(j + 0.5, i + 0.5, int(grid[i][j]), ha="center", va="center", fontsize=11,
                    color=SURFACE if grid[i][j] > top / 2 else INK, fontweight="semibold" if i == j else "normal")
    ax.set_aspect("equal")
    fig.tight_layout()
    _save(fig, out, "routing_confusion")
    plt.close(fig)


def fraud_threshold(plt, m: dict, out: Path) -> None:
    from vericlaim.fraud.aggregator import THRESHOLDS

    curve = m["fraud"]["threshold_curve"]
    t = [c["threshold"] for c in curve]
    nan = float("nan")
    prec = [nan if c["precision"] is None else c["precision"] for c in curve]  # undefined: nothing flagged
    rec = [nan if c["recall"] is None else c["recall"] for c in curve]
    fig, ax = plt.subplots(figsize=(5.4, 3.4))
    _hgrid(ax)
    for name, ys, colour in (("precision", prec, SERIES[0]), ("recall", rec, SERIES[1])):
        ax.plot(t, ys, color=colour, linewidth=2, solid_capstyle="round", solid_joinstyle="round", marker="o",
                markersize=6.5, markeredgecolor=SURFACE, markeredgewidth=1.5, label=name, zorder=3)
    for key, label, y, side in (("medium", "medium", 0.40, 1), ("high", "fraud review", 0.20, -1)):
        ax.axvline(THRESHOLDS[key], color=INK2, linewidth=1.1, linestyle=(0, (6, 4)), zorder=2)
        ax.annotate(f"{label} ≥ {THRESHOLDS[key]:.2f}", (THRESHOLDS[key], y), xytext=(4 * side, 0),
                    textcoords="offset points", color=INK2, fontsize=8, ha="left" if side > 0 else "right")
    ax.set_xlim(0.05, 0.95)
    ax.set_ylim(-0.03, 1.08)
    ax.set_xticks(t)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel("fraud score threshold")
    _legend(ax, [("precision", SERIES[0]), ("recall", SERIES[1])], marker="o")
    fig.tight_layout()
    _save(fig, out, "fraud_threshold")
    plt.close(fig)


def fraud_histogram(plt, m: dict, out: Path) -> None:
    hist = m["fraud"]["score_histogram"]
    xs = list(range(10))
    top = max(max(hist["not_fraud"]), max(hist["fraud"])) or 1
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    _hgrid(ax)
    ax.set_xlim(-0.6, 9.6)
    ax.set_ylim(0, top * 1.15)
    ax.set_xticks(xs, [f"{i / 10:.1f}–{(i + 1) / 10:.1f}" for i in xs], fontsize=7.5)
    ax.set_xlabel("fraud score bucket")
    ax.set_ylabel("cases")
    _legend(ax, [("not a fraud scenario", SERIES[0]), ("fraud scenario", SERIES[1])])
    fig.tight_layout()
    w, gap = thickness(ax, 1.0, 2, horizontal=False)
    off = w / 2 + gap / 2
    for vals, colour, sign in ((hist["not_fraud"], SERIES[0], -1), (hist["fraud"], SERIES[1], 1)):
        bars(ax, [x + sign * off for x in xs], vals, w, colour)
        for x, v in zip(xs, vals, strict=True):
            if v:
                ax.annotate(str(v), (x + sign * off, v), xytext=(0, 3), textcoords="offset points",
                            ha="center", va="bottom", fontsize=8, color=INK)
    _save(fig, out, "fraud_score_histogram")
    plt.close(fig)


def stage_latency(plt, m: dict, out: Path) -> None:
    stages = m["stages"]
    names = [s for s in STAGES if s in stages] + [s for s in stages if s not in STAGES]
    means = [stages[n]["mean_ms"] for n in names]
    p95 = [stages[n]["p95_ms"] or 0 for n in names]
    positive = [v for v in means + p95 if v > 0]
    log = bool(positive) and max(positive) / min(positive) > 100
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    _hgrid(ax, "x")
    ys = list(range(len(names)))
    floor = min(positive) / 2 if log and positive else 0
    for y, a, b in zip(ys, means, p95, strict=True):
        ax.plot([max(a, floor), max(b, floor)], [y, y], color=AXIS, linewidth=2, solid_capstyle="round", zorder=2)
    for vals, colour, label in ((means, SERIES[0], "mean"), (p95, SERIES[1], "p95")):
        ax.plot([max(v, floor) for v in vals], ys, linestyle="none", marker="o", markersize=7, color=colour,
                markeredgecolor=SURFACE, markeredgewidth=1.5, zorder=3, label=label)
    for y, a, b in zip(ys, means, p95, strict=True):
        ax.annotate(f"{a:g} ms" if a else "<0.01 ms", (max(a, b, floor), y), xytext=(7, 0),
                    textcoords="offset points", va="center", fontsize=7.5, color=INK2)
    if log:
        ax.set_xscale("log")
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
    else:
        ax.set_xlim(0, max(p95 + means) * 1.25 or 1)
    ax.set_yticks(ys, [n.replace("_", " ") for n in names])
    ax.invert_yaxis()
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("milliseconds per claim" + (" (log scale)" if log else ""))
    _legend(ax, [("mean", SERIES[0]), ("p95", SERIES[1])], marker="o")
    fig.tight_layout()
    if log:
        lo, hi = ax.get_xlim()
        ax.set_xlim(lo, hi * 6)  # room for the value labels
    _save(fig, out, "stage_latency")
    plt.close(fig)


def perturbation_table(plt, m: dict, out: Path) -> None:
    rows = [(k, v) for k, v in m["by_perturbation"].items() if k != "-"]
    names = [f"{k.replace('_', ' ')} (n={v['n']})" for k, v in rows]
    acc = [v["decision_accuracy"] or 0 for _, v in rows]
    fig, ax = plt.subplots(figsize=(6.0, 0.45 * max(len(rows), 1) + 1.2))
    _hgrid(ax, "x")
    ys = list(range(len(rows)))
    ax.set_xlim(0, 1.12)
    ax.set_ylim(max(len(rows), 1) - 0.5, -0.5)
    if not rows:
        ax.text(0.5, 0, "no perturbation in this split", ha="center", va="center", color=INK2)
    ax.set_yticks(ys, names)
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_xlabel("decision accuracy")
    fig.tight_layout()
    w, _ = thickness(ax, 1.0, 1, horizontal=True)
    bars(ax, ys, acc, w, SERIES[0], horizontal=True)
    for y, a in zip(ys, acc, strict=True):
        ax.annotate(f"{a:.0%}", (a, y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=8)
    _save(fig, out, "perturbation_accuracy")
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
