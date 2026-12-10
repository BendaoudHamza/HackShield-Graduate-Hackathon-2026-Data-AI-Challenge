"""Page 2 - evaluation dashboard. Reads only results/eval/<split>/*.json (eval scripts' outputs)."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st
from ui_data import load_eval

# Data-visualisation colours from the logo (same theme as .streamlit/config.toml); palettes checked with the dataviz
# validator on white: SERIES passes every check, SEQ_BLUE is monotone single-hue (cells keep tooltips + tables).
SEQ_BLUE = ["#dfe8f9", "#aebedf", "#6e86b7", "#3b5487", "#14213d"]  # brand navy ramp, light -> dark (magnitude)
BAR = "#14213D"  # brand navy (logo)
SERIES = ["#37579e", "#0e9f74"]  # categorical slots 1-2 (brand blue, brand green), fixed order
INK = "#161616"  # text-primary
ROUTES = ["automatic", "human_review", "fraud_review"]
HEAT_METRICS = {"n_flips": "Decision flips vs frozen", "recall": "Fraud recall", "precision": "Fraud precision",
                "f1": "Fraud F1", "fraud_review_rate": "Fraud review rate", "human_review_rate": "Human review rate"}

st.title("Evaluation dashboard", anchor=False)
evals = load_eval()
if not evals:
    st.info("No evaluation file yet. Generate one with `python eval/fraud_sensitivity.py` "
            "(and the evaluation scripts); files go to `results/eval/<split>/`.")
    st.stop()

SPLIT_ORDER = ["dev", "hidden", "public4", "docpert"]  # evaluation splits first, other result folders after
splits = sorted(evals, key=lambda k: (SPLIT_ORDER.index(k) if k in SPLIT_ORDER else len(SPLIT_ORDER), k))
split = st.segmented_control("Split", splits, default=splits[0], key="split") or splits[0]
files = evals[split]


def _fmt(x) -> str:
    return "-" if x is None else f"{x:.2f}" if isinstance(x, float) else str(x)


def fraud_sensitivity(rep: dict) -> None:
    st.header("Fraud sensitivity", anchor=False)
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
    st.subheader("Each weight at -20 % / +20 %", anchor=False)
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
    st.subheader("Threshold pairs (medium × high)", anchor=False)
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
    frozen = base_chart.transform_filter("datum.frozen").mark_rect(fill=None, stroke=INK, strokeWidth=2)
    st.altair_chart(cells + frozen, width="stretch")
    st.caption("Outlined cell: frozen setting. Hover a cell for all metrics.")
    with st.expander("Table: threshold settings"):
        st.dataframe(t.drop(columns=["flips"]), hide_index=True, width="stretch")

    flips = [{"setting": r["id"], **f} for r in rows for f in r["flips"]]
    st.subheader(f"Decision flips ({len(flips)})", anchor=False)
    if flips:
        st.dataframe(pd.DataFrame(flips), hide_index=True, width="stretch")
    else:
        st.caption("No setting changes any decision.")


def _pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f} %"


def _two_series(field: str, a: str, b: str) -> alt.Color:
    """Two categorical slots in fixed order (purple, cyan); a legend always names them."""
    return alt.Color(f"{field}:N", title=None, scale=alt.Scale(domain=[a, b], range=SERIES),
                     legend=alt.Legend(orient="top"))


def metrics_view(rep: dict, run: dict | None) -> None:
    """eval/run_eval.py output (eval/metrics.py compute()). Missing keys show as '-', never crash."""
    st.header("Pipeline metrics", anchor=False)
    fraud = rep.get("fraud") or {}
    lat = rep.get("latency_ms") or {}
    info = [f"{rep.get('n_cases', '-')} case(s), {rep.get('answered', '-')} answered"]
    if run:
        info += [f"commit {run.get('git_commit', '-')}", f"LLM {'on' if run.get('llm') else 'off'}",
                 f"detector: {run.get('detector_status') or run.get('detector') or '-'}"]
    st.caption(" · ".join(info) + ". A fraud route is a review signal, never proof of fraud.")

    tiles = [("Decision accuracy", _pct(rep.get("decision_accuracy"))),
             ("Route accuracy", _pct(rep.get("route_accuracy"))),
             ("Human review rate", _pct(rep.get("human_review_rate"))),
             ("Ambiguous → review", _pct(rep.get("ambiguous_routed_to_review"))),
             ("Citation validity", _pct(rep.get("citation_validity_rate"))),
             ("Required citations found", _pct(rep.get("required_citation_recall"))),
             ("Eligible amount exact", _pct(rep.get("eligible_amount_accuracy"))),
             ("Error state recall", _pct(rep.get("error_state_recall"))),
             ("Fraud precision", _pct(fraud.get("precision"))),
             ("Fraud recall", _pct(fraud.get("recall"))),
             ("Latency mean / p95 (ms)",
              " / ".join("-" if v is None else f"{v:.1f}" for v in (lat.get("mean"), lat.get("p95")))),
             ("Cost per claim", f"{_fmt(rep.get('cost_eur_per_claim'))} EUR")]
    for i in range(0, len(tiles), 4):
        for col, (label, value) in zip(st.columns(4), tiles[i:i + 4], strict=False):
            col.metric(label, value)

    wrong = rep.get("wrong_decisions") or []
    if wrong:
        st.subheader(f"Wrong decisions ({len(wrong)})", anchor=False)
        st.dataframe(pd.DataFrame(wrong), hide_index=True, width="stretch")
    elif "wrong_decisions" in rep:
        st.success("Every decision and route matches its label on this split.", icon=":material/check_circle:")

    routing = rep.get("routing") or {}
    if routing.get("matrix"):
        st.subheader("Routes: expected × predicted", anchor=False)
        cm = pd.DataFrame([{"expected": t, "predicted": p, "cases": n}
                           for t, row in routing["matrix"].items() for p, n in row.items()])
        top = max(1, int(cm["cases"].max()))
        base_cm = alt.Chart(cm).encode(x=alt.X("predicted:N", sort=ROUTES, title="Predicted route",
                                               axis=alt.Axis(labelAngle=0)),
                                       y=alt.Y("expected:N", sort=ROUTES, title="Expected route"))
        cells = base_cm.mark_rect(stroke="white", strokeWidth=2, cornerRadius=2).encode(
            color=alt.Color("cases:Q", title="Cases", scale=alt.Scale(range=SEQ_BLUE, domain=[0, top])),
            tooltip=["expected", "predicted", "cases"])
        labels = base_cm.mark_text(fontSize=14).encode(
            text="cases:Q",
            color=alt.condition(alt.datum.cases > top / 2, alt.value("white"), alt.value(INK)))
        st.altair_chart((cells + labels).properties(height=180), width="stretch")
        per_route = routing.get("per_route") or {}
        if per_route:
            with st.expander("Table: precision / recall per route"):
                st.dataframe(pd.DataFrame([{"route": r, **v} for r, v in per_route.items()]),
                             hide_index=True, width="stretch")

    curve, hist = fraud.get("threshold_curve") or [], fraud.get("score_histogram") or {}
    if curve or hist:
        st.subheader("Fraud score", anchor=False)
        left, right = st.columns(2)
        if curve:
            c = pd.DataFrame([{"threshold": p["threshold"], "measure": m, "value": p[m.lower()]}
                              for p in curve for m in ("Precision", "Recall")])
            left.altair_chart(alt.Chart(c).mark_line(point=alt.OverlayMarkDef(size=64), strokeWidth=2).encode(
                x=alt.X("threshold:Q", title="Score threshold (score ≥ t)"),
                y=alt.Y("value:Q", title=None, scale=alt.Scale(domain=[0, 1])),
                color=_two_series("measure", "Precision", "Recall"),
                strokeDash=alt.StrokeDash("measure:N", legend=None,
                                          scale=alt.Scale(domain=["Precision", "Recall"], range=[[1, 0], [6, 3]])),
                tooltip=["threshold", "measure", alt.Tooltip("value:Q", format=".2f")]), width="stretch")
            left.caption("Precision and recall if every score ≥ t were sent to fraud review. "
                         "No precision point where no case scores ≥ t (undefined).")
        if hist:
            names = {"fraud": "Fraud scenario", "not_fraud": "Not fraud"}
            h = pd.DataFrame([{"bucket": f"{i / 10:.1f}", "label": names.get(k, k), "cases": n}
                              for k, counts in hist.items() for i, n in enumerate(counts)])
            right.altair_chart(alt.Chart(h).mark_bar(cornerRadiusEnd=4, size=8).encode(
                x=alt.X("bucket:O", title="Fraud score bucket", axis=alt.Axis(labelAngle=0)), xOffset="label:N",
                y=alt.Y("cases:Q", title="Cases", axis=alt.Axis(tickMinStep=1)),
                color=_two_series("label", "Fraud scenario", "Not fraud"),
                tooltip=["bucket", "label", "cases"]), width="stretch")
            right.caption("Score distribution by label (bucket 0.3 = scores 0.3 to 0.4).")
        fp, fn = rep.get("false_positives") or [], rep.get("false_negatives") or []
        st.caption(f"False positives: {', '.join(fp) or 'none'} · false negatives: {', '.join(fn) or 'none'}")

    for key, title in (("by_scenario", "By scenario"), ("by_perturbation", "By perturbation")):
        groups = rep.get(key) or {}
        if groups:
            with st.expander(f"Table: {title.lower()} ({len(groups)})"):
                st.dataframe(pd.DataFrame([{key.removeprefix("by_"): g, **v} for g, v in groups.items()]),
                             hide_index=True, width="stretch")
    stages = rep.get("stages") or {}
    if stages:
        with st.expander(f"Table: pipeline stages ({len(stages)})"):
            st.dataframe(pd.DataFrame([{"stage": s, **v} for s, v in stages.items()]),
                         hide_index=True, width="stretch")
    cases = rep.get("cases") or []
    if cases:
        with st.expander(f"Table: per case ({len(cases)})"):
            st.dataframe(pd.DataFrame([{k: ";".join(map(str, v)) if isinstance(v, list) else v
                                        for k, v in c.items() if k != "stages"} for c in cases]),
                         hide_index=True, width="stretch")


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


def field_extraction(rep: dict) -> None:
    """eval/field_extraction.py: exact match per document kind and field, and per perturbation."""
    st.header("Field extraction", anchor=False)
    o = rep["overall"]
    st.caption(f"{o['exact']}/{o['n']} fields exact over {rep['n_cases_with_fields']} case(s). Incident date from "
               "the form; quote amount (to the cent) and date from the first repair quote; a field not extracted is "
               "a miss.")

    def table(groups: dict, first: str) -> pd.DataFrame:
        return pd.DataFrame([{first: k.split("|")[0], "field": k.split("|")[1], "exact": v["exact"], "n": v["n"],
                              "exact match": _pct(v["exact_match"])} for k, v in groups.items()])

    st.dataframe(table(rep["by_kind_and_field"], "document kind"), hide_index=True, width="stretch")
    perts = {k: v for k, v in rep.get("by_perturbation_quote_fields", {}).items() if not k.startswith("none|")}
    if perts:
        st.dataframe(table(perts, "perturbation"), hide_index=True, width="stretch")
    if rep["misses"]:
        with st.expander(f"Misses ({len(rep['misses'])})"):
            st.dataframe(pd.DataFrame(rep["misses"]).astype(str), hide_index=True, width="stretch")


def labels_v2(rep: dict, v1: dict | None) -> None:
    """Hidden split scored against labels_v2.json (D-26), shown next to v1, never in place of it."""
    st.header("Labels v2 (D-26)", anchor=False)
    st.caption("The 8 `amount_gap_1_6x` labels require C-04 instead of C-01; nothing else changes. The label was "
               "corrected after the run, so v1 stays the headline and v2 is reported next to it.")
    cols = st.columns(3)
    for col, key, label in zip(cols, ("required_citation_recall", "decision_accuracy", "route_accuracy"),
                               ("Required citations found", "Decision accuracy", "Route accuracy"), strict=True):
        col.metric(label, _pct(rep[key]), None if v1 is None else f"v1 {_pct(v1[key])}", delta_color="off",
                   delta_arrow="off")


def citation_audit(rep: dict) -> None:
    """eval/citation_audit.py --summarise: support grades per reviewer (sheet.summary.json)."""
    st.header("Citation support audit", anchor=False)
    st.caption(f"{rep['statements']} decision statements from {rep['cases']} cases: does the cited evidence and "
               "clause text back the statement? `yes` = fully, `partly` = one fact's evidence missing or an "
               "irrelevant item cited, `no` = not backed.")
    for reviewer, grades in ((r, rep.get(r) or {}) for r in ("A", "B")):
        if not grades.get("filled"):
            continue
        cols = st.columns(4)
        cols[0].metric(f"Reviewer {reviewer} · fully supported", _pct(grades["supported_rate"]))
        for col, key in zip(cols[1:], ("yes", "partly", "no"), strict=True):
            col.metric(f"`{key}`", f"{grades[key]} / {grades['filled']}")
    graded = [r for r in ("A", "B") if (rep.get(r) or {}).get("filled")]
    if not graded:
        st.info("Not graded yet.", icon=":material/info:")
    elif len(graded) == 1:
        st.warning(f"Graded by one reviewer only ({graded[0]}, an assisted first reading); no inter-rater agreement "
                   "is measured. The `partly` patterns are described in `eval/PROTOCOL.md` section 7.",
                   icon=":material/info:")
    elif rep.get("agreement") is not None:
        st.caption(f"Agreement between reviewers: {_pct(rep['agreement'])} · "
                   f"{len(rep.get('disagreements') or [])} disagreement(s).")


if "metrics" in files:  # eval/run_eval.py; its run.json (run_batch provenance) is shown in the caption
    metrics_view(files["metrics"], files.get("run"))
for name, data in files.items():
    if name in ("metrics", "run") and "metrics" in files:
        continue
    if name == "fraud_sensitivity":
        fraud_sensitivity(data)
    elif name == "field_extraction":
        field_extraction(data)
    elif name == "metrics_labels_v2":
        labels_v2(data, files.get("metrics"))
    elif name == "sheet.summary" and split == "citation_audit":
        citation_audit(data)
    else:
        generic(name, data)
