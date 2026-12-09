"""Page 2 - evaluation dashboard. Reads only results/eval/<split>/*.json (eval scripts' outputs)."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st
from ui_data import load_eval

SEQ_BLUE = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]  # one hue, light -> dark (magnitude)
BAR = "#257de0"
HEAT_METRICS = {"n_flips": "Decision flips vs frozen", "recall": "Fraud recall", "precision": "Fraud precision",
                "f1": "Fraud F1", "fraud_review_rate": "Fraud review rate", "human_review_rate": "Human review rate"}

st.title("Evaluation dashboard")
evals = load_eval()
if not evals:
    st.info("No evaluation file yet. Generate one with `python eval/fraud_sensitivity.py` "
            "(and the evaluation scripts); files go to `results/eval/<split>/`.")
    st.stop()

split = st.segmented_control("Split", list(evals), default=next(iter(evals)), key="split") or next(iter(evals))
files = evals[split]


def _fmt(x) -> str:
    return "-" if x is None else f"{x:.2f}" if isinstance(x, float) else str(x)


def fraud_sensitivity(rep: dict) -> None:
    st.header("Fraud sensitivity")
    st.caption(f"{rep['n_cases']} case(s) · positive class: {rep['positive_class']} · claim history "
               f"{'on' if rep['claim_history'] else 'off'}. A fraud score is a review signal, never proof of fraud.")
    rows = rep["settings"]
    base = next(r for r in rows if r["kind"] == "baseline")["metrics"]
    k = st.columns(6)
    for col, (key, label) in zip(k, [("precision", "Fraud precision"), ("recall", "Fraud recall"), ("f1", "Fraud F1"),
                                     ("route_accuracy", "Route accuracy"), ("human_review_rate", "Review rate"),
                                     ("invalid_citations", "Invalid citations")], strict=True):
        col.metric(label, _fmt(base[key]))
    st.caption("Frozen weights and thresholds: " + ", ".join(f"{k} {v}" for k, v in rep["frozen"]["weights"].items())
               + " · thresholds " + ", ".join(f"{k} {v}" for k, v in rep["frozen"]["thresholds"].items()))

    # weights +/-20 %
    st.subheader("Each weight at -20 % / +20 %")
    w = pd.DataFrame([{"setting": r["id"].removeprefix("weight:"), "signal": r["param"], "weight": r["value"],
                       "flips": r["n_flips"], "precision": r["metrics"]["precision"],
                       "recall": r["metrics"]["recall"], "f1": r["metrics"]["f1"]}
                      for r in rows if r["kind"] == "weight"])
    if w["flips"].sum() == 0:
        st.success(f"No weight change of ±20 % flips any decision on this split ({len(w)} settings).",
                   icon=":material/check_circle:")
    else:
        chart = alt.Chart(w).mark_bar(color=BAR, cornerRadiusEnd=4, size=10).encode(
            x=alt.X("flips:Q", title="Decisions flipped", axis=alt.Axis(tickMinStep=1, grid=False)),
            y=alt.Y("setting:N", sort="-x", title=None),
            tooltip=["setting", "weight", "flips", "precision", "recall", "f1"])
        st.altair_chart(chart, width="stretch")
    with st.expander("Table: weight settings"):
        st.dataframe(w, hide_index=True, width="stretch")

    # thresholds grid
    st.subheader("Threshold pairs (medium × high)")
    metric = st.selectbox("Cell value", list(HEAT_METRICS), format_func=HEAT_METRICS.get, key="heat")
    t = pd.DataFrame([{"medium": r["value"][0], "high": r["value"][1], "frozen": bool(r.get("is_frozen")),
                       "flips": r["n_flips"], **{m: r["metrics"].get(m) for m in HEAT_METRICS if m != "n_flips"},
                       "n_flips": r["n_flips"]} for r in rows if r["kind"] == "thresholds"])
    base_chart = alt.Chart(t).encode(
        x=alt.X("high:O", title="High threshold (fraud review)"),
        y=alt.Y("medium:O", title="Medium threshold", sort="descending"))
    cells = base_chart.mark_rect(stroke="white", strokeWidth=2, cornerRadius=2).encode(
        color=alt.Color(f"{metric}:Q", title=HEAT_METRICS[metric],
                        # zero-based, fixed domain: equal values read as equal, 0 reads as light
                        scale=alt.Scale(range=SEQ_BLUE, domain=[0, max(1, int(t["n_flips"].max()))]
                                        if metric == "n_flips" else [0, 1]),
                        legend=alt.Legend(format="d", values=list(range(max(1, int(t["n_flips"].max())) + 1)))
                        if metric == "n_flips" else alt.Legend(format=".2f")),
        tooltip=["medium", "high", "n_flips", "precision", "recall", "f1", "fraud_review_rate", "human_review_rate"])
    frozen = base_chart.transform_filter("datum.frozen").mark_rect(fill=None, stroke="#191919", strokeWidth=2)
    st.altair_chart(cells + frozen, width="stretch")
    st.caption("Outlined cell: frozen setting. Hover a cell for all metrics.")
    with st.expander("Table: threshold settings"):
        st.dataframe(t.drop(columns=["flips"]), hide_index=True, width="stretch")

    flips = [{"setting": r["id"], **f} for r in rows for f in r["flips"]]
    st.subheader(f"Decision flips ({len(flips)})")
    if flips:
        st.dataframe(pd.DataFrame(flips), hide_index=True, width="stretch")
    else:
        st.caption("No setting changes any decision.")


def generic(name: str, data) -> None:
    st.header(name.replace("_", " ").capitalize())
    if isinstance(data, dict):
        scalars = {k: v for k, v in data.items() if isinstance(v, int | float) and not isinstance(v, bool)}
        if scalars:
            cols = st.columns(min(4, len(scalars)))
            for i, (k, v) in enumerate(scalars.items()):
                cols[i % len(cols)].metric(k, _fmt(v))
    with st.expander("Raw JSON"):
        st.json(data, expanded=False)


for name, data in files.items():
    if name == "fraud_sensitivity":
        fraud_sensitivity(data)
    else:
        generic(name, data)
