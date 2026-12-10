"""VeriClaim review portal and evaluation dashboard.

Run: streamlit run app/portal.py
The pipeline's arbiter never sees raw files; the human reviewer does (photos and estimates are shown here).
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # streamlit puts app/ on the path, not the repo root

import altair as alt  # noqa: E402
import cairosvg  # noqa: E402
import streamlit as st  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from eval.run_eval import configure_mode  # noqa: E402
from vericlaim import review  # noqa: E402
from vericlaim.agents.estimate_agent import read_text  # noqa: E402
from vericlaim.models import AgentError  # noqa: E402
from vericlaim.orchestrator import process_claim  # noqa: E402

RESULTS = ROOT / "results"
SERIES_1 = "#257de0"  # single-series bar colour (reference palette, categorical slot 1)
st.set_page_config(page_title="VeriClaim review", layout="wide")


@st.cache_data(show_spinner="Running the pipeline on every claim...")
def run_split(split: str) -> tuple[str, list[dict], dict[str, dict]]:
    """Run the real pipeline on a split once per session: (image mode, claims, results by claim_id)."""
    mode = configure_mode(live=False)
    base = ROOT / "data" / split
    claims = json.loads((base / "claims.json").read_text())
    policies = {p["policy_id"]: p for p in json.loads((base / "policies.json").read_text())}

    async def run_all() -> dict[str, dict]:
        return {c["claim_id"]: (await process_claim(c, policies[c["policy_id"]], base)).model_dump()
                for c in claims}
    return mode, claims, asyncio.run(run_all())


def _json(name: str) -> dict | None:
    path = RESULTS / name
    return json.loads(path.read_text()) if path.is_file() else None


def show_attachment(path: Path) -> None:
    if not path.is_file():
        st.warning(f"{path.name}: file not found")
    elif path.suffix.lower() == ".svg":
        st.image(cairosvg.svg2png(url=str(path), output_width=600), caption=path.name)
    elif path.suffix.lower() in (".png", ".jpg", ".jpeg"):
        st.image(str(path), caption=path.name)
    else:
        try:
            st.code(read_text(path), language=None)
        except AgentError as e:
            st.warning(f"{path.name}: {e.detail}")


def review_tab(split: str, claims: list[dict], results: dict[str, dict]) -> None:
    done = review.latest(review.load())
    show_all = st.toggle("Show claims decided automatically too", value=False)
    queue = [c for c in claims if show_all or review.needs_review(results[c["claim_id"]]["decision"])]
    pending = sum(c["claim_id"] not in done for c in queue)
    st.caption(f"{len(queue)} claims listed, {pending} not reviewed yet. Reviews are appended to "
               f"`{review.reviews_path()}`.")
    if not queue:
        st.info("No claim needs a human decision.")
        return

    def label(c: dict) -> str:
        d = results[c["claim_id"]]["decision"]
        mark = "reviewed" if c["claim_id"] in done else "to review"
        return f"{c['claim_id']}: {d['decision']} / {d['route']} ({mark})"

    claim = st.selectbox("Claim", queue, format_func=label, key="claim")
    r = results[claim["claim_id"]]
    d, store = r["decision"], r["evidence_store"]

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Pipeline decision")
        a, b, c = st.columns(3)
        a.metric("Decision", d["decision"])
        b.metric("Route", d["route"])
        score = "n/a" if d["fraud_score"] is None else f"{d['fraud_score']:.2f}"
        c.metric("Fraud risk", f"{d['fraud_risk']} ({score})")
        st.write(d["explanation"])
        st.caption("Citations: " + (", ".join(d["citations"]) or "none") + f" · status `{r['status']}`")
        for item in store["fraud"]["signals"]:
            st.error(f"Fraud signal: {item}")
        for item in [i for i in store["consistency"]["issues"] if i not in store["fraud"]["signals"]]:
            st.warning(item)
        st.subheader("Evidence store")
        st.dataframe([{"evidence_id": e["evidence_id"], "source": e["source_type"], "finding": e["claim"],
                       "confidence": e["confidence"]} for e in store["evidences"]],
                     hide_index=True, use_container_width=True)
        if r.get("letter"):
            with st.expander("Draft letter (not sent)"):
                st.text(r["letter"])
    with right:
        st.subheader("Incoming claim")
        inc = claim["incident"]
        st.write(f"**{inc['type']}** on {inc['date']} · {claim['estimated_amount_eur']} EUR declared · "
                 f"policy {claim['policy_id']}")
        st.write(f"Description: {inc.get('description') or '*(empty)*'}")
        for att in claim["attachments"]:
            show_attachment(ROOT / "data" / split / att)

    st.subheader("Human decision")
    if claim["claim_id"] in done:
        prev = done[claim["claim_id"]]
        amount = f", {prev.amount_eur:g} EUR" if prev.amount_eur is not None else ""
        st.success(f"Last review by {prev.reviewer} at {prev.reviewed_at}: **{prev.verdict}**{amount}. {prev.note}")
    with st.form("review", clear_on_submit=True):
        reviewer = st.text_input("Reviewer", key="reviewer")
        verdict = st.radio("Final decision", ["covered", "not_covered", "more_info"], horizontal=True, key="verdict",
                           format_func={"covered": "Covered", "not_covered": "Not covered",
                                        "more_info": "Ask for more information"}.get)
        amount = st.number_input("Amount paid (EUR, only if covered)", min_value=0.0, step=10.0, key="amount",
                                 value=float(d["eligible_amount_eur"] or 0))
        note = st.text_area("Reason (required)", key="note")
        if st.form_submit_button("Save review"):
            try:
                review.record(review.Review(
                    claim_id=claim["claim_id"], reviewer=reviewer, verdict=verdict, note=note,
                    amount_eur=amount if verdict == "covered" else None,
                    pipeline_decision=d["decision"], pipeline_route=d["route"]))
                st.success("Review saved.")
            except ValidationError as e:
                st.error("Not saved: " + "; ".join(err["msg"] for err in e.errors()))


def dashboard_tab() -> None:
    m, dev, pert, vision = (_json(n) for n in ("metrics.json", "metrics-dev.json",
                                               "perturbations-test-split.json", "vision-test.json"))
    if not m:
        st.info("No results yet: run `python -m eval.run_eval --pipeline real --split test-split`.")
        return
    st.caption(f"Test split, commit `{m['metadata']['git_commit'][:7]}`, image mode `{m['metadata']['mode']}`. "
               "Files in `results/`.")
    tiles = st.columns(6)
    rt, tr, op = m["routing"], m["traceability"], m["operations"]
    tiles[0].metric("Decision accuracy", f"{rt['decision_accuracy']:.0%}", help=f"{m['n_claims']} held-out claims")
    tiles[1].metric("Route accuracy", f"{rt['route_accuracy']:.0%}")
    tiles[2].metric("Invalid citations", f"{tr['invalid_citation_rate']:.0%}", help="target 0%")
    if pert:
        tiles[3].metric("Robustness", f"{pert['robustness']:.0%}", help=f"{pert['n_perturbed']} perturbed runs")
    if vision:
        tiles[4].metric("Image accuracy", f"{vision['type_accuracy']:.1%}", help=f"{vision['n_images']} photos")
    tiles[5].metric("Latency p50", f"{op['latency_ms']['p50']:.0f} ms", help=f"p95 {op['latency_ms']['p95']:.0f} ms")

    left, right = st.columns(2)
    with left:
        st.subheader("Routes: expected (rows) x predicted")
        st.dataframe([{"expected": k, **v} for k, v in rt["route_confusion"].items()], hide_index=True)
        st.subheader("Fraud at threshold " + str(m["fraud"]["threshold"]))
        cm = m["fraud"]["confusion"]
        st.dataframe([{"": "labelled fraud", "flagged": cm["tp"], "not flagged": cm["fn"]},
                      {"": "labelled not fraud", "flagged": cm["fp"], "not flagged": cm["tn"]}], hide_index=True)
        reviews = review.load()
        st.subheader("Human reviews")
        if reviews:
            counts: dict[str, int] = {}
            for rv in review.latest(reviews).values():
                counts[rv.verdict] = counts.get(rv.verdict, 0) + 1
            st.dataframe([{"final decision": k, "claims": v} for k, v in counts.items()], hide_index=True)
        else:
            st.caption("No review saved yet.")
    with right:
        if vision:
            st.subheader("Image damage-type accuracy by class")
            rows = [{"class": k, "accuracy": v} for k, v in vision["per_class_accuracy"].items()]
            chart = alt.Chart(alt.Data(values=rows)).mark_bar(color=SERIES_1, cornerRadiusEnd=4, size=18).encode(
                x=alt.X("accuracy:Q", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%", grid=True)),
                y=alt.Y("class:N", sort="-x", title=None),
                tooltip=[alt.Tooltip("class:N"), alt.Tooltip("accuracy:Q", format=".1%")])
            st.altair_chart(chart, use_container_width=True)
            st.caption(f"{vision['n_images']} held-out VehiDE photos, model `{vision['metadata']['model']}`.")
    if pert:
        st.subheader("Perturbation benchmark")
        st.dataframe([{"perturbation": k, "kind": v["kind"], "runs": v["runs"], "pass": f"{v['pass_rate']:.0%}",
                       "statuses": ", ".join(f"{s} {n}" for s, n in v["statuses"].items())}
                      for k, v in pert["by_perturbation"].items()], hide_index=True, use_container_width=True)
    if dev:
        st.caption(f"Dev split (4 public cases): decision accuracy {dev['routing']['decision_accuracy']:.0%}, "
                   f"route accuracy {dev['routing']['route_accuracy']:.0%}.")


split = st.sidebar.selectbox("Claims", ["test-split", "synthetic-dataset"],
                             format_func={"test-split": "Test split (16 held-out)",
                                          "synthetic-dataset": "Dev split (4 public)"}.get)
mode, claims, results = run_split(split)
st.sidebar.caption(f"Image analysis: `{mode}`")
st.title("VeriClaim")
review_page, dashboard_page = st.tabs(["Review queue", "Dashboard"])
with review_page:
    review_tab(split, claims, results)
with dashboard_page:
    dashboard_tab()
