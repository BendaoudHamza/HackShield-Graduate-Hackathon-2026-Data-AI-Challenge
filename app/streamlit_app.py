r"""VeriClaim demo: one claim through the pipeline, in the order of the official demo format.

Launch from the repository root with the project venv (see docs/run.md):
    .\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py      (Windows)
    .venv/bin/python -m streamlit run app/streamlit_app.py               (macOS/Linux)
Runs locally on CPU (vision included); nothing is written to data/ or results/.
"""

import json
from pathlib import Path

import demo  # app/demo.py (also puts the repo root on sys.path)
import pandas as pd
import streamlit as st

st.set_page_config(page_title="VeriClaim demo", page_icon=":material/verified_user:", layout="wide")

STATUS_BADGE = {
    "ok": ":green-badge[:material/check: ok]",
    "skipped": ":gray-badge[skipped]",
    "failed": ":red-badge[:material/error: failed]",
    "partial": ":orange-badge[partial]",
    "vision_model_unavailable": ":orange-badge[:material/visibility_off: vision model unavailable]",
}
DECISION_TEXT = {
    "covered": ":green[:material/check_circle: Covered]",
    "not_covered": ":gray[:material/block: Not covered]",
    "undetermined": ":orange[:material/help: Undetermined]",
}
ROUTE_TEXT = {
    "automatic": ":green[:material/bolt: Automatic]",
    "human_review": ":orange[:material/person_search: Human review]",
    "fraud_review": ":red[:material/gpp_maybe: Fraud review]",
}
CARD_MIN_WIDTH = 340  # grids drop to one column below this width (about 800 px windows)
RISK_BADGE = {
    "low": ":green-badge[low]",
    "medium": ":orange-badge[medium]",
    "high": ":red-badge[high]",
    "unknown": ":gray-badge[unknown]",
}
DEGRADE_KEYS = {k: f"degrade_{k}" for k in demo.DEGRADATIONS}


@st.cache_resource(show_spinner="Loading vision model...")
def warm_vision() -> dict:
    """Load the YOLO model and run one dummy CPU inference once per server, so claims run warm."""
    return demo.vision.warm_up()


@st.cache_data(max_entries=64, show_spinner="Running the pipeline...")
def cached_run(key: str, options: tuple[str, ...], llm: bool = False) -> dict:
    """Pipeline result for a claim, degradation options and writer switch (cached per server)."""
    return demo.run_demo(key, options, llm=llm)


@st.cache_data(max_entries=8)
def cached_catalog() -> list[dict]:
    """The claim picker entries (cached)."""
    return [{"key": c.key, "label": c.label, "group": c.group} for c in demo.catalog()]


def badge(mapping: dict[str, str], value: str | None) -> str:
    """Streamlit badge markup for a value, gray if the value is not in the mapping."""
    return mapping.get(value or "", f":gray-badge[{value}]")


def fmt_eur(v: float | None) -> str:
    """Amount as '1 550.00 EUR', '-' when missing."""
    return "-" if v is None else f"{v:,.2f} EUR".replace(",", " ")


def writer_badge(writer: dict) -> str:
    """Validator badge for the optional LLM writer: accepted / regenerated N times / fell back."""
    if writer.get("outcome") == "accepted":
        n = writer.get("regenerations", 0)
        return ":green-badge[accepted]" if n == 0 else f":green-badge[accepted, regenerated {n} time(s)]"
    if writer.get("outcome") == "fallback":
        return ":orange-badge[fell back to the template]"
    return ":gray-badge[writer off]"


def writer_view(result: dict, template: str) -> None:
    """Template explanation and validated LLM explanation side by side (the decision is the same)."""
    writer = result.get("writer") or {}
    left, right = st.columns(2)
    with left:
        st.caption("Template (canonical, deterministic)")
        st.markdown(template)
    with right:
        st.caption(f"{writer.get('model') or 'LLM'} (local, CPU) behind the citation validator")
        st.markdown(
            f"{writer_badge(writer)} :gray-badge[{writer.get('latency_ms', 0) / 1000:.1f} s] "
            f":gray-badge[{writer.get('attempts', 0)} attempt(s)]"
        )
        if result.get("explanation_natural"):
            st.markdown(result["explanation_natural"])
            with st.expander("Draft letter (LLM, for human review)"):
                st.markdown(result.get("letter_natural") or "")
        else:
            st.info(f"Template text used: {writer.get('reason') or 'no validated LLM text'}.")
        rejected = [r for attempt in writer.get("reasons", []) for r in attempt]
        if rejected:
            with st.expander(f"Validator rejections ({len(rejected)})"):
                st.markdown("\n".join(f"- {r}" for r in rejected))


