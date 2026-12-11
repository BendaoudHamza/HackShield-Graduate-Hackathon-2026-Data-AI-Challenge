"""Generate the report and slide charts from committed results.

Every number comes from ``results/``: official decisions, the 40-claim benchmark,
the VehiDE evaluations, the training curve and the evidence summary. Charts are
written twice (light for the report, dark for the deck) under ``report/assets``.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
ASSETS = ROOT / "report" / "assets"

PALETTES = {
    "light": {
        "bg": "#FFFFFF",
        "panel": "#F5F7FA",
        "text": "#0B1F33",
        "muted": "#5C6B7A",
        "grid": "#E3E8EF",
        "navy": "#0B1F33",
        "red": "#D7263D",
        "teal": "#0F766E",
        "amber": "#B45309",
        "blue": "#2563EB",
        "slate": "#64748B",
        "soft_red": "#FBE9EC",
    },
    "dark": {
        "bg": "#0B1220",
        "panel": "#111A2B",
        "text": "#F2F6FB",
        "muted": "#9CA9BC",
        "grid": "#1E2A3D",
        "navy": "#F2F6FB",
        "red": "#FF5A68",
        "teal": "#34D399",
        "amber": "#FBBF24",
        "blue": "#60A5FA",
        "slate": "#94A3B8",
        "soft_red": "#2A131B",
    },
}


def _load() -> dict:
    decisions = {}
    for case in ("001", "002", "003", "004"):
        path = RESULTS / f"decision-CLM-SYN-{case}.json"
        decisions[f"CLM-SYN-{case}"] = json.loads(path.read_text(encoding="utf-8"))
    benchmark = json.loads((RESULTS / "benchmark-40.json").read_text(encoding="utf-8"))
    own = json.loads((RESULTS / "vehide-own-model.json").read_text(encoding="utf-8"))
    public = json.loads((RESULTS / "vehide-public-model.json").read_text(encoding="utf-8"))
    thresholds = json.loads(
        (RESULTS / "detector-thresholds-v1.json").read_text(encoding="utf-8")
    )
    evidence = json.loads((RESULTS / "evidence-summary.json").read_text(encoding="utf-8"))
    curve = list(csv.DictReader((RESULTS / "vehide-training-curve.csv").open()))
    return {
        "decisions": decisions,
        "benchmark": benchmark,
        "own": own,
        "public": public,
        "thresholds": thresholds,
        "evidence": evidence,
        "curve": curve,
    }


def _style(ax, palette: dict, grid_axis: str = "y") -> None:
    ax.set_facecolor(palette["bg"])
    for spine in ("top", "right", "left", "bottom"):
        ax.spines[spine].set_visible(False)
    ax.grid(axis=grid_axis, color=palette["grid"], linewidth=0.8, zorder=0)
    ax.tick_params(colors=palette["muted"], labelsize=9, length=0)
    ax.set_axisbelow(True)


def _frame(fig, ax, palette: dict, title: str, subtitle: str, source: str) -> None:
    fig.patch.set_facecolor(palette["bg"])
    fig.subplots_adjust(top=0.76, bottom=0.16, left=0.09, right=0.98)
    ax.set_title(
        title,
        loc="left",
        fontsize=14.5,
        fontweight="bold",
        color=palette["text"],
        pad=26,
    )
    ax.text(
        0.0,
        1.035,
        subtitle,
        transform=ax.transAxes,
        fontsize=9.5,
        color=palette["muted"],
        va="bottom",
    )
    fig.text(
        0.01,
        0.015,
        source,
        fontsize=7.6,
        color=palette["muted"],
        ha="left",
    )


def _save(fig, name: str, theme: str) -> Path:
    ASSETS.mkdir(parents=True, exist_ok=True)
    path = ASSETS / f"chart-{name}-{theme}.png"
    fig.savefig(
        path,
        dpi=240,
        facecolor=fig.get_facecolor(),
        bbox_inches="tight",
        pad_inches=0.12,
    )
    plt.close(fig)
    return path


def fraud_scores(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    cases = list(data["decisions"])
    scores = [data["decisions"][c]["fraud_score"] for c in cases]
    routes = [data["decisions"][c]["route"] for c in cases]
    route_color = {
        "automatic": p["teal"],
        "human_review": p["amber"],
        "fraud_review": p["red"],
    }
    colors = [route_color[r] for r in routes]
    fig, ax = plt.subplots(figsize=(7.4, 3.5))
    _style(ax, p)
    bars = ax.bar(
        [c.replace("CLM-SYN-", "SYN-") for c in cases],
        scores,
        color=colors,
        width=0.55,
        zorder=3,
    )
    ax.axhline(0.60, color=p["red"], linestyle="--", linewidth=1.1, zorder=2)
    ax.text(
        3.42,
        0.625,
        "review threshold 0.60",
        ha="right",
        fontsize=8.4,
        color=p["red"],
    )
    for bar, score in zip(bars, scores):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            score + 0.025,
            f"{score:.2f}",
            ha="center",
            fontsize=9,
            color=p["text"],
            fontweight="bold",
        )
    ax.set_ylim(0, 1.0)
    ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    _frame(
        fig,
        ax,
        p,
        "Fraud score by official case",
        "Only CLM-SYN-003 crosses the review threshold; the score is a review prior, not a verdict.",
        "Source: results/decision-CLM-SYN-00*.json",
    )
    return _save(fig, "fraud-scores", theme)


def fraud_signals(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    decision = data["decisions"]["CLM-SYN-003"]
    labels = {
        "amount_mismatch": "Amount mismatch",
        "severity_amount_mismatch": "Severity mismatch",
        "unverified_circumstances": "Unverified circumstances",
        "backdating": "Backdating",
        "report_delay": "Report delay",
        "zone_mismatch": "Zone mismatch",
    }
    signals = decision["fraud_signals"]
    names = [labels[s["signal_id"]] for s in signals]
    strengths = [s["strength"] for s in signals]
    weights = [s["weight"] for s in signals]
    colors = [
        p["red"] if strength >= 0.6 else p["amber"] if strength > 0 else p["slate"]
        for strength in strengths
    ]
    fig, ax = plt.subplots(figsize=(7.4, 3.7))
    _style(ax, p, grid_axis="x")
    bars = ax.barh(names, strengths, color=colors, height=0.55, zorder=3)
    for bar, strength, weight in zip(bars, strengths, weights):
        ax.text(
            min(strength + 0.025, 1.12),
            bar.get_y() + bar.get_height() / 2,
            f"{strength:.2f}  ·  weight {weight:.2f}",
            va="center",
            fontsize=8.6,
            color=p["text"] if strength > 0 else p["muted"],
        )
    ax.set_xlim(0, 1.18)
    ax.invert_yaxis()
    _frame(
        fig,
        ax,
        p,
        "Why CLM-SYN-003 needs fraud review",
        "Signal strength (0–1) with its aggregation weight; zero-strength signals are shown for completeness.",
        "Source: results/decision-CLM-SYN-003.json",
    )
    return _save(fig, "fraud-signals", theme)


def benchmark(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    b = data["benchmark"]
    labels = [
        "Decision accuracy",
        "Route accuracy",
        "Citation existence",
        "Unsafe automatic payments",
        "Fraud score recall @0.60",
    ]
    values = [
        b["decision_accuracy"],
        b["route_accuracy"],
        b["citation_existence_rate"],
        float(b["unsafe_automatic_payments"]),
        b["fraud"]["recall"],
    ]
    colors = [p["teal"]] * 3 + [p["teal"], p["red"]]
    fig, ax = plt.subplots(figsize=(7.4, 3.4))
    _style(ax, p, grid_axis="x")
    bars = ax.barh(labels, values, color=colors, height=0.55, zorder=3)
    for bar, value in zip(bars, values):
        ax.text(
            value + 0.018 if value > 0 else 0.018,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.2f}" if value <= 1 else str(value),
            va="center",
            fontsize=9,
            color=p["text"],
            fontweight="bold" if value == 1 else "normal",
        )
    ax.set_xlim(0, 1.08)
    ax.invert_yaxis()
    _frame(
        fig,
        ax,
        p,
        "Held-out benchmark: 40 generated claims",
        "40/40 decisions and routes match; the numeric fraud score does not catch the five tampered cases — routing does.",
        "Source: results/benchmark-40.json",
    )
    return _save(fig, "benchmark", theme)


def vehide_detection(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    own = data["thresholds"]["thresholds"]
    public = data["public"]["thresholds"]
    thresholds = [0.10, 0.15, 0.25, 0.40]
    own_rate = [own[str(t)]["detection_rate"] for t in thresholds]
    public_rate = [public[str(t)]["detection_rate"] for t in thresholds]
    fig, ax = plt.subplots(figsize=(7.4, 3.6))
    _style(ax, p)
    ax.plot(
        thresholds,
        own_rate,
        marker="o",
        markersize=5,
        linewidth=2.2,
        color=p["red"],
        label="Team YOLO11n · 7 classes",
        zorder=3,
    )
    ax.plot(
        thresholds,
        public_rate,
        marker="s",
        markersize=5,
        linewidth=2.2,
        color=p["teal"],
        label="Public two-class model",
        zorder=3,
    )
    for x, y in zip(thresholds, own_rate):
        ax.annotate(
            f"{y:.0%}",
            (x, y),
            textcoords="offset points",
            xytext=(0, -15),
            ha="center",
            fontsize=8.3,
            color=p["red"],
            fontweight="bold",
        )
    for x, y in zip(thresholds, public_rate):
        ax.annotate(
            f"{y:.1%}",
            (x, y),
            textcoords="offset points",
            xytext=(0, 9),
            ha="center",
            fontsize=8.3,
            color=p["teal"],
            fontweight="bold",
        )
    ax.set_xlim(0.08, 0.42)
    ax.set_ylim(0.30, 1.03)
    ax.set_xticks(thresholds)
    ax.set_xticklabels([f"{t:.2f}" for t in thresholds])
    ax.set_xlabel("confidence threshold", fontsize=9, color=p["muted"])
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.legend(
        loc="lower left",
        frameon=False,
        fontsize=8.5,
        labelcolor=p["text"],
    )
    _frame(
        fig,
        ax,
        p,
        "Damage detection on 400 VehiDE validation images",
        "All images contain damage: image-level recall, not precision. Product default 0.15.",
        "Sources: results/detector-thresholds-v1.json · results/vehide-public-model.json",
    )
    return _save(fig, "vehide-detection", theme)


def vehide_classes(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    per_class = data["own"]["per_class"]
    pretty = {
        "scratch": "scratch",
        "dent": "dent",
        "tear": "tear",
        "missing_part": "missing part",
        "broken_lamp": "broken lamp",
        "puncture": "puncture",
        "broken_glass": "broken glass",
    }
    items = sorted(per_class.items(), key=lambda item: item[1]["ap50"])
    names = [pretty.get(key, key) for key, _ in items]
    values = [value["ap50"] for _, value in items]
    colors = [
        p["red"] if value < 0.2 else p["amber"] if value < 0.4 else p["teal"]
        for value in values
    ]
    fig, ax = plt.subplots(figsize=(7.4, 3.5))
    _style(ax, p, grid_axis="x")
    bars = ax.barh(names, values, color=colors, height=0.58, zorder=3)
    for bar, value in zip(bars, values):
        ax.text(
            value + 0.01,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.2f}",
            va="center",
            fontsize=8.8,
            color=p["text"],
            fontweight="bold",
        )
    ax.set_xlim(0, 0.75)
    ax.invert_yaxis()
    _frame(
        fig,
        ax,
        p,
        "Per-class AP50: thin and rare damage remains hard",
        "Compact parts (glass, missing part) learn well; scratches, dents and tears do not.",
        "Source: results/vehide-own-model.json",
    )
    return _save(fig, "vehide-classes", theme)


def training_curve(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    epochs = [int(row["epoch"]) for row in data["curve"]]
    map50 = [float(row["metrics/mAP50(B)"]) for row in data["curve"]]
    map50_95 = [float(row["metrics/mAP50-95(B)"]) for row in data["curve"]]
    fig, ax = plt.subplots(figsize=(7.4, 3.4))
    _style(ax, p)
    ax.plot(epochs, map50, color=p["red"], linewidth=2.2, marker="o", markersize=3.5, label="mAP50")
    ax.plot(
        epochs,
        map50_95,
        color=p["blue"],
        linewidth=2.2,
        marker="o",
        markersize=3.5,
        label="mAP50-95",
    )
    ax.annotate(
        f"final {map50[-1]:.3f}",
        (epochs[-1], map50[-1]),
        textcoords="offset points",
        xytext=(-8, 10),
        ha="right",
        fontsize=8.4,
        color=p["red"],
        fontweight="bold",
    )
    ax.annotate(
        f"final {map50_95[-1]:.3f}",
        (epochs[-1], map50_95[-1]),
        textcoords="offset points",
        xytext=(-8, -14),
        ha="right",
        fontsize=8.4,
        color=p["blue"],
    )
    ax.set_xlabel("epoch", fontsize=9, color=p["muted"])
    ax.set_ylabel("mAP", fontsize=9, color=p["muted"])
    ax.set_ylim(0, 0.36)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, labelcolor=p["text"])
    _frame(
        fig,
        ax,
        p,
        "Own detector: 20-epoch training curve",
        "YOLO11n · 2,500 images · 7 classes · imgsz 320 · CPU; the balanced 25-epoch retry was stopped at epoch 2.",
        "Source: results/vehide-training-curve.csv",
    )
    return _save(fig, "training-curve", theme)


def evidence_mix(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    rows = [
        ("Demo claim", data["evidence"]["CLM-DEMO-001"]["sources"]),
        ("Voice claim", data["evidence"]["CLM-DEMO-VOICE-001"]["sources"]),
    ]
    sources = ["form", "contract", "image", "pdf", "audio"]
    colors = {
        "form": p["navy"],
        "contract": p["slate"],
        "image": p["red"],
        "pdf": p["blue"],
        "audio": p["teal"],
    }
    fig, ax = plt.subplots(figsize=(7.4, 2.7))
    _style(ax, p, grid_axis="x")
    left = [0, 0]
    for source in sources:
        values = [row[1].get(source, 0) for row in rows]
        ax.barh(
            [row[0] for row in rows],
            values,
            left=left,
            color=colors[source],
            height=0.5,
            label=source,
            zorder=3,
        )
        for index, value in enumerate(values):
            if value:
                ax.text(
                    left[index] + value / 2,
                    index,
                    str(value),
                    ha="center",
                    va="center",
                    fontsize=8.2,
                    color="#FFFFFF" if source in {"form", "image"} else p["text"],
                    fontweight="bold",
                )
        left = [left[i] + values[i] for i in range(len(left))]
    ax.set_xlim(0, 18)
    ax.invert_yaxis()
    _frame(
        fig,
        ax,
        p,
        "EvidenceStore composition by modality",
        "The voice dossier keeps the same 16 entries and swaps one form entry for four audio entries.",
        "Source: results/evidence-summary.json",
    )
    fig.subplots_adjust(bottom=0.30)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.18),
        ncol=5,
        frameon=False,
        fontsize=8.2,
        labelcolor=p["text"],
    )
    return _save(fig, "evidence-mix", theme)


def latency(data: dict, theme: str) -> Path:
    p = PALETTES[theme]
    plt.rcParams.update({"font.family": "Noto Sans"})
    timings = data["evidence"]["CLM-DEMO-001"]["timings_ms"]
    order = ["load", "agents", "audit", "fraud", "arbiter", "decision"]
    values = [timings.get(key, 0) for key in order]
    colors = [p["navy"], p["red"], p["teal"], p["amber"], p["blue"], p["slate"]]
    fig, ax = plt.subplots(figsize=(7.4, 3.1))
    _style(ax, p, grid_axis="x")
    bars = ax.barh(order, values, color=colors, height=0.55, zorder=3)
    for bar, value in zip(bars, values):
        ax.text(
            value + 0.08,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.2f} ms",
            va="center",
            fontsize=8.8,
            color=p["text"],
        )
    ax.set_xlim(0, 5.4)
    ax.invert_yaxis()
    _frame(
        fig,
        ax,
        p,
        "Demo claim: 8.27 ms pipeline, by stage",
        "Offline, no provider call. The voice claim adds ~1.9 s of local Whisper ASR, reported separately.",
        "Source: results/evidence-summary.json",
    )
    return _save(fig, "latency", theme)


def build_charts() -> dict[str, Path]:
    data = _load()
    built: dict[str, Path] = {}
    for theme in ("light", "dark"):
        for name, function in (
            ("fraud-scores", fraud_scores),
            ("fraud-signals", fraud_signals),
            ("benchmark", benchmark),
            ("vehide-detection", vehide_detection),
            ("vehide-classes", vehide_classes),
            ("training-curve", training_curve),
            ("evidence-mix", evidence_mix),
            ("latency", latency),
        ):
            built[f"{name}-{theme}"] = function(data, theme)
    return built


if __name__ == "__main__":
    for key, path in build_charts().items():
        print(f"{key}: {path.relative_to(ROOT)}")
