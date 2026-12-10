"""VeriClaim demo UI - Team DAIA.  Run:  streamlit run app/streamlit_app.py"""
import copy
import html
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
st.set_page_config(page_title="VeriClaim - Team DAIA", layout="wide", initial_sidebar_state="expanded")

CSS = """
<style>
:root{--ink:#14213D;--paper:#FAFAF7;--card:#FFFFFF;--line:#E4E1D8;--muted:#6B7280;
--ok:#0F5E55;--ok-bg:#E4F0ED;--no:#8A1F3D;--no-bg:#F6E7EB;--rev:#8A5A12;--rev-bg:#FAF0DB;--fr:#283593;--fr-bg:#E8EAF6;}
html,body,[class*="css"]{font-family:"Inter","Segoe UI",system-ui,-apple-system,sans-serif;}
.block-container{padding-top:2.2rem;max-width:1180px;}
#MainMenu,footer{visibility:hidden;}
h1.brand{font-family:Georgia,"Times New Roman",serif !important;font-weight:400 !important;font-size:2.1rem;color:var(--ink);letter-spacing:.01em;margin:0;}
.brand small{font-family:"Inter",sans-serif;font-size:.72rem;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);margin-left:.9rem;}
.tag{color:var(--muted);font-size:.95rem;margin:.2rem 0 1.4rem 0;}
.steps{display:flex;gap:0;margin:0 0 1.6rem 0;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--card);}
.step{flex:1;padding:.7rem .6rem;border-right:1px solid var(--line);font-size:.74rem;color:var(--muted);text-align:center;}
.step:last-child{border-right:none}.step b{display:block;font-size:.66rem;letter-spacing:.14em;color:var(--muted);font-weight:600;margin-bottom:.15rem}
.step.done{color:var(--ink);box-shadow:inset 0 3px 0 var(--ok)}.step.done b{color:var(--ok) !important}.step.fail{background:var(--no-bg);color:var(--no);box-shadow:inset 0 3px 0 var(--no)}.step.fail b{color:var(--no) !important}
.pill{display:inline-block;padding:.38rem .95rem;border-radius:999px;font-size:.82rem;font-weight:600;letter-spacing:.06em;text-transform:uppercase;}
.p-covered{background:var(--ok-bg);color:var(--ok)}.p-not_covered{background:var(--no-bg);color:var(--no)}
.p-human_review{background:var(--rev-bg);color:var(--rev)}.p-fraud_review{background:var(--fr-bg);color:var(--fr)}
.meta{color:var(--muted);font-size:.85rem;margin-left:.9rem}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:.9rem;margin:1.2rem 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.1rem}
.kpi .l{font-size:.68rem;letter-spacing:.14em;text-transform:uppercase;color:var(--muted)}
.kpi .v{font-family:Georgia,serif;font-size:1.9rem;color:var(--ink);line-height:1.25}
.kpi .s{font-size:.78rem;color:var(--muted)}
.gauge{position:relative;height:8px;border-radius:6px;margin:.7rem 0 .3rem 0;background:linear-gradient(90deg,#DDE7E3 0 30%,#F0E2C2 30% 60%,#E7C3C9 60% 100%)}
.gauge i{position:absolute;top:-5px;width:3px;height:18px;background:var(--ink);border-radius:2px}
.gl{display:flex;justify-content:space-between;font-size:.66rem;color:var(--muted)}
.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--ink);border-radius:8px;padding:.9rem 1.1rem;margin:.6rem 0;color:#1F2937}
.note.cf{border-left-color:var(--rev)}.note.err{border-left-color:var(--no)}
.note h5{margin:0 0 .25rem 0;font-size:.68rem;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);font-weight:600}
table.mx{width:100%;border-collapse:collapse;font-size:.88rem;background:var(--card);border:1px solid var(--line);border-radius:10px}
table.mx th{font-size:.66rem;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);text-align:left;padding:.6rem .8rem;border-bottom:1px solid var(--line)}
table.mx td{padding:.6rem .8rem;border-bottom:1px solid #F0EEE7;vertical-align:top}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:.45rem}
.d-OK{background:#2F8F7B}.d-CONFLICT{background:#B3263E}.d-UNKNOWN{background:#C9A227}.d-EXCLUDED{background:#8A8F98}
.sig{font-size:.9rem;padding:.35rem 0;border-bottom:1px solid #F0EEE7}
.cl{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:.8rem 1rem;margin-bottom:.6rem}
.cl .h{font-weight:600;color:var(--ink)}.cl .sc{color:var(--muted);font-size:.78rem;margin-left:.5rem}
.cl .c{display:inline-block;font-size:.66rem;letter-spacing:.12em;text-transform:uppercase;padding:.12rem .5rem;border-radius:999px;margin-left:.6rem;background:var(--ink);color:#fff}
section[data-testid="stSidebar"]{border-right:1px solid var(--line)}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource
def inputs():
    return load_inputs(DS)


@st.cache_resource
def photo_registry():
    from vericlaim.vision.phash import PhotoRegistry
    return PhotoRegistry()


def esc(x) -> str:
    return html.escape(str(x))


claims, policies, clauses = inputs()
by_id = {c["claim_id"]: c for c in claims}
LABELS = {"CLM-SYN-001": "001  Collision complete", "CLM-SYN-002": "002  Devis manquant",
          "CLM-SYN-003": "003  Contradictions", "CLM-SYN-004": "004  Panne mecanique"}
PILL = {("covered", "automatic"): ("covered", "Couvert"), ("not_covered", "automatic"): ("not_covered", "Non couvert"),
        ("undetermined", "human_review"): ("human_review", "Revue humaine"),
        ("undetermined", "fraud_review"): ("fraud_review", "Revue fraude")}

with st.sidebar:
    st.markdown("**Dossier**")
    cid = st.selectbox("Dossier", list(by_id), format_func=lambda k: LABELS.get(k, k), label_visibility="collapsed")
    st.markdown("---")
    st.markdown("**Test de robustesse**")
    st.caption("Perturbez le dossier en direct et observez le comportement du systeme.")
    drop_att = st.checkbox("Retirer toutes les pieces jointes")
    amount_x = st.slider("Multiplier le montant declare", 0.5, 5.0, 1.0, 0.1)
    new_date = st.date_input("Date du sinistre", value=date.fromisoformat(by_id[cid]["incident"]["date"]))
    st.markdown("---")
    st.markdown("**Photo reelle**")
    st.caption("Deposez une photo de vehicule : le modele de vision (VehiDE) estime la gravite et le systeme "
               "la confronte au montant du devis. La meme photo deposee deux fois est signalee.")
    up = st.file_uploader("Photo (JPG ou PNG)", type=["jpg", "jpeg", "png"], label_visibility="collapsed")

raw = copy.deepcopy(by_id[cid])
raw["incident"]["date"] = new_date.isoformat()
raw["estimated_amount_eur"] = round(raw["estimated_amount_eur"] * amount_x, 2)
if drop_att:
    raw["attachments"] = []
vis = None
if up is not None:
    import tempfile
    from vericlaim.vision.backends import load_default_vision
    vis = load_default_vision()
    tmp = Path(tempfile.mkdtemp()) / f"upload{Path(up.name).suffix.lower()}"
    tmp.write_bytes(up.getvalue())
    raw["attachments"] = [a for a in raw["attachments"] if Path(a).suffix.lower() not in {".svg", ".jpg", ".jpeg", ".png"}] + [str(tmp)]
    if vis is None:
        st.sidebar.warning("Aucun modele de vision entraine (models/vision.json) : la photo est jugee inexploitable "
                           "et le dossier part en revue humaine.")
decision, store = process_claim(raw, policies, clauses, DS, vision=vis, registry=photo_registry())

st.markdown('<h1 class="brand">VeriClaim<small>Team DAIA</small></h1>', unsafe_allow_html=True)
st.markdown('<p class="tag">Decision de sinistre automobile explicable et tracable : arbitre aveugle aux pieces brutes, '
            'citations verifiees, humain dans la boucle.</p>', unsafe_allow_html=True)

# pipeline stepper (state reflects what actually ran)
names = ["Validation", "Extraction", "Contradictions", "Fraude", "Clauses", "Arbitre", "Decision"]
ran = 1 if store is None else 7
fail = decision.status in {"invalid_input"} and store is None
cells = []
for i, n in enumerate(names, 1):
    cls = "fail" if (fail and i == 1) else "done" if i <= ran else ""
    cells.append(f'<div class="step {cls}"><b>{i:02d}</b>{n}</div>')
st.markdown(f'<div class="steps">{"".join(cells)}</div>', unsafe_allow_html=True)

key, text = PILL.get((decision.decision, decision.route), ("human_review", "Revue humaine"))
st.markdown(f'<span class="pill p-{key}">{text}</span><span class="meta">route : {esc(decision.route)} &nbsp;|&nbsp; '
            f'statut : {esc(decision.status)}</span>', unsafe_allow_html=True)

eligible = "-" if decision.eligible_amount_eur is None else f"{decision.eligible_amount_eur:g} EUR"
marker = min(max(decision.fraud_score, 0), 1) * 100
st.markdown(f"""
<div class="kpis">
 <div class="kpi"><div class="l">Risque de fraude</div><div class="v">{decision.fraud_score:.2f}</div>
  <div class="gauge"><i style="left:calc({marker}% - 1px)"></i></div>
  <div class="gl"><span>0</span><span>0.30</span><span>0.60</span><span>1</span></div>
  <div class="s">niveau : {esc(decision.fraud_level)}</div></div>
 <div class="kpi"><div class="l">Confiance</div><div class="v">{decision.confidence:.2f}</div><div class="s">preuves citees</div></div>
 <div class="kpi"><div class="l">Montant eligible</div><div class="v">{esc(eligible)}</div><div class="s">devis moins franchise</div></div>
 <div class="kpi"><div class="l">Latence</div><div class="v">{decision.latency_ms} ms</div><div class="s">traitement complet</div></div>