# ---------------------------------------------------------------- sidebar

vision_state = warm_vision()
claims = cached_catalog()
labels = {c["key"]: f"{c['group']} · {c['label']}" for c in claims}
with st.sidebar:
    st.header("VeriClaim", divider="gray")
    claim_key = st.selectbox(
        "Claim",
        list(labels),
        format_func=labels.get,
        key="claim_key",
        help="Dev claims, hidden v2 claims and VehiDE photo claims (photos need the VehiDE download).",
    )
    st.subheader("Degrade this claim")
    st.caption("Runs on a perturbed temporary copy; the original files are never modified.")
    options = tuple(k for k, text in demo.DEGRADATIONS.items() if st.toggle(text, key=DEGRADE_KEYS[k]))
    st.subheader("Explanation writer")
    use_llm = st.toggle(
        "Natural-language explanation (Qwen2.5, local)",
        key="llm_writer",
        help="Optional. A local LLM (Ollama, CPU) rewrites the final decision into plain language, behind "
        "the citation validator. It never changes the decision. Needs `ollama serve` with qwen2.5:3b; "
        "about 40 s per attempt on CPU.",
    )
    st.divider()
    if vision_state.get("status") == "ready":
        load_s, warm_ms = vision_state.get("load_ms", 0) / 1000, vision_state.get("warmup_ms", 0)
        st.caption(
            f":material/visibility: Vision model ready on {vision_state['device']} "
            f"(load {load_s:.1f} s, warm-up {warm_ms:.0f} ms)"
        )
    else:
        st.caption(f":material/visibility_off: Vision model unavailable: {vision_state.get('reason', '-')}")
    st.caption(
        "Local, CPU only, 0 EUR API cost. Synthetic claims; photo claims use VehiDE test photos "
        "with the plate stamp blurred."
    )

