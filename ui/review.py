"""Page 1 - claim review: decision banner, evidence / clauses / fraud signals, clickable citations, trace, letter."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st
from ui_data import DECISION_LABEL, ROUTE_LABEL, load_case, load_claim, load_index

BANNER = {  # route -> (streamlit box, icon); the label always says the route in words
    "automatic": (st.success, ":material/check_circle:"),
    "human_review": (st.warning, ":material/person_search:"),
    "fraud_review": (st.error, ":material/policy:"),
}
METHOD_BADGE = {
    "svg_annotation": ("SVG annotation - not computer vision", "orange", ":material/visibility_off:"),
    "vision_model": ("Computer vision", "blue", ":material/visibility:"),
    "ocr": ("OCR", "violet", ":material/document_scanner:"),
    "pdf_text": ("PDF text layer", "gray", None),
    "text_parse": ("Text file", "gray", None),
}
STAGE_ICON = {"ok": "✅ ok", "degraded": "⚠️ degraded", "failed": "❌ failed", "skipped": "⏭️ skipped"}

index = load_index()
labels = {f"{r['claim_id']} - {r['title']}" if r.get("title") else r["claim_id"]: r for r in index}
with st.sidebar:
    group = st.radio("Cases", ["Kit cases", "Demo scenarios"], horizontal=True)
    options = [k for k, r in labels.items() if (r["group"] == "kit") == (group == "Kit cases")] or list(labels)
    row = labels[st.selectbox("Claim", options)]
    if row.get("change"):
        st.caption(f"**Changed:** {row['change']}")
    if row.get("expected"):
        st.caption(f"**Expected:** {row['expected']}")

case = load_case(row["path"])
d, store, trace = case["decision"], case["store"], case["trace"]
evidence = {e["evidence_id"]: e for e in store["evidences"]}
cited = set(d["citations"])

# --- incoming claim (what the pipeline received) ----------------------------------------------------------------
st.title(f"Claim {d['claim_id']}")
incoming = load_claim(row)
if incoming:
    with st.expander(f"Incoming claim - form and {len(incoming['files'])} attachment(s)"):
        st.json({k: v for k, v in incoming["claim"].items() if k != "attachments"}, expanded=True)
        for name, path in incoming["files"]:
            p = Path(path)
            st.markdown(f"**{name}**")
            if not p.is_file():
                st.caption("file not found")
                continue
            data = p.read_bytes()
            if p.suffix.lower() == ".txt":
                st.code(data.decode("utf-8", errors="replace"), language=None)
            elif p.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg"):
                try:
                    st.image(data.decode("utf-8") if p.suffix.lower() == ".svg" else data, width=320)
                except Exception:  # corrupted image: show it as the pipeline saw it, unreadable
                    st.caption(f"cannot be displayed ({len(data)} bytes)")
            else:
                st.caption(f"{p.suffix.lstrip('.').upper() or 'binary'} file, {len(data):,} bytes")

# --- decision banner --------------------------------------------------------------------------------------------
box, icon = BANNER[d["route"]]
box(f"**{DECISION_LABEL[d['decision']]} - {ROUTE_LABEL[d['route']]}**", icon=icon)
m = st.columns(5)
m[0].metric("Fraud score", f"{d['fraud_score']:.2f}", help="Review priority, never proof of fraud (C-04)")
m[1].metric("Fraud risk", d["fraud_risk"])
m[2].metric("Eligible amount", "-" if d["eligible_amount_eur"] is None else f"{d['eligible_amount_eur']:g} EUR")
m[3].metric("Confidence", f"{d['confidence']:.2f}")
m[4].metric("Citations", len(d["citations"]), help="Every one checked by the citation validator")
if d["error_states"]:
    with st.container(horizontal=True):
        for s in d["error_states"]:
            st.badge(s, color="orange", icon=":material/error:")
en, fr = st.tabs(["Explanation", "Explication (FR)"])
en.write(d["explanation"])
fr.write(d["explanation_fr"])

# --- citations: click one to inspect it -------------------------------------------------------------------------
focus = st.pills("Citations - click one to inspect it", d["citations"], key=f"cite-{d['claim_id']}")
if focus:
    with st.container(border=True):
        e = evidence.get(focus) or next((x for x in store["evidences"]
                                         if x["attributes"].get("clause_id") == focus), None)
        if e:
            st.markdown(f"**`{focus}`** - {e['claim']}")
            st.caption(f"{e['source_type']} · {e['method']} · confidence {e['confidence']} · {e['source_ref']} · "
                       f"produced by {e['produced_by']}")
        used_by = [r["rule_id"] for r in d["reasons"] if focus in r["evidence_ids"] + r["clause_ids"]]
        st.caption(f"Used by: {', '.join(used_by) or '-'}")
with st.expander("Reasons (rule, statement, citations)"):
    st.dataframe(pd.DataFrame([{"rule": r["rule_id"], "statement": r["statement"],
                                "evidence": ", ".join(r["evidence_ids"]), "clauses": ", ".join(r["clause_ids"])}
                               for r in d["reasons"]]), hide_index=True, width="stretch")


def _badges(e: dict) -> None:
    with st.container(horizontal=True):
        if focus and focus in (e["evidence_id"], e["attributes"].get("clause_id")):
            st.badge("selected", color="violet", icon=":material/my_location:")
        if e["evidence_id"] in cited or (e["attributes"].get("clause_id") or "") in cited:
            st.badge("cited", color="green", icon=":material/link:")
        if b := METHOD_BADGE.get(e["method"]):
            st.badge(b[0], color=b[1], icon=b[2])
        if e["attributes"].get("readable") is False or e["attributes"].get("quality_ok") is False:
            st.badge("unusable", color="red", icon=":material/block:")


# --- three columns ----------------------------------------------------------------------------------------------
col_e, col_c, col_f = st.columns(3, gap="medium")
facts = [e for e in store["evidences"] if e["source_type"] != "contract"]
facts.sort(key=lambda e: (e["evidence_id"] not in cited, e["evidence_id"]))
with col_e:
    st.subheader(f"Evidence ({len(facts)})")
    for e in facts:
        with st.container(border=True):
            st.markdown(f"`{e['evidence_id']}`")
            _badges(e)
            st.write(e["claim"])
            st.caption(f"{e['source_type']} · {e['method']} · confidence {e['confidence']}")
            if e["evidence_id"] == focus:
                st.json(e["attributes"], expanded=False)

with col_c:
    clauses = [e for e in store["evidences"] if e["source_type"] == "contract"]
    st.subheader(f"Contract clauses ({len(clauses)})")
    for e in clauses:
        a = e["attributes"]
        with st.container(border=True):
            st.markdown(f"**{a['clause_id']}** - {a.get('title', '')}  \n`{e['evidence_id']}`")
            _badges(e)
            st.write(a.get("text", e["claim"]))
            st.caption("Retrieved for: " + ", ".join(f"{n} (BM25 {a.get('bm25_scores', {}).get(n, 0):.1f})"
                                                     for n in a.get("needs", [])))

with col_f:
    fa = store["fraud"]
    th = fa.get("thresholds", {})
    st.subheader(f"Fraud signals ({len(fa['signal_details'])})")
    st.progress(min(1.0, fa["score"]), text=f"Score {fa['score']:.2f} · medium >= {th.get('medium', '-')} · "
                f"review >= {th.get('high', '-')} · {'assessable' if fa['assessable'] else 'not assessable'}")
    for s in fa["signal_details"]:
        with st.container(border=True):
            st.markdown(f"**{s['signal_id']}**  \nweight {s['weight']} × strength {s['strength']} = "
                        f"**{s['contribution']:.2f}**")
            st.write(s["description"])
            st.caption("Evidence: " + ", ".join(f"`{i}`" for i in s["evidence_ids"]))
    if not fa["signal_details"]:
        st.caption("No fraud signal.")
    issues = store["consistency"]["issue_details"]
    st.markdown(f"**Consistency: {store['consistency']['status']}** ({len(issues)} issue(s))")
    for i in issues:
        st.caption(f"{'🔴' if i['materiality'] == 'material' else '⚪'} {i['kind']} ({i['materiality']}): "
                   f"{i['description']}")

# --- trace timeline ---------------------------------------------------------------------------------------------
st.subheader("Trace")
stages = pd.DataFrame([{"#": n + 1, "stage": s["stage"], "status": STAGE_ICON.get(s["status"], s["status"]),
                        "error state": s.get("error_state") or "", "attachment": s.get("attachment_id") or "",
                        "duration (ms)": s.get("duration_ms") or 0.0, "message": s["message"]}
                       for n, s in enumerate(trace["stages"])])
st.caption(f"{len(stages)} stages · total {trace['total_ms']:.0f} ms · LLM calls {trace['llm']['calls']} · "
           f"cost {trace['cost_eur']:.2f} EUR · citation checks {sum(trace['validation']['checks'].values())}")
st.dataframe(stages, hide_index=True, width="stretch", column_config={
    "duration (ms)": st.column_config.ProgressColumn(format="%.1f", min_value=0.0,
                                                     max_value=float(max(stages["duration (ms)"].max(), 1.0)))})

# --- letter -----------------------------------------------------------------------------------------------------
st.subheader("Draft letter (FR)")
if case["letter"]:
    with st.container(border=True):
        st.markdown(case["letter"])
    st.download_button("Download letter", case["letter"], file_name=f"lettre-{d['claim_id']}.md",
                       mime="text/markdown")
else:
    st.caption("No letter for this case (run ui/precompute.py).")
