"""Interface de demonstration VeriClaim (equipe AIAC24).

    pip install -r requirements-demo.txt
    streamlit run app/streamlit_app.py

L'interface n'ajoute aucune logique de decision : elle appelle le meme pipeline que la
ligne de commande et affiche ses sorties (decision, preuves citees, fraude, trace).
"""

from __future__ import annotations

import base64
import json
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.models import ClaimResult  # noqa: E402
from vericlaim.orchestrator import DEFAULT_CONTRACT, Pipeline  # noqa: E402

DATASET = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"
EVAL = ROOT / "data" / "eval"

ROUTE_STYLE = {
    "automatic": ("#1b7f3b", "Decision automatique"),
    "human_review": ("#b7791f", "Revue humaine"),
    "fraud_review": ("#c53030", "Revue fraude (verification, pas une accusation)"),
}
DECISION_FR = {"covered": "COUVERT", "not_covered": "NON COUVERT", "undetermined": "NON DETERMINE"}

st.set_page_config(page_title="VeriClaim - AIAC24", layout="wide")


@st.cache_resource
def pipeline(policies: str) -> Pipeline:
    return Pipeline(policies, DEFAULT_CONTRACT)


# --------------------------------------------------------------------------- choix du dossier

def load_case(source: str, claim_id: str | None) -> tuple[dict, Path, Path]:
    """Retourne (dossier brut, dossier des pieces, fichier de polices)."""
    if source == "Dossier de demonstration":
        return json.loads((SAMPLE / "claim.json").read_text("utf-8")), SAMPLE, DATASET / "policies.json"
    folder = DATASET if source == "Cas officiels" else EVAL / source.split(" ")[-1]
    claims = json.loads((folder / "claims.json").read_text("utf-8"))
    return next(c for c in claims if c["claim_id"] == claim_id), folder, folder / "policies.json"


def materialize(raw: dict, base: Path, tmp: Path, drop_estimate: bool, corrupt_photo: bool,
                shift_days: int) -> Path:
    """Copie le dossier dans un repertoire temporaire en appliquant les perturbations."""
    raw = json.loads(json.dumps(raw))
    atts = []
    for a in raw.get("attachments", []):
        rel = a["path"] if isinstance(a, dict) else a
        src = (base / rel).resolve()
        kind = src.suffix.lower()
        if drop_estimate and kind in (".txt", ".pdf"):
            continue
        dst = tmp / src.name
        if src.is_file():
            shutil.copy(src, dst)
        if corrupt_photo and kind in (".svg", ".png", ".jpg", ".jpeg") and not any(
                Path(x).suffix == ".jpg" and "corrompue" in x for x in atts):
            (tmp / "photo-corrompue.jpg").write_bytes(b"\xff\xd8 corrompu")
            atts.append("photo-corrompue.jpg")
            continue
        atts.append(src.name)
    raw["attachments"] = atts
    if shift_days and raw.get("incident", {}).get("date"):
        d = date.fromisoformat(raw["incident"]["date"]) + timedelta(days=shift_days)
        raw["incident"]["date"] = d.isoformat()
    path = tmp / "claim.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- affichage

def show_image(path: Path) -> None:
    if path.suffix.lower() == ".svg":
        b64 = base64.b64encode(path.read_bytes()).decode()
        st.markdown(f'<img src="data:image/svg+xml;base64,{b64}" style="width:100%;border:1px solid #ddd"/>',
                    unsafe_allow_html=True)
    else:
        try:
            st.image(str(path), width="stretch")
        except Exception:
            st.warning(f"{path.name} : image illisible")