</div>""", unsafe_allow_html=True)

st.markdown(f'<div class="note"><h5>Explication</h5>{esc(decision.explanation)}</div>', unsafe_allow_html=True)
if decision.what_would_change:
    st.markdown('<div class="note cf"><h5>Ce qui changerait la decision</h5>' +
                "<br>".join(esc(w) for w in decision.what_would_change) + "</div>", unsafe_allow_html=True)
if decision.errors:
    st.markdown(f'<div class="note err"><h5>Etats d\'erreur</h5>{esc(", ".join(decision.errors))}</div>', unsafe_allow_html=True)
if store is None:
    st.stop()

t1, t2, t3, t4, t5, t6 = st.tabs(["Preuves", "Clauses", "Matrice", "Fraude", "Lettre", "JSON"])
with t1:
    st.caption("L'arbitre ne lit que ces preuves, jamais les pieces brutes.")
    st.dataframe([{"Identifiant": e.evidence_id, "Source": e.source_type, "Affirmation": e.claim,
                   "Confiance": e.confidence, "Citee": "Oui" if e.evidence_id in decision.citations else ""}
                  for e in store.evidences], hide_index=True)
with t2:
    st.caption("Seules les clauses retrouvees par la recherche peuvent etre citees.")
    for h in store.clauses:
        c = clauses.get(h.clause_id)
        badge = '<span class="c">citee</span>' if h.clause_id in decision.citations else ""
        st.markdown(f'<div class="cl"><span class="h">{esc(h.clause_id)} - {esc(h.title)}</span>'
                    f'<span class="sc">score BM25 {h.score}</span>{badge}<br>{esc(c.text)}</div>', unsafe_allow_html=True)
with t3:
    rows = "".join(f'<tr><td>{esc(c.pair)}</td><td>{esc(c.check)}</td>'
                   f'<td><span class="dot d-{c.status}"></span>{c.status.capitalize()}</td><td>{esc(c.detail)}</td></tr>'
                   for c in store.matrix)
    st.markdown(f'<table class="mx"><tr><th>Paire de sources</th><th>Controle</th><th>Statut</th><th>Detail</th></tr>{rows}</table>',
                unsafe_allow_html=True)
with t4:
    st.caption("Un score est un indice de tri, jamais une preuve de fraude.")
    for s in store.fraud.signals or ["Aucun signal."]:
        st.markdown(f'<div class="sig">{esc(s)}</div>', unsafe_allow_html=True)
with t5:
    st.markdown(draft_letter(decision, store, clauses))
with t6:
    st.json(json.loads(decision.model_dump_json()))
    st.download_button("Telecharger la decision (JSON)", decision.model_dump_json(indent=2),
                       file_name=f"{decision.claim_id}.json", mime="application/json")
