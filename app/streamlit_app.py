"""VeriClaim demo: one claim through the pipeline, in the order of the official demo format.

Launch from the repository root:  streamlit run app/streamlit_app.py
Runs locally on CPU; nothing is written to data/ or results/ (degraded claims use a temp copy).
"""

import json
from pathlib import Path

import demo  # app/demo.py (also puts the repo root on sys.path)
import pandas as pd
import streamlit as st

st.set_page_config(page_title="VeriClaim demo", page_icon=":material/verified_user:", layout="wide")

ROUTE_BADGE = {
    "automatic": ":green-badge[:material/check_circle: automatic]",
    "human_review": ":orange-badge[:material/person_search: human review]",
    "fraud_review": ":red-badge[:material/gpp_maybe: fraud review]",
}
DECISION_BADGE = {
    "covered": ":green-badge[covered]",
    "not_covered": ":gray-badge[not covered]",
    "undetermined": ":orange-badge[undetermined]",
}
STATUS_BADGE = {
    "ok": ":green-badge[:material/check: ok]",
    "skipped": ":gray-badge[skipped]",
    "failed": ":red-badge[:material/error: failed]",
    "partial": ":orange-badge[partial]",
}
RISK_BADGE = {
    "low": ":green-badge[low]",
    "medium": ":orange-badge[medium]",
    "high": ":red-badge[high]",
    "unknown": ":gray-badge[unknown]",
}
DEGRADE_KEYS = {k: f"degrade_{k}" for k in demo.DEGRADATIONS}


@st.cache_data(max_entries=64, show_spinner="Running the pipeline...")
def cached_run(key: str, options: tuple[str, ...]) -> dict:
    return demo.run_demo(key, options)


@st.cache_data(max_entries=8)
def cached_catalog() -> list[dict]:
    return [{"key": c.key, "label": c.label, "group": c.group} for c in demo.catalog()]


def badge(mapping: dict[str, str], value: str | None) -> str:
    return mapping.get(value or "", f":gray-badge[{value}]")


def fmt_eur(v: float | None) -> str:
    return "-" if v is None else f"{v:,.2f} EUR".replace(",", " ")


# ---------------------------------------------------------------- sidebar

claims = cached_catalog()
labels = {c["key"]: f"{c['group']} · {c['label']}" for c in claims}
with st.sidebar:
    st.header("VeriClaim", divider="gray")
    claim_key = st.selectbox(
        "Claim",
        list(labels),
        format_func=labels.get,
        key="claim_key",
        help="Dev claims and hidden v2 claims.",
    )
    st.subheader("Degrade this claim")
    st.caption("Runs on a perturbed temporary copy; the original files are never modified.")
    options = tuple(k for k, text in demo.DEGRADATIONS.items() if st.toggle(text, key=DEGRADE_KEYS[k]))
    st.divider()
    st.caption("Local, CPU only, 0 EUR API cost. Synthetic data only.")

result = cached_run(claim_key, options)
decision, store, trace = result["decision"], result["store"], result["trace"]
evidence_by_id = {e["evidence_id"]: e for e in store["evidences"]}
citation_key = f"citation_{claim_key}_{'-'.join(options) or 'clean'}"
selected_citation = st.session_state.get(citation_key)

st.title("VeriClaim", anchor=False)
st.caption(
    "Explainable car-insurance claim decisions: specialists → EvidenceStore → blind arbiter → validator"
)

walkthrough, evaluation = st.tabs(
    [":material/fact_check: Claim walkthrough", ":material/monitoring: Evaluation"]
)