def render(res: ClaimResult, workdir: Path) -> None:
    d, store = res.decision, res.evidence_store
    color, label = ROUTE_STYLE[d.route]
    st.markdown(
        f'<div style="padding:18px;border-radius:10px;background:{color};color:white">'
        f'<div style="font-size:28px;font-weight:700">{DECISION_FR[d.decision]} - {label}</div>'
        f'<div style="font-size:16px;margin-top:6px">{d.explanation}</div></div>', unsafe_allow_html=True)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Score de fraude", f"{d.fraud_score:.2f}", d.fraud_risk)
    c2.metric("Confiance", f"{d.confidence:.2f}")
    c3.metric("Montant eligible", f"{d.eligible_amount_eur:g} EUR" if d.eligible_amount_eur is not None else "-")
    c4.metric("Statut", d.status)
    c5.metric("Duree", f"{res.total_ms:.0f} ms")

    tabs = st.tabs(["Justification", "Fraude et coherence", "EvidenceStore", "Pieces du dossier",
                    "Clauses", "Trace", "Lettre", "JSON"])

    with tabs[0]:
        st.caption("Chaque affirmation cite des preuves de l'EvidenceStore et/ou des clauses du contrat. "
                   "Le validateur rejette toute citation inexistante.")
        clauses = {c.clause_id: c for c in res.retrieved_clauses}
        for r in d.reasons:
            with st.expander(r.text, expanded=True):
                for c in r.citations:
                    ev = store.get(c) if store else None
                    if ev:
                        st.markdown(f"**`{c}`** - {ev.claim}  \n<small>source : `{ev.source_ref}` - "
                                    f"confiance {ev.confidence:.2f}</small>", unsafe_allow_html=True)
                    elif c in clauses:
                        st.markdown(f"**`{c}` - {clauses[c].title}** : {clauses[c].text}")
        errs = [e for e in d.errors if e.state.value != "needs_human_review"]
        if errs:
            st.subheader("Etats d'erreur")
            for e in errs:
                st.error(f"{e.state.value} @ {e.step} : {e.message}")

    with tabs[1]:
        if store:
            st.progress(min(1.0, d.fraud_score), text=f"Score {d.fraud_score:.2f} (seuil de revue : 0.50)")
            st.caption("Un signal est un indice a verifier, jamais une preuve de fraude (clause C-04).")
            if store.fraud.detailed_signals:
                st.dataframe(pd.DataFrame([{"signal": s.code, "poids": s.weight, "description": s.description,
                                            "preuves": ", ".join(s.evidence_ids)}
                                           for s in store.fraud.detailed_signals]), width="stretch")
            else:
                st.success("Aucun signal de fraude.")
            st.subheader(f"Coherence : {store.consistency.status}")
            icon = {"passed": "OK", "failed": "ECHEC", "not_executed": "NON EXECUTE", "not_applicable": "n/a"}
            st.table(pd.DataFrame([{"controle": k, "resultat": icon[v]} for k, v in store.consistency.checks.items()]))
            for i in store.consistency.issues:
                st.warning(i)

    with tabs[2]:
        if store:
            st.dataframe(pd.DataFrame([{"evidence_id": e.evidence_id, "source": e.source_type,
                                        "confiance": e.confidence, "affirmation": e.claim, "ref": e.source_ref}
                                       for e in store.evidences]), width="stretch", height=420)

    with tabs[3]:
        files = sorted(p for p in workdir.iterdir() if p.name != "claim.json")
        st.json(json.loads((workdir / "claim.json").read_text("utf-8")))
        cols = st.columns(max(1, min(3, len(files))))
        for i, f in enumerate(files):
            with cols[i % len(cols)]:
                st.markdown(f"**{f.name}**")
                if f.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg"):
                    show_image(f)
                elif f.suffix.lower() == ".txt":
                    st.code(f.read_text("utf-8", errors="replace"))
                elif f.suffix.lower() == ".pdf":
                    st.caption("PDF (texte extrait par l'agent document)")

    with tabs[4]:
        for c in res.retrieved_clauses:
            st.markdown(f"**{c.clause_id} - {c.title}** (score TF-IDF {c.score:.2f})  \n{c.text}")

    with tabs[5]:
        tr = pd.DataFrame([{"etape": t.step, "statut": t.status, "duree_ms": t.duration_ms, "detail": t.detail}
                           for t in res.trace])
        st.dataframe(tr, width="stretch")
        st.bar_chart(tr.set_index("etape")["duree_ms"])

    with tabs[6]:
        st.text(d.letter or "")

    with tabs[7]:
        st.download_button("Telecharger le resultat (JSON)", res.model_dump_json(indent=2),
                           file_name=f"{d.claim_id}.json", mime="application/json")
        st.json(json.loads(d.model_dump_json()))


