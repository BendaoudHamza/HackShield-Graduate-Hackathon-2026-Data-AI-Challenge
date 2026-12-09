"""Interface de demonstration VeriClaim (equipe AIAC24).

    pip install -r requirements-demo.txt
    streamlit run app/streamlit_app.py

L'interface n'ajoute aucune logique de decision : elle appelle le meme pipeline que la
ligne de commande et affiche ses sorties (decision, preuves citees, fraude, trace).
"""

from __future__ import annotations

import base64
import html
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
VEHIDE_CLAIMS = ROOT / "data" / "vehide-claims"
# jeux selectionnables : libelle -> dossier (les vraies photos VehiDE n'existent qu'en local)
SETS = {"Jeu d'evaluation dev": EVAL / "dev", "Jeu d'evaluation test-v2": EVAL / "test-v2",
        "Vraies photos VehiDE (dev)": VEHIDE_CLAIMS / "dev"}

# Couleurs lisibles en theme clair et sombre (fonds translucides, texte herite).
GREEN, AMBER, RED, BLUE, VIOLET, GREY = "#1f9d55", "#d69e2e", "#e53e3e", "#3182ce", "#805ad5", "#718096"
ROUTE_STYLE = {
    "automatic": (GREEN, "Decision automatique", "⚡"),
    "human_review": (AMBER, "Revue humaine", "👤"),
    "fraud_review": (RED, "Revue fraude - verification, pas une accusation", "🔎"),
}
DECISION_STYLE = {
    "covered": ("COUVERT", GREEN, "✅"),
    "not_covered": ("NON COUVERT", RED, "⛔"),
    "undetermined": ("NON DETERMINE", AMBER, "⏸️"),
}
DECISION_FR = {k: v[0] for k, v in DECISION_STYLE.items()}
ROUTE_FR = {"automatic": "automatique", "human_review": "revue humaine", "fraud_review": "revue fraude"}
RISK_STYLE = {"low": ("faible", GREEN), "medium": ("moyen", AMBER), "high": ("eleve", RED),
              "unknown": ("indetermine", GREY)}
STATUS_STYLE = {"ok": ("OK", GREEN), "degraded": ("degrade", AMBER), "invalid_input": ("entree invalide", RED),
                "citation_invalid": ("citation rejetee", RED)}
CHECK_FR = {"estimate_chronology": "Chronologie devis / sinistre", "amount_match": "Montant declare / devis",
            "zone_image_estimate": "Zone photo / devis"}
CHECK_STYLE = {"passed": ("✓ reussi", GREEN), "failed": ("✗ echec", RED), "not_executed": ("⚠ non execute", AMBER),
               "not_applicable": ("- sans objet", GREY)}
STEP_FR = {"intake": "Reception", "form_agent": "Formulaire", "policy_agent": "Police", "image_agent": "Images",
           "document_agent": "Devis", "consistency_audit": "Coherence", "fraud_aggregator": "Fraude",
           "schema_validation": "Schema", "contract_retrieval": "Clauses", "arbiter": "Arbitre",
           "citation_validation": "Citations"}
SOURCE_FR = {"form": "formulaire", "image": "image", "pdf": "document", "audio": "audio", "contract": "contrat"}

st.set_page_config(page_title="VeriClaim - AIAC24", page_icon="🛡️", layout="wide")

