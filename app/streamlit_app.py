"""VeriClaim demo UI - Team DAIA.  Run:  streamlit run app/streamlit_app.py"""
import copy
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import streamlit as st  # noqa: E402

from vericlaim.letter import draft_letter  # noqa: E402
from vericlaim.matrix import render_matrix  # noqa: E402
from vericlaim.pipeline import load_inputs, process_claim  # noqa: E402

DS = ROOT / "data" / "synthetic-dataset"
st.set_page_config(page_title="VeriClaim - Team DAIA", page_icon="🛡️", layout="wide")


@st.cache_resource
def inputs():
    return load_inputs(DS)


claims, policies, clauses = inputs()
by_id = {c["claim_id"]: c for c in claims}
LABELS = {"CLM-SYN-001": "001 - Collision propre (auto)", "CLM-SYN-002": "002 - Devis manquant (revue)",
          "CLM-SYN-003": "003 - Contradictions (revue fraude)", "CLM-SYN-004": "004 - Panne mecanique (exclu)"}

st.title("🛡️ VeriClaim - Team DAIA")
st.caption("Decision explicable et tracable : arbitre aveugle, citations verifiees, humain dans la boucle.")

with st.sidebar:
    cid = st.selectbox("Dossier", list(by_id), format_func=lambda k: LABELS.get(k, k))
    st.subheader("Perturbations (test de robustesse)")
    drop_att = st.checkbox("Retirer toutes les pieces jointes")
    amount_x = st.slider("Multiplier le montant declare", 0.5, 5.0, 1.0, 0.1)
    new_date = st.date_input("Date du sinistre", value=date.fromisoformat(by_id[cid]["incident"]["date"]))

raw = copy.deepcopy(by_id[cid])
raw["incident"]["date"] = new_date.isoformat()
raw["estimated_amount_eur"] = round(raw["estimated_amount_eur"] * amount_x, 2)
if drop_att:
    raw["attachments"] = []

decision, store = process_claim(raw, policies, clauses, DS)

BADGE = {"covered": ("✅ COUVERT", "green"), "not_covered": ("⛔ NON COUVERT", "red"),
         "undetermined": ("🧑‍⚖️ REVUE HUMAINE", "orange")}
label, color = BADGE[decision.decision]
st.markdown(f"## :{color}[{label}]  ·  route : `{decision.route}`  ·  statut : `{decision.status}`")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Risque de fraude", f"{decision.fraud_score:.2f}", decision.fraud_level, delta_color="off", delta_arrow="off")
c2.metric("Confiance", f"{decision.confidence:.2f}")
c3.metric("Montant eligible", "-" if decision.eligible_amount_eur is None else f"{decision.eligible_amount_eur:g} EUR")
c4.metric("Latence", f"{decision.latency_ms} ms")
st.info(decision.explanation)
if decision.what_would_change:
    st.warning("**Ce qui changerait la decision :** " + " ".join(decision.what_would_change))
if decision.errors:
    st.error("Etats d'erreur : " + ", ".join(decision.errors))

if store is None:
    st.stop()
t1, t2, t3, t4, t5, t6 = st.tabs(["Preuves", "Clauses citees", "Matrice", "Fraude", "Lettre", "JSON"])
with t1:
    st.caption("L'arbitre ne lit que ces preuves, jamais les pieces brutes.")
    st.dataframe([{"id": e.evidence_id, "source": e.source_type, "affirmation": e.claim, "confiance": e.confidence,
                   "cite": e.evidence_id in decision.citations} for e in store.evidences], use_container_width=True)
with t2:
    for h in store.clauses:
        cl = clauses.get(h.clause_id)
        mark = "✅ citee" if h.clause_id in decision.citations else "retrouvee"
        with st.expander(f"{h.clause_id} - {h.title}  ({mark}, score BM25 {h.score})"):
            st.write(cl.text)
with t3:
    st.markdown(render_matrix(store))
with t4:
    st.write(f"Score **{store.fraud.score}** ({store.fraud.level}). Un score est un indice de tri, jamais une preuve.")
    for s in store.fraud.signals or ["Aucun signal."]:
        st.write("- " + s)
with t5:
    st.markdown(draft_letter(decision, store, clauses))
with t6:
    st.json(json.loads(decision.model_dump_json()))
    st.download_button("Telecharger la decision (JSON)", decision.model_dump_json(indent=2),
                       file_name=f"{decision.claim_id}.json", mime="application/json")