# --------------------------------------------------------------------------- page

st.title("VeriClaim - tri et arbitrage de sinistres automobiles")
st.caption("Prototype de l'equipe AIAC24 - donnees 100 % synthetiques - chaine deterministe, arbitre aveugle, "
           "citations verifiees.")

with st.sidebar:
    st.header("1. Dossier")
    sources = ["Cas officiels", "Dossier de demonstration", "Jeu d'evaluation dev", "Jeu d'evaluation test-v2",
               "Charger mon dossier"]
    source = st.radio("Source", sources)
    claim_id = None
    uploaded = None
    if source in ("Cas officiels",) or source.startswith("Jeu"):
        folder = DATASET if source == "Cas officiels" else EVAL / source.split(" ")[-1]
        ids = [c["claim_id"] for c in json.loads((folder / "claims.json").read_text("utf-8"))]
        claim_id = st.selectbox("Dossier", ids)
        if source.startswith("Jeu"):
            lab = next(l for l in json.loads((folder / "labels.json").read_text("utf-8")) if l["claim_id"] == claim_id)
            st.info(f"Scenario : {lab['scenario']}  \nAttendu : {lab['expected_decision']} / {lab['expected_route']}")
    elif source == "Charger mon dossier":
        uploaded = st.file_uploader("claim.json + pieces jointes", accept_multiple_files=True,
                                    type=["json", "svg", "png", "jpg", "jpeg", "txt", "pdf"])
        st.caption("Format : celui de data/sample-claim/claim.json (police incluse). Donnees synthetiques uniquement.")

    st.header("2. Perturbations (cas degrade)")
    drop_estimate = st.checkbox("Supprimer le devis")
    corrupt_photo = st.checkbox("Remplacer une photo par un fichier illisible")
    shift_days = st.slider("Decaler la date du sinistre (jours)", -30, 30, 0)
    run = st.button("Analyser le dossier", type="primary", width="stretch")

if run:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if source == "Charger mon dossier":
            if not uploaded or not any(f.name.endswith(".json") for f in uploaded):
                st.error("Ajoutez au moins un fichier claim.json.")
                st.stop()
            up = tmp / "upload"
            up.mkdir()
            for f in uploaded:
                (up / Path(f.name).name).write_bytes(f.getvalue())
            claim_file = next(p for p in up.iterdir() if p.suffix == ".json")
            raw, base, policies = json.loads(claim_file.read_text("utf-8")), up, DATASET / "policies.json"
        else:
            raw, base, policies = load_case(source, claim_id)
        work = tmp / "work"
        work.mkdir()
        path = materialize(raw, base, work, drop_estimate, corrupt_photo, shift_days)
        with st.spinner("Analyse en cours..."):
            result = pipeline(str(policies)).run_file(path)
        render(result, work)
else:
    st.info("Choisissez un dossier dans le panneau de gauche puis cliquez sur **Analyser le dossier**. "
            "Activez une perturbation pour montrer un cas degrade (piece manquante, fichier illisible, "
            "date incoherente).")
    st.markdown("""
**Chaine :** reception -> agents (formulaire, police, image, document) -> EvidenceStore valide par schema
-> audit de coherence -> score de fraude explicable -> recherche des clauses (TF-IDF)
-> **arbitre aveugle** (EvidenceStore seul) -> **validateur de citations** -> decision + projet de lettre.
""")