CSS = """
<style>
.block-container {padding-top: 2rem;}
.vc-hero {border-radius: 14px; padding: 20px 24px; border-left: 8px solid var(--c);
          background: color-mix(in srgb, var(--c) 14%, transparent); margin-bottom: 14px;}
.vc-hero .t {font-size: 30px; font-weight: 800; letter-spacing: .5px; color: var(--c);}
.vc-hero .r {display: inline-block; margin-top: 6px; padding: 3px 12px; border-radius: 999px;
             background: var(--r); color: white; font-weight: 600; font-size: 14px;}
.vc-hero .e {margin-top: 12px; font-size: 16px; line-height: 1.5;}
.vc-side {border-radius: 14px; padding: 16px 18px; border: 1px solid rgba(128,128,128,.3); height: 100%;}
.vc-side .h {font-size: 12px; text-transform: uppercase; letter-spacing: 1px; opacity: .7;}
.vc-side .v {font-size: 20px; font-weight: 700; margin: 4px 0 8px 0;}
.vc-kpis {display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin: 6px 0 14px 0;}
.vc-kpi {border-radius: 12px; padding: 12px 14px; border: 1px solid rgba(128,128,128,.3);}
.vc-kpi .h {font-size: 12px; opacity: .7;}
.vc-kpi .v {font-size: 24px; font-weight: 700; margin-top: 2px;}
.vc-kpi .s {font-size: 12px; margin-top: 2px;}
.vc-bar {height: 6px; border-radius: 3px; background: rgba(128,128,128,.25); margin-top: 6px; overflow: hidden;}
.vc-bar > div {height: 100%; border-radius: 3px;}
.vc-steps {display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 16px 0; align-items: center;}
.vc-step {padding: 4px 10px; border-radius: 999px; font-size: 12.5px; font-weight: 600;
          border: 1px solid var(--c); color: var(--c); background: color-mix(in srgb, var(--c) 10%, transparent);}
.vc-arrow {opacity: .4; font-size: 12px;}
.vc-chip {display: inline-block; padding: 2px 9px; margin: 2px 4px 2px 0; border-radius: 999px; font-size: 12px;
          font-family: ui-monospace, monospace; border: 1px solid var(--c); color: var(--c);
          background: color-mix(in srgb, var(--c) 10%, transparent); cursor: help;}
.vc-card {border-radius: 12px; padding: 14px 16px; margin-bottom: 10px; border: 1px solid rgba(128,128,128,.3);
          border-left: 4px solid var(--c, #3182ce);}
.vc-card .t {font-weight: 600; margin-bottom: 6px;}
.vc-muted {opacity: .7; font-size: 13px;}
.vc-gauge {position: relative; height: 16px; border-radius: 8px; margin: 26px 0 8px 0;
           background: linear-gradient(90deg, #1f9d55 0%, #1f9d55 30%, #d69e2e 30%, #d69e2e 50%, #e53e3e 50%, #e53e3e 100%);
           opacity: .9;}
.vc-gauge .m {position: absolute; top: -8px; width: 4px; height: 32px; border-radius: 2px; background: currentColor;}
.vc-gauge .l {position: absolute; top: -26px; transform: translateX(-50%); font-weight: 700; font-size: 14px;}
.vc-gauge-scale {position: relative; height: 18px; font-size: 11px; opacity: .7; margin-bottom: 8px;}
.vc-gauge-scale span {position: absolute; white-space: nowrap;}
.vc-badge {display: inline-block; padding: 3px 10px; border-radius: 6px; font-weight: 600; font-size: 13px;
           color: var(--c); background: color-mix(in srgb, var(--c) 14%, transparent);}
.vc-letter {background: #fdfcf8; color: #222; border-radius: 6px; padding: 28px 34px; white-space: pre-wrap;
            font-family: Georgia, serif; font-size: 15px; line-height: 1.6; box-shadow: 0 2px 10px rgba(0,0,0,.25);}
.vc-tags span {display: inline-block; margin: 0 6px 6px 0; padding: 2px 10px; border-radius: 999px; font-size: 12px;
               background: rgba(128,128,128,.18);}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource
def pipeline(policies: str) -> Pipeline:
    return Pipeline(policies, DEFAULT_CONTRACT)


def esc(x) -> str:
    return html.escape(str(x))


# --------------------------------------------------------------------------- choix du dossier

def load_case(source: str, claim_id: str | None) -> tuple[dict, Path, Path]:
    """Retourne (dossier brut, dossier des pieces, fichier de polices)."""
    if source == "Dossier de demonstration":
        return json.loads((SAMPLE / "claim.json").read_text("utf-8")), SAMPLE, DATASET / "policies.json"
    folder = DATASET if source == "Cas officiels" else SETS[source]
    claims = json.loads((folder / "claims.json").read_text("utf-8"))
    return next(c for c in claims if c["claim_id"] == claim_id), folder, folder / "policies.json"


def expected_for(source: str, claim_id: str | None) -> dict | None:
    """Resultat attendu (cas officiels ou jeux d'evaluation), pour comparaison a l'ecran."""
    if not claim_id:
        return None
    if source == "Cas officiels":
        for e in json.loads((DATASET / "expected-results.json").read_text("utf-8")):
            if e["claim_id"] == claim_id:
                return {"decision": e["coverage_decision"], "route": e["route"],
                        "citations": e.get("required_citations", []), "scenario": None}
    elif source in SETS:
        folder = SETS[source]
        for e in json.loads((folder / "labels.json").read_text("utf-8")):
            if e["claim_id"] == claim_id:
                return {"decision": e["expected_decision"], "route": e["expected_route"],
                        "citations": e.get("required_citations", []), "scenario": e.get("scenario")}
    return None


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
                "corrompue" in (x["path"] if isinstance(x, dict) else x) for x in atts):
            (tmp / "photo-corrompue.jpg").write_bytes(b"\xff\xd8 corrompu")
            atts.append("photo-corrompue.jpg")
            continue
        # les metadonnees de la piece (type, vue declaree de la photo) sont conservees
        atts.append({**a, "path": src.name} if isinstance(a, dict) else src.name)
    raw["attachments"] = atts
    if shift_days and raw.get("incident", {}).get("date"):
        d = date.fromisoformat(raw["incident"]["date"]) + timedelta(days=shift_days)
        raw["incident"]["date"] = d.isoformat()
    path = tmp / "claim.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- composants

def show_image(path: Path) -> None:
    if path.suffix.lower() == ".svg":
        b64 = base64.b64encode(path.read_bytes()).decode()
        st.markdown(f'<img src="data:image/svg+xml;base64,{b64}" style="width:100%;border-radius:8px;'
                    f'border:1px solid rgba(128,128,128,.3)"/>', unsafe_allow_html=True)
    else:
        try:
            st.image(str(path), width="stretch")
        except Exception:
            st.error(f"{path.name} : image illisible (fichier corrompu)")


def chip(cid: str, res: ClaimResult) -> str:
    store = res.evidence_store
    ev = store.get(cid) if store else None
    if ev:
        return f'<span class="vc-chip" style="--c:{BLUE}" title="{esc(ev.claim)}">{esc(cid)}</span>'
    cl = next((c for c in res.retrieved_clauses if c.clause_id == cid), None)
    tip = f"{cl.title} : {cl.text}" if cl else cid
    return f'<span class="vc-chip" style="--c:{VIOLET}" title="{esc(tip)}">📜 {esc(cid)}</span>'


def kpi(title: str, value: str, sub: str = "", color: str | None = None, bar: float | None = None) -> str:
    b = (f'<div class="vc-bar"><div style="width:{max(0, min(1, bar)) * 100:.0f}%;background:{color or BLUE}">'
         f'</div></div>') if bar is not None else ""
    s = f'<div class="s" style="color:{color}">{sub}</div>' if sub else ""
    return f'<div class="vc-kpi"><div class="h">{title}</div><div class="v">{value}</div>{s}{b}</div>'


def stepper(res: ClaimResult) -> str:
    issue_steps = {e.step for e in res.decision.errors if e.state.value != "needs_human_review"}
    store = res.evidence_store
    # agent sans aucune preuve produite (piece absente) : signale en orange
    empty = {"image_agent": "aucune image exploitable", "document_agent": "aucun devis"}
    if store:
        empty = {k: v for k, v in empty.items() if not store.by_source("image" if k == "image_agent" else "pdf")}
    parts = []
    for t in res.trace:
        detail = t.detail or t.status
        if t.status == "failed":
            c, ic = RED, "✗"
        elif t.step in issue_steps or t.status == "retried" or t.step in empty:
            c, ic = AMBER, "⚠"
            detail = empty.get(t.step, detail)
        else:
            c, ic = GREEN, "✓"
        parts.append(f'<span class="vc-step" style="--c:{c}" title="{esc(detail)} - '
                     f'{t.duration_ms:.1f} ms">{ic} {STEP_FR.get(t.step, t.step)}</span>')
    return '<div class="vc-steps">' + '<span class="vc-arrow">›</span>'.join(parts) + "</div>"


# --------------------------------------------------------------------------- affichage du resultat

def render(res: ClaimResult, workdir: Path, raw: dict, expected: dict | None, perturb: list[str]) -> None:
    d, store = res.decision, res.evidence_store
    dlabel, dcolor, dicon = DECISION_STYLE[d.decision]
    rcolor, rlabel, ricon = ROUTE_STYLE[d.route]

    # ---- bandeau principal + comparaison a l'attendu
    left, right = st.columns([2.3, 1])
    with left:
        st.markdown(
            f'<div class="vc-hero" style="--c:{dcolor};--r:{rcolor}">'
            f'<div class="vc-muted">Dossier {esc(d.claim_id)}</div>'
            f'<div class="t">{dicon} {dlabel}</div>'
            f'<span class="r">{ricon} {rlabel}</span>'
            f'<div class="e">{esc(d.explanation)}</div></div>', unsafe_allow_html=True)
    with right:
        inc = raw.get("incident", {}) if isinstance(raw.get("incident"), dict) else {}
        info = [("Police", raw.get("policy_id") or (raw.get("policy") or {}).get("policy_id", "-")),
                ("Date du sinistre", inc.get("date") or raw.get("incident_date", "-")),
                ("Type declare", inc.get("type") or raw.get("incident_type") or "non precise"),
                ("Montant declare", f"{raw['estimated_amount_eur']:g} EUR" if raw.get("estimated_amount_eur") else "-"),
                ("Pieces jointes", str(len(raw.get("attachments", []))))]
        rows = "".join(f'<div style="display:flex;justify-content:space-between;font-size:14px;padding:2px 0">'
                       f'<span class="vc-muted">{k}</span><b>{esc(v)}</b></div>' for k, v in info)
        comp = ""
        if expected and not perturb:
            ok = expected["decision"] == d.decision and expected["route"] == d.route
            c = GREEN if ok else RED
            verdict = "✓ Conforme a l'attendu" if ok else "✗ Different de l'attendu"
            comp = (f'<div style="margin-top:10px"><span class="vc-badge" style="--c:{c}">{verdict}</span>'
                    f'<div class="vc-muted" style="margin-top:4px">Attendu : {DECISION_FR[expected["decision"]].lower()}'
                    f' / {ROUTE_FR[expected["route"]]}'
                    + (f' - scenario <i>{esc(expected["scenario"])}</i>' if expected.get("scenario") else "")
                    + "</div></div>")
        elif perturb:
            comp = ('<div style="margin-top:10px"><span class="vc-badge" style="--c:#d69e2e">Cas degrade</span>'
                    '<div class="vc-tags" style="margin-top:6px">' + "".join(f"<span>{esc(p)}</span>" for p in perturb)
                    + "</div></div>")
        st.markdown(f'<div class="vc-side"><div class="h">Dossier entrant</div>{rows}{comp}</div>',
                    unsafe_allow_html=True)

    # ---- indicateurs
    rk, rkc = RISK_STYLE[d.fraud_risk]
    stl, stc = STATUS_STYLE.get(d.status, (d.status, GREY))
    conf_c = GREEN if d.confidence >= 0.8 else AMBER if d.confidence >= 0.6 else RED
    amount = f"{d.eligible_amount_eur:,.0f} EUR".replace(",", " ") if d.eligible_amount_eur is not None else "-"
    n_alerts = len([e for e in d.errors if e.state.value != "needs_human_review"])
    st_sub = (f"{n_alerts} alerte(s)" if n_alerts else
              "piece manquante ou inexploitable" if d.status == "degraded" else "aucune alerte")
    st.markdown('<div class="vc-kpis">'
                + kpi("Score de fraude", f"{d.fraud_score:.2f}", f"risque {rk}", rkc, d.fraud_score)
                + kpi("Confiance", f"{d.confidence:.0%}", "", conf_c, d.confidence)
                + kpi("Montant eligible", amount, "devis - franchise" if d.eligible_amount_eur is not None else "")
                + kpi("Statut", stl, st_sub, stc)
                + kpi("Duree d'analyse", f"{res.total_ms:.0f} ms", f"{len(res.trace)} etapes")
                + "</div>", unsafe_allow_html=True)
    st.markdown(stepper(res), unsafe_allow_html=True)

    tabs = st.tabs(["🧾 Justification", "🔎 Fraude et coherence", "🗂️ Preuves (EvidenceStore)", "📎 Pieces",
                    "📜 Clauses", "⏱️ Trace", "✉️ Lettre", "{ } JSON"])

    # ---- justification
    with tabs[0]:
        st.caption("Chaque affirmation cite des preuves (bleu) et des clauses du contrat (violet). Survolez une "
                   "etiquette pour voir son contenu. Le validateur rejette toute citation inexistante.")
        for i, r in enumerate(d.reasons, 1):
            chips = "".join(chip(c, res) for c in r.citations)
            st.markdown(f'<div class="vc-card" style="--c:{dcolor}"><div class="t">{i}. {esc(r.text)}</div>'
                        f'{chips}</div>', unsafe_allow_html=True)
        errs = [e for e in d.errors if e.state.value != "needs_human_review"]
        if errs:
            st.markdown("##### Alertes du pipeline")
            for e in errs:
                st.warning(f"**{e.state.value}** ({STEP_FR.get(e.step, e.step)}) : {e.message}")
        if store:
            with st.expander("Detail des preuves citees"):
                for c in dict.fromkeys(d.citations):
                    ev = store.get(c)
                    if ev:
                        st.markdown(f"**`{c}`** - {ev.claim}  \n<span class='vc-muted'>source : "
                                    f"`{Path(ev.source_ref).name}` - confiance {ev.confidence:.2f}</span>",
                                    unsafe_allow_html=True)

    # ---- fraude
    with tabs[1]:
        if store:
            c1, c2 = st.columns([1.4, 1])
            with c1:
                pos = min(1.0, d.fraud_score) * 100
                st.markdown(f"##### Score de fraude : {d.fraud_score:.2f} (risque {rk})")
                st.markdown(
                    f'<div class="vc-gauge"><div class="m" style="left:calc({pos:.1f}% - 2px)"></div>'
                    f'<div class="l" style="left:{pos:.1f}%">{d.fraud_score:.2f}</div></div>'
                    '<div class="vc-gauge-scale"><span style="left:0">0 faible</span>'
                    '<span style="left:30%;transform:translateX(-50%)">0.3 moyen</span>'
                    '<span style="left:50%;transform:translateX(-50%)">0.5 seuil de revue</span>'
                    '<span style="right:0">1 eleve</span></div>', unsafe_allow_html=True)
                st.caption("Score noisy-OR : 1 - (1 - 0.05) x produit(1 - poids). Un signal est un indice a verifier, "
                           "jamais une preuve de fraude (clause C-04).")
                st.markdown("##### Signaux")
                if store.fraud.detailed_signals:
                    for s in sorted(store.fraud.detailed_signals, key=lambda x: -x.weight):
                        chips = "".join(chip(c, res) for c in s.evidence_ids)
                        st.markdown(
                            f'<div class="vc-card" style="--c:{RED if s.weight >= 0.3 else AMBER}">'
                            f'<div class="t">{esc(s.description)}</div>'
                            f'<div class="vc-muted">code <code>{esc(s.code)}</code> - poids {s.weight:.2f}</div>'
                            f'<div class="vc-bar" style="max-width:260px"><div style="width:{s.weight * 100:.0f}%;'
                            f'background:{RED if s.weight >= 0.3 else AMBER}"></div></div>'
                            f'<div style="margin-top:6px">{chips}</div></div>', unsafe_allow_html=True)
                else:
                    st.success("Aucun signal de fraude detecte dans les preuves disponibles.")
            with c2:
                cs = store.consistency.status
                csc = {"consistent": GREEN, "ambiguous": AMBER, "inconsistent": RED}[cs]
                csl = {"consistent": "coherent", "ambiguous": "ambigu", "inconsistent": "incoherent"}[cs]
                st.markdown(f'##### Controles croises <span class="vc-badge" style="--c:{csc}">{csl}</span>',
                            unsafe_allow_html=True)
                for k, v in store.consistency.checks.items():
                    lab, c = CHECK_STYLE[v]
                    st.markdown(f'<div class="vc-card" style="--c:{c};padding:10px 14px">'
                                f'<div style="display:flex;justify-content:space-between"><span>{CHECK_FR.get(k, k)}</span>'
                                f'<span class="vc-badge" style="--c:{c}">{lab}</span></div></div>',
                                unsafe_allow_html=True)
                st.caption("Un controle essentiel non execute interdit toute acceptation automatique.")
                shown = {s.description for s in store.fraud.detailed_signals}
                for i in store.consistency.issues:
                    if i not in shown:
                        st.warning(i)

    # ---- preuves
    with tabs[2]:
        if store:
            st.caption(f"{len(store.evidences)} preuves extraites par les agents. L'arbitre ne lit que cette table, "
                       "jamais les fichiers bruts.")
            df = pd.DataFrame([{"identifiant": e.evidence_id, "source": SOURCE_FR.get(e.source_type, e.source_type),
                                "affirmation": e.claim, "confiance": e.confidence,
                                "citee": "✓" if e.evidence_id in d.citations else "",
                                "reference": Path(e.source_ref).name} for e in store.evidences])
            st.dataframe(df, width="stretch", hide_index=True, height=min(460, 38 + 35 * len(df)),
                         column_config={
                             "confiance": st.column_config.ProgressColumn("confiance", min_value=0, max_value=1,
                                                                          format="%.2f"),
                             "affirmation": st.column_config.TextColumn("affirmation", width="large"),
                             "citee": st.column_config.TextColumn("citee", width="small")})

    # ---- pieces
    with tabs[3]:
        files = sorted(p for p in workdir.iterdir() if p.name != "claim.json")
        views = {Path(a["path"]).name: a.get("view") for a in raw.get("attachments", [])
                 if isinstance(a, dict) and a.get("view")}
        if not files:
            st.info("Aucune piece jointe.")
        cols = st.columns(max(1, min(3, len(files))))
        for i, f in enumerate(files):
            with cols[i % len(cols)]:
                with st.container(border=True):
                    st.markdown(f"**{f.name}**")
                    if f.name in views:
                        st.caption(f"📐 Vue declaree par l'assure : {views[f.name]}")
                    if f.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg"):
                        show_image(f)
                    elif f.suffix.lower() == ".txt":
                        st.code(f.read_text("utf-8", errors="replace"), language=None)
                    elif f.suffix.lower() == ".pdf":
                        st.caption("Document PDF : texte extrait par l'agent document.")
        with st.expander("Formulaire du dossier (JSON)"):
            st.json(json.loads((workdir / "claim.json").read_text("utf-8")))

    # ---- clauses
    with tabs[4]:
        cited = {c for c in d.citations if c.startswith("C-")}
        for c in sorted(res.retrieved_clauses, key=lambda x: (x.clause_id not in cited, x.clause_id)):
            on = c.clause_id in cited
            badge = f'<span class="vc-badge" style="--c:{VIOLET}">citee dans la decision</span>' if on else ""
            st.markdown(f'<div class="vc-card" style="--c:{VIOLET if on else GREY};{"" if on else "opacity:.75"}">'
                        f'<div class="t">📜 {esc(c.clause_id)} - {esc(c.title)} {badge}</div>'
                        f'<div>{esc(c.text)}</div>'
                        f'<div class="vc-muted" style="margin-top:6px">pertinence TF-IDF {c.score:.2f}</div></div>',
                        unsafe_allow_html=True)

    # ---- trace
    with tabs[5]:
        tr = pd.DataFrame([{"etape": STEP_FR.get(t.step, t.step), "statut": t.status, "duree (ms)": t.duration_ms,
                            "detail": t.detail} for t in res.trace])
        c1, c2 = st.columns([1.2, 1])
        with c1:
            st.dataframe(tr, width="stretch", hide_index=True)
        with c2:
            st.bar_chart(tr.set_index("etape")["duree (ms)"], horizontal=True, color=BLUE, height=380)

    # ---- lettre
    with tabs[6]:
        st.caption("Projet de courrier a l'assure, a valider par un gestionnaire avant envoi.")
        st.markdown(f'<div class="vc-letter">{esc(d.letter or "")}</div>', unsafe_allow_html=True)

    # ---- json
    with tabs[7]:
        st.download_button("⬇️ Telecharger le resultat complet (JSON)", res.model_dump_json(indent=2),
                           file_name=f"{d.claim_id}.json", mime="application/json")
        st.json(json.loads(d.model_dump_json()), expanded=1)


# --------------------------------------------------------------------------- page

st.title("🛡️ VeriClaim")
st.caption("Tri et arbitrage de sinistres automobiles - equipe AIAC24 - donnees 100 % synthetiques - chaine "
           "deterministe, arbitre aveugle, citations verifiees.")

with st.sidebar:
    st.header("1. Dossier")
    sources = (["Cas officiels", "Dossier de demonstration"]
               + [k for k, v in SETS.items() if (v / "claims.json").exists()] + ["Charger mon dossier"])
    source = st.radio("Source", sources)
    claim_id = None
    uploaded = None
    if source == "Cas officiels" or source in SETS:
        folder = DATASET if source == "Cas officiels" else SETS[source]
        ids = [c["claim_id"] for c in json.loads((folder / "claims.json").read_text("utf-8"))]
        claim_id = st.selectbox("Dossier", ids)
        exp = expected_for(source, claim_id)
        if exp:
            st.caption(f"Attendu : {DECISION_FR[exp['decision']].lower()} / {ROUTE_FR[exp['route']]}"
                       + (f" - scenario {exp['scenario']}" if exp.get("scenario") else ""))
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
    perturb = [p for p, on in [("devis supprime", drop_estimate), ("photo illisible", corrupt_photo),
                               (f"date decalee de {shift_days:+d} j", bool(shift_days))] if on]
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim-"))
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
    # Le resultat est conserve pour survivre aux reexecutions (onglets, telechargement...).
    old = st.session_state.get("last")
    if old:
        shutil.rmtree(old["tmp"], ignore_errors=True)
    st.session_state["last"] = {"result": result, "work": work, "tmp": tmp,
                                "raw": json.loads(path.read_text("utf-8")),
                                "expected": expected_for(source, claim_id), "perturb": perturb}

last = st.session_state.get("last")
if last and last["work"].exists():
    render(last["result"], last["work"], last["raw"], last["expected"], last["perturb"])
else:
    st.info("Choisissez un dossier dans le panneau de gauche puis cliquez sur **Analyser le dossier**. "
            "Activez une perturbation pour montrer un cas degrade (piece manquante, fichier illisible, "
            "date incoherente).")
    st.markdown("""
**Chaine :** reception -> agents (formulaire, police, image, document) -> EvidenceStore valide par schema
-> audit de coherence -> score de fraude explicable -> recherche des clauses (TF-IDF)
-> **arbitre aveugle** (EvidenceStore seul) -> **validateur de citations** -> decision + projet de lettre.
""")