with walkthrough:
    # ------------------------------------------------------------ 1. incoming claim
    st.header("1. Incoming claim", divider="gray", anchor=False)
    if result["degradations"]:
        st.warning(
            "\n".join(f"- {n}" for n in result["degradations"]),
            title="Degraded copy",
            icon=":material/science:",
        )
    record = result["record"] or {}
    form_col, att_col = st.columns([2, 3])
    with form_col:
        st.subheader("Form fields", anchor=False)
        incident = record.get("incident", {}) if isinstance(record.get("incident"), dict) else {}
        policy = record.get("policy") if isinstance(record.get("policy"), dict) else {}
        fields = {
            "Claim ID": record.get("claim_id", "-"),
            "Declared at": record.get("declared_at", "-"),
            "Incident date": incident.get("date", "-"),
            "Incident type": incident.get("type", "-"),
            "Description": incident.get("description", "-"),
            "Location": incident.get("location", "-"),
            "Declared amount": fmt_eur(
                record.get("estimated_amount_eur", incident.get("estimated_amount_eur"))
            ),
            "Policy": record.get("policy_id") or policy.get("policy_id", "-"),
            "Reported by": record.get("reported_by", "-"),
            "Source format": trace.get("source_format") or "-",
        }
        st.table(
            {k: str(v) for k, v in fields.items() if v not in (None, "-")},
            border="horizontal",
            alt="Claim form fields as declared",
        )
        expected = result["expected"]
        if expected:
            st.caption(
                f"Expected label: **{expected['coverage_decision']}** / **{expected['route']}** / fraud "
                f"**{expected['fraud_risk']}**, citations {', '.join(expected['required_citations'])}"
            )
        with st.expander("Raw claim record (JSON)"):
            st.json(record)
    with att_col:
        st.subheader("Attachments", anchor=False)
        atts = result["attachments"]
        if not atts:
            st.info("No attachment.")
        for att in atts:
            with st.container(border=True):
                st.markdown(f"**{att['name']}** · {att['kind']}")
                if not att["exists"]:
                    st.error("File missing.", icon=":material/broken_image:")
                    continue
                if att["suffix"] == ".svg" and not att.get("binary"):
                    st.image(att["text"], width=360, alt=f"Damage illustration {att['name']}")
                elif att["suffix"] in demo.RASTER_EXT and att["data"]:
                    ev = next(
                        (e for e in store["evidences"] if e.get("source_ref", "").startswith(att["name"])),
                        None,
                    )
                    detections = (ev or {}).get("attributes", {}).get("detections") or []
                    shown = demo.draw_detections(att["data"], detections) if detections else att["data"]
                    st.image(
                        shown,
                        width=480,
                        caption=f"{len(detections)} vision-model boxes" if detections else None,
                        alt=f"Damage photo {att['name']}",
                    )
                elif att["text"] is not None and not att.get("binary"):
                    st.code(att["text"], language=None)
                else:
                    st.warning(f"Unreadable content ({att.get('size', 0)} bytes).", icon=":material/report:")
                if att.get("issue"):
                    st.caption(f"Intake: {att['issue']}")

    # ------------------------------------------------------------ 2. specialists
    st.header("2. Specialist outputs", divider="gray", anchor=False)
    agents = {a["agent"]: a for a in trace.get("agents", [])}
    cols = st.columns(2)
    for i, name in enumerate(["form", "document", "image", "policy"]):
        a = agents.get(name)
        evs = demo.agent_evidences(store, name)
        with cols[i % 2].container(border=True, height="stretch"):
            st.markdown(f"#### {name.capitalize()} agent")
            if a is None:
                st.markdown(":gray-badge[not run]")
                continue
            st.markdown(
                f"{badge(STATUS_BADGE, a['status'])} :gray-badge[:material/timer: {a['duration_ms']:.2f} ms] "
                f"&nbsp; {demo.agent_method(name, evs)}"
            )
            st.caption(a.get("detail") or "")
            for e in evs:
                st.markdown(f"`{e['evidence_id']}` {e['claim']} · conf {e['confidence']:.2f}")
            for err in a.get("errors", []):
                st.error(f"{err['state']}: {err['detail']}", icon=":material/error:")
    vision = trace.get("vision", {})
    st.caption(
        f"Vision model file present: {vision.get('model_file_present')} · "
        f"used: {vision.get('vision_model_used')} · SVG fallback used: {vision.get('fallback_used')}"
    )

    # ------------------------------------------------------------ 3. EvidenceStore
    st.header("3. EvidenceStore", divider="gray", anchor=False)
    cited = set(decision["citations"])
    df = pd.DataFrame(
        [
            {
                "evidence_id": e["evidence_id"],
                "source_type": e["source_type"],
                "claim": e["claim"],
                "confidence": e["confidence"],
                "cited": e["evidence_id"] in cited,
                "selected": e["evidence_id"] == selected_citation,
            }
            for e in store["evidences"]
        ]
    )
    schema_badge = (
        ":green-badge[:material/verified: schema valid]"
        if result["schema_valid"]
        else ":red-badge[:material/error: schema invalid]"
    )
    st.markdown(
        f"{schema_badge} :gray-badge[{len(df)} evidences] "
        f":gray-badge[{int(df['cited'].sum())} cited by the decision]"
    )
    if result["schema_error"]:
        st.error(result["schema_error"])
    styled = df.style.apply(
        lambda row: ["background-color: rgba(244, 114, 48, 0.18)" if row["selected"] else "" for _ in row],
        axis=1,
    )
    st.dataframe(
        styled,
        hide_index=True,
        column_config={
            "evidence_id": st.column_config.TextColumn("Evidence ID", pinned=True),
            "source_type": st.column_config.TextColumn("Source"),
            "claim": st.column_config.TextColumn("Claim", width="large"),
            "confidence": st.column_config.ProgressColumn(
                "Confidence", min_value=0, max_value=1, format="%.2f"
            ),
            "cited": st.column_config.CheckboxColumn("Cited"),
            "selected": st.column_config.CheckboxColumn("Selected citation"),
        },
        alt="Evidences in the store, with their source, confidence and whether the decision cites them",
    )
    if store.get("errors"):
        st.error(
            "\n".join(f"- `{e['state']}` {e['detail']}" for e in store["errors"]),
            title="Error states carried to the arbiter",
        )
    with st.expander("Raw evidence-store.json"):
        st.json(store, expanded=1)

    # ------------------------------------------------------------ 4. consistency and fraud
    st.header("4. Consistency and fraud score", divider="gray", anchor=False)
    st.info(
        "Fraud signals are risk indicators, not proof of fraud. A high score routes the claim to a human.",
        icon=":material/info:",
    )
    cons_col, fraud_col = st.columns(2)
    with cons_col, st.container(border=True, height="stretch"):
        cons = store["consistency"]
        st.markdown(f"#### Consistency: `{cons['status']}`")
        if cons["issues"]:
            for issue in cons["issues"]:
                st.markdown(f"- {issue}")
        else:
            st.caption("No cross-source issue.")
    with fraud_col, st.container(border=True, height="stretch"):
        score = decision["fraud_score"]
        low, high = demo.FRAUD_THRESHOLDS
        st.markdown(f"#### Fraud score: {score:.2f} {badge(RISK_BADGE, decision['fraud_risk'])}")
        st.echarts_chart(
            {
                "grid": {"left": 8, "right": 24, "top": 24, "bottom": 24, "containLabel": True},
                "xAxis": {"type": "value", "min": 0, "max": 1},
                "yAxis": {"type": "category", "data": ["score"], "axisLabel": {"show": False}},
                "series": [
                    {
                        "type": "bar",
                        "data": [round(score, 2)],
                        "barWidth": 18,
                        "itemStyle": {"borderRadius": 4},
                        "label": {"show": True, "position": "right"},
                        "markLine": {
                            "symbol": "none",
                            "lineStyle": {"type": "dashed"},
                            "data": [
                                {"xAxis": low, "label": {"formatter": f"{low} medium"}},
                                {"xAxis": high, "label": {"formatter": f"{high} high"}},
                            ],
                        },
                    }
                ],
            },
            height=120,
            key=f"fraud_{citation_key}",
            alt=f"Fraud score {score:.2f} against thresholds {low} (medium) and {high} (high)",
        )
        st.caption(f"Bands: low < {low} ≤ medium < {high} ≤ high. Unknown when required evidence is missing.")
    signals = decision["fraud_signals"]
    if signals:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "signal": s["name"],
                        "weight": s["weight"],
                        "description": s["description"],
                        "evidence": s["evidence_ids"],
                    }
                    for s in signals
                ]
            ),
            hide_index=True,
            column_config={
                "weight": st.column_config.NumberColumn("Weight", format="+%.2f"),
                "evidence": st.column_config.ListColumn("Evidence IDs"),
                "description": st.column_config.TextColumn("Description", width="large"),
            },
            alt="Fraud signals with their weight, description and supporting evidence IDs",
        )
    else:
        st.caption("No fraud signal fired.")

    # ------------------------------------------------------------ 5. decision
    st.header("5. Decision", divider="gray", anchor=False)
    with st.container(border=True):
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Decision", decision["decision"].replace("_", " "))
        m2.metric("Route", decision["route"].replace("_", " "))
        m3.metric("Eligible amount", fmt_eur(decision["eligible_amount_eur"]))
        m4.metric("Confidence", f"{decision['confidence']:.2f}")
        st.markdown(
            f"{badge(DECISION_BADGE, decision['decision'])} {badge(ROUTE_BADGE, decision['route'])} "
            f":blue-badge[rule {decision['rule_fired']}]"
            + "".join(f" :red-badge[{s}]" for s in decision["error_states"])
        )
        st.markdown(decision["explanation"])
        citation = st.pills(
            "Citations (select one to inspect it)", decision["citations"], key=citation_key, width="stretch"
        )
        if citation:
            if citation in evidence_by_id:
                ev = evidence_by_id[citation]
                st.success(
                    ev["claim"], title=f"{citation} · {ev['source_type']} · {ev.get('source_ref', '')}"
                )
                st.caption("Highlighted in the EvidenceStore table above.")
                st.json(ev, expanded=False)
            elif citation in result["clauses"]:
                clause = result["clauses"][citation]
                st.success(clause["text"], title=f"{citation} · {clause['title']}")
            else:
                st.error(f"{citation} is neither an evidence nor a clause.")

    # ------------------------------------------------------------ 6. validator
    st.header("6. Citation validator", divider="gray", anchor=False)
    val = trace["validation"]
    reports = val.get("reports", [])
    valid = bool(reports) and reports[-1]["valid"]
    v1, v2, v3 = st.columns(3)
    v1.metric("Final citations valid", "yes" if valid else "no")
    v2.metric("Regenerations", val["regenerations"])
    v3.metric("Forced human review", "yes" if val["forced_review"] else "no")
    problems = {k: v for r in reports for k, v in r.items() if k != "valid" and v}
    if problems:
        st.error(json.dumps(problems, indent=1), title="Validator findings")
    else:
        st.caption(
            "Every cited evidence exists in the store, every clause exists, and required clauses are cited."
        )

    # ------------------------------------------------------------ 7. blind arbiter
    st.header("7. Blind arbiter proof", divider="gray", anchor=False)
    st.caption(
        "Re-runs the arbiter and validator from a copy of evidence-store.json alone, in an empty temp "
        "folder, with every file open blocked. The decision must be identical."
    )
    proofs = st.session_state.setdefault("blind_proofs", {})
    if st.button("Run the blind arbiter proof", icon=":material/visibility_off:", key="blind_proof"):
        proofs[citation_key] = demo.blind_arbiter_proof(store, decision)
    proof = proofs.get(citation_key)
    if proof:
        if proof["identical"]:
            st.success(
                f"Identical decision ({proof['decision']['decision']} / {proof['decision']['route']}). "
                f"Folder contents: {', '.join(proof['folder_contents'])}. "
                f"File opens attempted during the decision: {len(proof['file_access_attempts'])}.",
                title="Blind arbiter: same decision",
                icon=":material/verified:",
            )
        else:
            st.error(json.dumps(proof["diff"] or proof["error"], indent=1), title="Blind arbiter differs")

    # ------------------------------------------------------------ 8. letter and trace
    st.header("8. Draft letter and trace", divider="gray", anchor=False)
    letter_col, trace_col = st.columns([3, 2])
    with letter_col, st.container(border=True):
        st.markdown(result["letter"] or "_No letter written._")
    with trace_col:
        steps = trace["steps"]
        offsets, start = [], 0.0
        for s in steps:
            offsets.append(round(start, 3))
            start += s["duration_ms"]
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "grid": {"left": 8, "right": 16, "top": 8, "bottom": 24, "containLabel": True},
                "xAxis": {"type": "value", "name": "ms", "nameLocation": "end"},
                "yAxis": {"type": "category", "inverse": True, "data": [s["name"] for s in steps]},
                "series": [
                    {
                        "type": "bar",
                        "stack": "t",
                        "data": offsets,
                        "itemStyle": {"color": "transparent"},
                        "tooltip": {"show": False},
                        "silent": True,
                    },
                    {
                        "type": "bar",
                        "stack": "t",
                        "name": "duration ms",
                        "data": [s["duration_ms"] for s in steps],
                        "itemStyle": {"borderRadius": 4},
                    },
                ],
            },
            height=360,
            key=f"trace_{citation_key}",
            alt=f"Pipeline steps in execution order; total {trace['total_duration_ms']:.1f} ms",
        )
        st.caption(
            f"Total {trace['total_duration_ms']:.1f} ms on CPU · {len(trace.get('errors', []))} errors"
        )
        st.dataframe(
            pd.DataFrame(steps)[["name", "status", "duration_ms", "detail"]],
            hide_index=True,
            column_config={"duration_ms": st.column_config.NumberColumn("ms", format="%.2f")},
            alt="Each pipeline step with its status, duration and detail",
        )

with evaluation:
    metrics_md = demo.RESULTS_DIR / "metrics.md"
    if not metrics_md.is_file():
        st.info("results/metrics.md not found. Run `python -m vericlaim evaluate` first.")
    else:
        for kind, text, path in demo.split_markdown_images(metrics_md.read_text(encoding="utf-8")):
            if kind == "md":
                st.markdown(text)
            elif path is not None and Path(path).is_file():
                st.image(str(path), width=640, alt=text)