result = cached_run(claim_key, options, use_llm)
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
    intake_grid = st.grid(2, min_column_width=CARD_MIN_WIDTH, gap="medium")
    with intake_grid.cell():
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
    with intake_grid.cell():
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
                    st.image(att["text"], width="stretch", alt=f"Damage illustration {att['name']}")
                elif att["suffix"] in demo.RASTER_EXT and att["data"]:
                    ev = next(
                        (e for e in store["evidences"] if e.get("source_ref", "").startswith(att["name"])),
                        None,
                    )
                    attrs = (ev or {}).get("attributes", {})
                    detections = attrs.get("detections") or []
                    st.image(
                        demo.draw_detections(att["data"], detections),
                        width="stretch",
                        alt=f"Damage photo {att['name']} with {len(detections)} detected regions",
                    )
                    if ev is None:
                        st.caption("Not analysed: no vision evidence for this photo.")
                    else:
                        st.markdown(
                            f":gray-badge[{attrs.get('method')}] "
                            f":blue-badge[severity {attrs.get('severity')}] "
                            f":gray-badge[{attrs.get('n_regions', 0)} regions] "
                            f":gray-badge[{attrs.get('total_damage_area_pct', 0)} % of photo]"
                        )
                        if detections:
                            st.table(
                                pd.DataFrame(
                                    [
                                        {
                                            "Damage": d["class"],
                                            "Confidence": f"{d['confidence']:.2f}",
                                            "Area of photo": f"{d['area_pct']:.1f} %",
                                        }
                                        for d in detections
                                    ]
                                ),
                                hide_index=True,
                                alt="Damage regions detected on the photo",
                            )
                            st.caption(
                                f"Largest box in the {attrs.get('image_region')} of the photo "
                                "(a position in the photo, not a car part: VehiDE has no part labels)."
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
    agent_grid = st.grid(2, min_column_width=CARD_MIN_WIDTH, border=True)
    for name in ["form", "document", "image", "policy"]:
        a = agents.get(name)
        evs = demo.agent_evidences(store, name)
        with agent_grid.cell():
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
        f"device: {vision.get('device', 'cpu')} · used: {vision.get('vision_model_used')} · "
        f"unavailable: {vision.get('vision_model_unavailable', False)} · "
        f"SVG fallback used: {vision.get('fallback_used')}"
    )
    timing = vision.get("timing") or {}
    if timing:
        per_image = ", ".join(f"{n} {ms:.0f} ms" for n, ms in timing.get("inference_ms", {}).items())
        st.caption(
            f"Vision timing: model load in this run {timing.get('model_load_ms', 0):.0f} ms "
            f"({'preloaded at app start' if timing.get('model_preloaded') else 'cold start'}) · "
            f"inference {per_image}"
        )

    # ------------------------------------------------------------ 3. EvidenceStore
    st.header("3. EvidenceStore", divider="gray", anchor=False)
    cited = set(decision["citations"])
    df = pd.DataFrame(
        [
            {
                "Evidence ID": e["evidence_id"],
                "Source": e["source_type"],
                "Claim": e["claim"],
                "Conf.": f"{e['confidence']:.2f}",
                "Decision": "selected"
                if e["evidence_id"] == selected_citation
                else "cited"
                if e["evidence_id"] in cited
                else "",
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
        f":gray-badge[{int((df['Decision'] != '').sum())} cited by the decision]"
    )
    if result["schema_error"]:
        st.error(result["schema_error"])
    styled = df.style.apply(
        lambda row: [
            "background-color: rgba(244, 114, 48, 0.22)" if row["Decision"] == "selected" else "" for _ in row
        ],
        axis=1,
    )
    with st.container(height=560):
        st.table(
            styled,
            hide_index=True,
            alt="Evidences in the store: id, source, finding, confidence and whether the decision cites it",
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
    risk_grid = st.grid(2, min_column_width=CARD_MIN_WIDTH, border=True)
    with risk_grid.cell():
        cons = store["consistency"]
        st.markdown(f"#### Consistency: `{cons['status']}`")
        if cons["issues"]:
            for issue in cons["issues"]:
                st.markdown(f"- {issue}")
        else:
            st.caption("No cross-source issue.")
    with risk_grid.cell():
        score = decision["fraud_score"]
        low, high = demo.FRAUD_THRESHOLDS
        st.markdown(f"#### Fraud score: {score:.2f} {badge(RISK_BADGE, decision['fraud_risk'])}")
        st.echarts_chart(
            {
                "grid": {"left": 8, "right": 40, "top": 8, "bottom": 8, "containLabel": True},
                "xAxis": {"type": "value", "min": 0, "max": 1, "interval": 0.25},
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
                            "silent": True,
                            "label": {"show": False},
                            "lineStyle": {"type": "dashed"},
                            "data": [{"xAxis": low}, {"xAxis": high}],
                        },
                    }
                ],
            },
            height=90,
            key=f"fraud_{citation_key}",
            alt=f"Fraud score {score:.2f} against thresholds {low} (medium) and {high} (high)",
        )
        st.markdown(
            f":green-badge[low < {low}] :orange-badge[medium {low} to {high}] :red-badge[high ≥ {high}] "
            ":gray-badge[unknown: required evidence missing]"
        )
        st.caption("Dashed lines mark the two thresholds.")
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
        outcome = st.grid(2, min_column_width=260)
        with outcome.cell():
            st.caption("Decision")
            st.markdown(f"### {DECISION_TEXT.get(decision['decision'], decision['decision'])}")
        with outcome.cell():
            st.caption("Route")
            st.markdown(f"### {ROUTE_TEXT.get(decision['route'], decision['route'])}")
        amounts = st.grid(2, min_column_width=200)
        amounts.metric("Eligible amount", fmt_eur(decision["eligible_amount_eur"]), border=True)
        amounts.metric("Confidence", f"{decision['confidence']:.2f}", border=True)
        st.markdown(
            f":blue-badge[rule {decision['rule_fired']}] {badge(RISK_BADGE, decision['fraud_risk'])}"
            + "".join(f" :red-badge[{s}]" for s in decision["error_states"])
        )
        if use_llm:
            writer_view(result, decision["explanation"])
        else:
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
    support = demo.citation_support(store, decision)
    st.markdown(
        (
            ":green-badge[:material/check: citations valid]"
            if valid
            else ":red-badge[:material/close: citations invalid]"
        )
        + f" :gray-badge[{val['regenerations']} regenerations]"
        + (" :red-badge[forced human review]" if val["forced_review"] else " :gray-badge[no forced review]")
        + (
            " :green-badge[:material/link: citations support the conclusion]"
            if support["supported"]
            else " :orange-badge[:material/link_off: citations do not fully support the conclusion]"
        )
    )
    if not support["supported"]:
        st.caption(
            f"Unsupported: {', '.join(support['unsupported_citations']) or '-'} · "
            f"missing: {', '.join(support['missing_required']) or '-'}"
        )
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
    with st.container(border=True):
        st.markdown(demo.letter_markdown(result["letter"]))
    st.subheader("Trace timeline", anchor=False)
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
    st.caption(f"Total {trace['total_duration_ms']:.1f} ms on CPU · {len(trace.get('errors', []))} errors")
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
