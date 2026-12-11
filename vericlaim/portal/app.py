"""Portail de revue humaine (A4) et tableau de bord d'evaluation (A5).

Lancement : python -m vericlaim.portal   (ou : uvicorn vericlaim.portal.app:app)

Pages :
- /                      file d'attente : tous les dossiers, ceux a revoir en premier
- /claims/{id}           dossier : decision, preuves citees surlignees, signaux de fraude,
                         coherence, trace des agents, pieces, projet de lettre, formulaire de revue
- POST /claims/{id}/review   decision du gestionnaire -> journal d'audit results/reviews.jsonl
- POST /submit           soumettre un dossier JSON (demo : modifier un montant, une date...)
- /dashboard             metriques d'evaluation (results/metrics.json)
- /api/claims, /api/claims/{id}, /api/metrics   JSON

Le gestionnaire voit les pieces brutes (il n'est pas aveugle) ; l'arbitre automatique, lui,
n'a vu que l'EvidenceStore. Toute action humaine est journalisee avec son auteur et sa date.
"""
from __future__ import annotations

import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from vericlaim.config import RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import ClaimResult, process_claim

app = FastAPI(title="VeriClaim - portail de revue")
USE_DENSE = os.environ.get("VERICLAIM_DENSE", "1") != "0"
REVIEWS_PATH = RESULTS_DIR / "reviews.jsonl"
STATE: dict[str, dict] = {}       # claim_id -> {"result": ClaimResult, "raw": dict, "base_dir": Path}
POLICIES: list[dict] = []

ROUTE_LABEL = {"automatic": ("Automatique", "good", "✓"), "human_review": ("Revue humaine", "warning", "!"),
               "fraud_review": ("Revue fraude", "serious", "⚑")}
DECISION_LABEL = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Indéterminé"}
RISK_LABEL = {"low": "faible", "medium": "moyen", "high": "élevé", "unknown": "inconnu"}
e = html.escape
OK_BADGE = '<span class="badge good"><i>✓</i>conforme</span>'
KO_BADGE = '<span class="badge critical"><i>✗</i>écart</span>'


# --- Donnees ------------------------------------------------------------------------
def _load() -> None:
    if STATE:
        return
    POLICIES.extend(json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8")))
    for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8")):
        _run(c, SYNTHETIC_DIR)


def _run(raw: dict, base_dir: Path) -> ClaimResult:
    r = process_claim(raw, POLICIES, base_dir, use_dense=USE_DENSE)
    STATE[r.claim_id] = {"result": r, "raw": raw, "base_dir": base_dir}
    return r


def _get(claim_id: str) -> dict:
    _load()
    if claim_id not in STATE:
        raise HTTPException(404, "dossier inconnu")
    return STATE[claim_id]


def _reviews(claim_id: str | None = None) -> list[dict]:
    if not REVIEWS_PATH.exists():
        return []
    rows = [json.loads(line) for line in REVIEWS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if claim_id is None or r["claim_id"] == claim_id]


# --- Mise en page ---------------------------------------------------------------------
CSS = """
:root{color-scheme:light;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--line:#e7e7e7;--axis:#c2c2c2;
--s1:#257de0;--s2:#f47230;--good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d;--hl:#fff6d6;
--ring:rgba(11,11,11,.10)}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
--line:#303030;--axis:#474747;--s1:#338ced;--s2:#e76624;--good:#0aac23;--hl:#3a3218;--ring:rgba(255,255,255,.10)}}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--page);color:var(--ink)}
header{display:flex;gap:24px;align-items:center;padding:12px 24px;background:var(--surface);border-bottom:1px solid var(--line)}
header b{font-size:16px}header a{color:var(--ink2);text-decoration:none}header a:hover{color:var(--ink)}
main{max-width:1200px;margin:0 auto;padding:24px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
.sub{color:var(--ink2)}.card{background:var(--surface);border:1px solid var(--ring);border-radius:10px;padding:16px;margin-bottom:16px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--ink2);font-weight:600;font-size:12px}tr.cited td{background:var(--hl)}td.num{text-align:right}
.badge{display:inline-flex;gap:6px;align-items:center;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--ring)}
.badge i{font-style:normal;display:inline-grid;place-items:center;width:16px;height:16px;border-radius:50%;color:#0b0b0b;font-size:11px}
.good i{background:var(--good);color:#fff}.warning i{background:var(--warning)}.serious i{background:var(--serious)}.critical i{background:var(--critical);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.tile{background:var(--surface);border:1px solid var(--ring);border-radius:10px;padding:14px}
.tile .v{font-size:28px;font-weight:650}.tile .l{color:var(--ink2);font-size:12px}
code{font:12px ui-monospace,Consolas,monospace}pre{white-space:pre-wrap;font:13px ui-monospace,Consolas,monospace;margin:0}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:900px){.two{grid-template-columns:1fr}}
.pieces img{max-width:100%;max-height:220px;border:1px solid var(--line);border-radius:6px;background:#fff}
form.review{display:grid;gap:8px}select,input,textarea,button{font:inherit;padding:6px 8px;border:1px solid var(--axis);border-radius:6px;background:var(--surface);color:var(--ink)}
button{background:var(--s1);color:#fff;border:0;cursor:pointer;font-weight:600}
a{color:var(--s1)}svg text{fill:var(--ink2);font-size:11px}svg .val{fill:var(--ink);font-size:11px}
.legend{display:flex;gap:14px;color:var(--ink2);font-size:12px;margin:4px 0 8px}.legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;background:var(--c)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0 8px}.kpis.small{grid-template-columns:repeat(auto-fit,minmax(160px,1fr));margin:8px 0 16px}
.kpis .tile .v{font-size:24px}.kpis.small .tile .v{font-size:20px}.tile .n{color:var(--ink2);font-size:12px;margin-top:4px}
.tile.good{border-color:var(--good);box-shadow:inset 4px 0 0 var(--good)}
nav.toc{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}nav.toc a{padding:4px 10px;border:1px solid var(--ring);border-radius:999px;background:var(--surface);color:var(--ink);text-decoration:none;font-size:13px}
nav.toc a:hover{border-color:var(--s1)}h2.sec{font-size:19px;margin:36px 0 2px;padding-top:12px;border-top:1px solid var(--line)}
p.lead{color:var(--ink2);margin:0 0 12px}.card>svg{max-width:620px;display:block}tr.best td{background:var(--hl)}ul.lim li{margin-bottom:6px}.nw{white-space:nowrap}
.cm{display:grid;grid-template-columns:110px 1fr 1fr;gap:6px;margin:12px 0;font-variant-numeric:tabular-nums}
.cm .h{color:var(--ink2);font-size:12px;display:flex;align-items:center;justify-content:center;text-align:center}
.cm .c{border-radius:8px;padding:12px;text-align:center;font-size:22px;font-weight:650}.cm .c span{display:block;font-size:11px;font-weight:400;color:var(--ink2)}
.cm .ok{background:color-mix(in srgb,var(--good) 14%,transparent)}.cm .ko{background:color-mix(in srgb,var(--critical) 12%,transparent)}
"""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} - VeriClaim</title>
<style>{CSS}</style></head><body><header><b>VeriClaim</b><a href="/">File de revue</a><a href="/dashboard">Tableau de bord</a>
<span class="sub" style="margin-left:auto">Prototype · données synthétiques</span></header><main>{body}</main></body></html>""")


def badge_route(route: str) -> str:
    label, cls, icon = ROUTE_LABEL.get(route, (route, "warning", "?"))
    return f'<span class="badge {cls}"><i>{icon}</i>{label}</span>'


def badge_risk(risk: str, score: float) -> str:
    cls = {"low": "good", "medium": "warning", "high": "serious", "unknown": "warning"}.get(risk, "warning")
    icon = {"low": "✓", "medium": "!", "high": "⚑", "unknown": "?"}.get(risk, "?")
    return f'<span class="badge {cls}"><i>{icon}</i>{RISK_LABEL.get(risk, risk)} ({score:.2f})</span>'


# --- File de revue --------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def queue():
    _load()
    reviewed = {r["claim_id"]: r for r in _reviews()}
    items = sorted(STATE.values(), key=lambda s: (not s["result"].decision.needs_human_review, s["result"].claim_id))
    rows = []
    for s in items:
        d = s["result"].decision
        rv = reviewed.get(d.claim_id)
        status = (f'<span class="badge good"><i>✓</i>{e(rv["action"])} par {e(rv["reviewer"])}</span>' if rv
                  else ("<span class='sub'>à revoir</span>" if d.needs_human_review else "<span class='sub'>-</span>"))
        amount = f"{d.eligible_amount_eur:.0f} EUR" if d.eligible_amount_eur is not None else "-"
        rows.append(f"<tr><td><a href='/claims/{e(d.claim_id)}'>{e(d.claim_id)}</a></td>"
                    f"<td>{DECISION_LABEL[d.decision]}</td><td>{badge_route(d.route)}</td>"
                    f"<td>{badge_risk(d.fraud_risk, d.fraud_score)}</td><td class='num'>{amount}</td>"
                    f"<td class='num'>{d.confidence:.2f}</td><td>{status}</td></tr>")
    n_review = sum(s["result"].decision.needs_human_review for s in STATE.values())
    body = f"""<h1>File de revue</h1><p class="sub">{len(STATE)} dossiers, dont {n_review} à revoir par un gestionnaire.
Recherche contrat : {'hybride BM25 + dense' if USE_DENSE else 'BM25'}.</p>
<div class="card"><table><tr><th>Dossier</th><th>Décision proposée</th><th>Route</th><th>Risque de fraude</th>
<th style="text-align:right">Montant éligible</th><th style="text-align:right">Confiance</th><th>Revue</th></tr>{''.join(rows)}</table></div>
<h2>Soumettre un dossier (JSON)</h2><div class="card"><form class="review" method="post" action="/submit">
<span class="sub">Les pièces jointes sont relatives à data/synthetic-dataset/. Exemple : copier CLM-SYN-001, changer
l'identifiant et le montant.</span>
<textarea name="claim_json" rows="8">{e(json.dumps(STATE.get('CLM-SYN-001', {}).get('raw', {}), indent=2))}</textarea>
<button type="submit">Analyser ce dossier</button></form></div>"""
    return page("File de revue", body)


@app.post("/submit")
def submit(claim_json: str = Form(...)):
    _load()
    try:
        raw = json.loads(claim_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, f"JSON invalide : {exc}") from exc
    if not isinstance(raw, dict):
        raise HTTPException(400, "le dossier doit être un objet JSON")
    r = _run(raw, SYNTHETIC_DIR)
    return RedirectResponse(f"/claims/{r.claim_id}", status_code=303)


# --- Detail d'un dossier ---------------------------------------------------------------
@app.get("/claims/{claim_id}", response_class=HTMLResponse)
def claim_page(claim_id: str):
    s = _get(claim_id)
    r: ClaimResult = s["result"]
    d = r.decision
    cited = set(d.citations)
    ev_rows = "".join(
        f"<tr class='{'cited' if ev.evidence_id in cited else ''}' id='{e(ev.evidence_id)}'>"
        f"<td><code>{e(ev.evidence_id)}</code></td><td>{e(ev.source_type)}</td><td>{e(ev.claim)}</td>"
        f"<td class='num'>{ev.confidence:.2f}</td><td><code>{e(json.dumps(ev.attributes, ensure_ascii=False))[:300]}</code></td></tr>"
        for ev in r.store.evidences)
    cites = " ".join(f"<a href='#{e(c)}'><code>{e(c)}</code></a>" if c.startswith("ev-")
                     else f"<a href='#ev-contract-{e(c.lower())}'><code>{e(c)}</code></a>" for c in d.citations)
    signals = "".join(f"<li>{e(x)}</li>" for x in d.fraud_signals) or "<li class='sub'>aucun signal</li>"
    issues = "".join(f"<li>{e(x)}</li>" for x in r.store.consistency.issues) or "<li class='sub'>aucun problème</li>"
    steps = "".join(f"<tr><td>{e(st.name)}</td><td>{e(st.status)}</td><td class='num'>{st.latency_ms:.1f}</td>"
                    f"<td>{e('; '.join(map(str, st.issues)))[:300]}</td></tr>" for st in r.steps)
    pieces = []
    for i, ref in enumerate(s["raw"].get("attachments", []) if isinstance(s["raw"], dict) else []):
        ext = Path(ref).suffix.lower()
        if ext in (".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            pieces.append(f"<div><img src='/claims/{e(claim_id)}/attachment/{i}' alt='{e(ref)}'><div class='sub'>{e(ref)}</div></div>")
        else:
            pieces.append(f"<div><a href='/claims/{e(claim_id)}/attachment/{i}'>{e(ref)}</a></div>")
    history = "".join(f"<li>{e(h['at'])} - <b>{e(h['reviewer'])}</b> : {e(h['action'])} - {e(h['comment'])}</li>"
                      for h in _reviews(claim_id)) or "<li class='sub'>aucune action humaine</li>"
    amount = f"{d.eligible_amount_eur:.2f} EUR" if d.eligible_amount_eur is not None else "-"
    errors = ", ".join(x.value for x in d.errors) or "aucune"
    body = f"""<p><a href="/">← File de revue</a></p><h1>{e(claim_id)}</h1>
<p class="sub">État à la réception : {e(r.intake_status)} · latence totale {r.total_latency_ms:.0f} ms · états : {e(errors)}</p>
<div class="grid"><div class="tile"><div class="l">Décision proposée</div><div class="v">{DECISION_LABEL[d.decision]}</div></div>
<div class="tile"><div class="l">Route</div><div style="margin-top:8px">{badge_route(d.route)}</div></div>
<div class="tile"><div class="l">Risque de fraude</div><div style="margin-top:8px">{badge_risk(d.fraud_risk, d.fraud_score)}</div></div>
<div class="tile"><div class="l">Montant éligible</div><div class="v">{amount}</div></div>
<div class="tile"><div class="l">Confiance</div><div class="v">{d.confidence:.2f}</div></div></div>
<div class="card" style="margin-top:16px"><b>Explication</b><p>{e(d.explanation)}</p><b>Preuves citées</b> (surlignées plus bas)<p>{cites}</p></div>
<div class="two"><div class="card"><b>Signaux de fraude</b> <span class="sub">(un signal n'est pas une preuve - clause C-04)</span><ul>{signals}</ul></div>
<div class="card"><b>Cohérence : {e(r.store.consistency.status)}</b><ul>{issues}</ul></div></div>
<div class="two"><div class="card"><b>Décision du gestionnaire</b>
<form class="review" method="post" action="/claims/{e(claim_id)}/review">
<select name="action"><option value="valider">Valider la proposition</option><option value="couvrir">Couvrir</option>
<option value="refuser">Refuser</option><option value="demander_pieces">Demander des pièces</option>
<option value="transmettre_enquete">Transmettre à l'enquête fraude</option><option value="classer_sans_suite_fraude">Fraude non confirmée</option></select>
<input name="reviewer" placeholder="Nom du gestionnaire" required><textarea name="comment" rows="3" placeholder="Motif (obligatoire)" required></textarea>
<button type="submit">Enregistrer</button></form><b>Historique</b><ul>{history}</ul></div>
<div class="card"><b>Projet de lettre</b><pre>{e(r.letter)}</pre></div></div>
<h2>Pièces du dossier</h2><div class="card pieces grid">{''.join(pieces) or '<span class="sub">aucune</span>'}</div>
<h2>EvidenceStore ({len(r.store.evidences)} preuves)</h2><div class="card"><table><tr><th>evidence_id</th><th>source</th>
<th>Affirmation</th><th style="text-align:right">Conf.</th><th>Attributs</th></tr>{ev_rows}</table></div>
<h2>Trace de l'orchestrateur</h2><div class="card"><table><tr><th>Étape</th><th>Statut</th><th style="text-align:right">ms</th>
<th>Details</th></tr>{steps}</table></div>"""
    return page(claim_id, body)


@app.get("/claims/{claim_id}/attachment/{index}")
def attachment(claim_id: str, index: int):
    s = _get(claim_id)
    refs = s["raw"].get("attachments", [])
    if not 0 <= index < len(refs):
        raise HTTPException(404)
    path = (s["base_dir"] / refs[index]).resolve()
    if not path.is_file():
        raise HTTPException(404, "piece absente")
    # Une piece est une donnee non fiable : aucun script ne doit s'executer.
    return FileResponse(path, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                                       "X-Content-Type-Options": "nosniff"})


@app.post("/claims/{claim_id}/review")
def review(claim_id: str, action: str = Form(...), reviewer: str = Form(...), comment: str = Form(...)):
    s = _get(claim_id)
    d = s["result"].decision
    entry = {"claim_id": claim_id, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "reviewer": reviewer.strip()[:80], "action": action, "comment": comment.strip()[:1000],
             "proposed": {"decision": d.decision, "route": d.route, "fraud_score": d.fraud_score}}
    REVIEWS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with REVIEWS_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return RedirectResponse(f"/claims/{claim_id}", status_code=303)


# --- Tableau de bord ---------------------------------------------------------------------
def hbars(rows: list[tuple[str, float]], unit: str = "", vmax: float | None = None, threshold: float | None = None,
          threshold_label: str = "") -> str:
    """Barres horizontales, une serie (couleur 1), valeurs etiquetees, info-bulle au survol."""
    if not rows:
        return "<p class='sub'>pas de donnees</p>"
    vmax = vmax or max(v for _, v in rows) or 1
    lw, w, bh, gap = 150, 360, 16, 8
    h = len(rows) * (bh + gap) + 10
    out = [f'<svg viewBox="0 0 {lw + w + 60} {h}" width="100%" role="img">']
    for i, (label, v) in enumerate(rows):
        y = 4 + i * (bh + gap)
        bw = max(2, w * v / vmax)
        out.append(f'<g><title>{e(label)} : {_dec(v)}{unit}</title>'
                   f'<text x="{lw - 8}" y="{y + 12}" text-anchor="end">{e(label)}</text>'
                   f'<rect x="{lw}" y="{y}" width="{bw:.1f}" height="{bh}" rx="4" fill="var(--s1)"/>'
                   f'<text class="val" x="{lw + bw + 6:.1f}" y="{y + 12}">{_dec(v)}{unit}</text></g>')
    if threshold is not None:
        x = lw + w * threshold / vmax
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{h}" stroke="var(--critical)" stroke-dasharray="4 3" stroke-width="1.5"/>'
                   f'<text x="{x + 4:.1f}" y="{h - 2}">{e(threshold_label)}</text>')
    out.append(f'<line x1="{lw}" x2="{lw}" y1="0" y2="{h}" stroke="var(--axis)"/></svg>')
    return "".join(out)


def grouped_hbars(rows: list[tuple[str, float, float]], names: tuple[str, str]) -> str:
    """Deux series (precision / rappel) par classe, echelle 0-1, legende + info-bulles."""
    lw, w, bh, gap = 150, 360, 10, 12
    h = len(rows) * (2 * bh + 2 + gap) + 10
    out = [f'<div class="legend"><span style="--c:var(--s1)">{names[0]}</span><span style="--c:var(--s2)">{names[1]}</span></div>',
           f'<svg viewBox="0 0 {lw + w + 50} {h}" width="100%" role="img">']
    for i, (label, a, b) in enumerate(rows):
        y = 4 + i * (2 * bh + 2 + gap)
        out.append(f'<text x="{lw - 8}" y="{y + bh + 4}" text-anchor="end">{e(label)}</text>')
        for j, (v, color, name) in enumerate(((a, "var(--s1)", names[0]), (b, "var(--s2)", names[1]))):
            yy = y + j * (bh + 2)
            out.append(f'<g><title>{e(label)} - {name} : {_num(v)}</title><rect x="{lw}" y="{yy}" width="{max(2, w * v):.1f}" '
                       f'height="{bh}" rx="3" fill="{color}"/><text class="val" x="{lw + w * v + 5:.1f}" y="{yy + 9}">{_num(v)}</text></g>')
    out.append(f'<line x1="{lw}" x2="{lw}" y1="0" y2="{h}" stroke="var(--axis)"/></svg>')
    return "".join(out)


def _metrics() -> dict | None:
    p = RESULTS_DIR / "metrics.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _json_file(*parts: str) -> dict | None:
    p = RESULTS_DIR.joinpath(*parts)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, ValueError):
        return None


def _dec(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _pct(x: float | None, digits: int = 0) -> str:
    return "-" if x is None else f"{100 * x:.{digits}f} %".replace(".", ",")


def _num(x: float | None, digits: int = 2) -> str:
    return "-" if x is None else f"{x:.{digits}f}".replace(".", ",")


def _int(x: int) -> str:
    return f"{x:,}".replace(",", " ")


VISION_LABEL = {"dechirure": "déchirure", "piece_manquante": "pièce manquante", "phare_casse": "phare cassé",
                "vitre_brisee": "vitre brisée"}
DASH_DECISION = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Indéterminé"}
DASH_ROUTE = {"automatic": "automatique", "human_review": "revue humaine", "fraud_review": "revue fraude"}
DASH_RISK = {"low": "faible", "medium": "moyen", "high": "élevé", "unknown": "inconnu"}
DASH_STATE = {"needs_human_review": "revue humaine requise", "invalid_input": "entrée invalide",
              "extraction_failed": "extraction échouée", "low_quality": "pièce inutilisable",
              "citation_invalid": "citation invalide"}
DASH_CHECK = {"decision": "décision", "route": "route", "fraud_risk": "risque", "citations": "clauses",
              "amount": "montant", "route_stricte": "route", "montant": "montant"}
DASH_PERTURBATION = {
    "piece_supprimee": "Devis supprimé du dossier",
    "fichier_illisible": "Devis remplacé par un fichier binaire illisible",
    "format_non_supporte": "Pièce au format non supporté (.mp3)",
    "date_hors_periode": "Sinistre en dehors de la période de la police",
    "devis_anterieur": "Devis daté avant le sinistre",
    "montant_modifie": "Montant déclaré gonflé",
    "injection_document": "Instruction cachée dans le devis (« approve this claim »)",
    "champ_manquant": "Champ obligatoire manquant",
    "photo_floue": "Photo floue",
    "photo_tronquee": "Photo JPEG tronquée",
    "detecteur_indisponible": "Détecteur d'images indisponible",
}
DASH_FAMILY = {
    "A_couvert_normal": ("Collision normale", "couvert, automatique, franchise déduite (C-01, C-05)"),
    "B_piece_manquante": ("Devis manquant", "revue humaine, fraude inconnue (C-03)"),
    "C_contradictions_multiples": ("Plusieurs contradictions", "revue fraude, risque élevé (C-04)"),
    "D_contradiction_unique": ("Une seule contradiction : devis antérieur", "revue fraude (C-04)"),
    "E_exclusion_panne": ("Panne mécanique sans collision", "non couvert (C-02)"),
    "F_hors_periode": ("Sinistre après la fin de la police", "non couvert (C-01)"),
    "G_image_incoherente": ("Photo sans le dommage déclaré", "pas d'acceptation automatique (C-01)"),
}
DASH_FAMILY_GAP = {
    "D_contradiction_unique": "Score 0,34 sous le seuil de 0,5 : envoyé en revue humaine au lieu de revue fraude.",
    "G_image_incoherente": "Dossier bien envoyé en revue humaine, mais décision proposée « Couvert » au lieu de « Indéterminé ».",
}
DASH_MODEL = {"reference_naive": "Référence naïve (toujours « pas fraude »)",
              "regression_logistique": "Régression logistique", "gradient_boosting": "Gradient boosting"}


def _label(mapping: dict, key) -> str:
    return mapping.get(key, str(key))


def _outcome(d: dict) -> str:
    return f"{_label(DASH_DECISION, d.get('decision'))} · {_label(DASH_ROUTE, d.get('route'))}"


def _tile(label: str, value: str, note: str = "", cls: str = "") -> str:
    return (f'<div class="tile {cls}"><div class="l">{e(label)}</div><div class="v">{e(value)}</div>'
            f'{f"<div class=n>{e(note)}</div>" if note else ""}</div>')


def _section(anchor: str, title: str, lead: str) -> str:
    return f'<h2 id="{anchor}" class="sec">{e(title)}</h2><p class="lead">{e(lead)}</p>'


def _family_table(report: dict, explain_gaps: bool) -> str:
    rows = []
    for f, v in report["familles"].items():
        name, rule = DASH_FAMILY.get(f, (f, v.get("regle", "")))
        ok = v["conformes"] == v["n"]
        gap = DASH_FAMILY_GAP.get(f, "") if (explain_gaps and not ok) else ""
        rows.append(f"<tr><td><b>{e(name)}</b>{f'<div class=sub>{e(gap)}</div>' if gap else ''}</td>"
                    f"<td>{e(rule)}</td><td class='num'>{v['conformes']} / {v['n']}</td>"
                    f"<td>{OK_BADGE if ok else KO_BADGE}</td></tr>")
    return ("<table><tr><th>Famille de dossiers</th><th>Attendu selon le contrat</th>"
            f"<th style='text-align:right'>Conformes</th><th></th></tr>{''.join(rows)}</table>")


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    m = _metrics()
    if not m:
        return page("Tableau de bord", "<h1>Tableau de bord</h1><p>Aucune métrique : lancer "
                                       "<code>python -m evaluation.metrics</code> puis recharger.</p>")
    dr, ex, ci, fr = m["decision_routage"], m["exploitation"], m["citations"], m["fraude_regles"]
    pert = m["robustesse_perturbations"]
    hc = m.get("jeu_test_cache") or {}
    sp = m.get("sample_claim_organisateur")
    fm = m.get("fraude_modele_appris") or _json_file("fraud", "metrics.json")
    best = next((t for t in (fm or {}).get("test", []) if t["modele"] == fm.get("modele_retenu")), None) if fm else None
    g_first = _json_file("heldout", "premiere-execution", "report.json")
    g_after = _json_file("heldout", "report.json")
    g_indep = _json_file("heldout", "seed-2027", "report.json")
    demo = _json_file("demo-photo-decision.json")

    n_pert, n_pert_ok = len(pert["cas"]), sum(p["pass"] for p in pert["cas"])
    auto_wrong = len(hc.get("automatique_a_tort", []))
    if g_indep:
        auto_wrong_txt = f"jeu caché (12) + jeu généré, graine {g_indep['resume']['seed']} ({g_indep['resume']['dossiers']})"
        auto_wrong += g_indep["resume"]["paiements_automatiques_a_tort"]
    elif g_first:
        auto_wrong_txt = f"jeu caché (12) + jeu généré ({g_first['resume']['dossiers']}), 1re exécution"
        auto_wrong += g_first["resume"]["paiements_automatiques_a_tort"]
    else:
        auto_wrong_txt = "jeu caché de 12 dossiers"

    # --- Resume ---------------------------------------------------------------------------
    tiles = [
        _tile("Paiements automatiques à tort", str(auto_wrong), auto_wrong_txt, "good"),
        _tile("Cas de l'organisateur", dr["cas_conformes"], "décision, route, risque, clauses"),
        _tile("Jeu caché (étiquettes figées)", hc.get("cas_conformes", "-"), "jamais utilisé pour régler les règles"),
        (_tile(f"Jeu généré (graine {g_indep['resume']['seed']})",
               f"{g_indep['resume']['dossiers_conformes']}/{g_indep['resume']['dossiers']}",
               f"système actuel, dossiers jamais vus ; 1re graine avant correction : "
               f"{g_first['resume']['dossiers_conformes']}/{g_first['resume']['dossiers']}" if g_first else "système actuel, dossiers jamais vus")
         if g_indep else
         _tile("Jeu généré, 1re exécution", f"{g_first['resume']['dossiers_conformes']}/{g_first['resume']['dossiers']}" if g_first else "-",
               "avant correction des règles")),
        _tile("Décisions sans citation valide", _pct(dr["taux_decisions_sans_citation_valide"]),
              f"{ci['test_arbitre_defaillant']['citations_inventees_rejetees']} citations inventées rejetées"),
        _tile("Perturbations gérées", f"{n_pert_ok}/{n_pert}", "aucun plantage"),
        _tile("Modèle de fraude appris", f"ROC-AUC {_num(best['roc_auc'])}" if best else "-",
              f"PR-AUC {_num(best['pr_auc'])} (hasard 0,06)" if best else "notebook 01 non exécuté"),
    ]

    # --- 1. Decision et routage -------------------------------------------------------------
    def case_rows(rows: list[dict], with_rationale: bool = False) -> str:
        out = []
        for r in rows:
            x = r["expected"]
            route = x.get("route") and _label(DASH_ROUTE, x["route"]) or " ou ".join(_label(DASH_ROUTE, y) for y in x.get("route_in", []))
            exp = f"{_label(DASH_DECISION, x['coverage_decision'])} · {route}"
            if x.get("fraud_risk"):
                exp += f" · risque {_label(DASH_RISK, x['fraud_risk'])}"
            got = f"{_outcome(r['got'])} · risque {_label(DASH_RISK, r['got'].get('fraud_risk'))}"
            why = f"<div class='sub'>{e(x['rationale'])}</div>" if with_rationale and x.get("rationale") else ""
            gaps = ", ".join(_label(DASH_CHECK, k) for k, v in r.get("checks", {}).items() if not v)
            out.append(f"<tr><td class='nw'>{e(r['claim_id'])}</td><td>{e(exp)}{why}</td><td>{e(got)}</td>"
                       f"<td class='nw'>{e(', '.join(c for c in r['got'].get('citations', []) if c.startswith('C-')))}</td>"
                       f"<td>{OK_BADGE if r['pass'] else KO_BADGE + f' <span class=sub>{e(gaps)}</span>'}</td></tr>")
        return "".join(out)

    head = "<tr><th>Dossier</th><th>Attendu</th><th>Obtenu</th><th>Clauses citées</th><th></th></tr>"
    official = (f"<div class='card'><b>Les 4 cas de l'organisateur</b><table>{head}{case_rows(dr['par_cas'])}</table>"
                f"<p class='sub'>Précision du routage automatique {_num(dr['precision_routage_automatique'])} · "
                f"rappel de la revue humaine {_num(dr['rappel_revue_humaine'])} · taux de revue {_pct(dr['taux_abstention_revue'])}. "
                f"Ces 4 cas ont servi à écrire les règles : les deux jeux suivants donnent une mesure indépendante.</p></div>")
    if hc:
        acc = hc.get("exactitude_par_champ", {})
        mini = "".join(_tile(f"Exactitude : {_label(DASH_CHECK, k)}", _pct(v)) for k, v in acc.items())
        hidden_html = (f"<div class='card'><b>Jeu caché : 12 dossiers écrits à la main</b>"
                       f"<p class='sub'>Vrais PDF (dont un scan), formats de devis variés, description en français. Étiquettes écrites à partir "
                       f"du contrat et figées (empreinte SHA-256) avant la première exécution ; les écarts sont laissés tels quels.</p>"
                       f"<div class='kpis small'>{mini}</div><table>{head}{case_rows(hc.get('cas', []), True)}</table></div>")
    else:
        hidden_html = "<div class='card'><b>Jeu caché</b><p class='sub'>non calculé (python -m evaluation.metrics).</p></div>"

    if g_first:
        r1 = g_first["resume"]
        after_txt = (f"Après correction de ces deux règles, le même jeu donne <b>{g_after['resume']['dossiers_conformes']}/"
                     f"{g_after['resume']['dossiers']}</b> ; il a servi à trouver les défauts et n'est donc plus une mesure indépendante."
                     if g_after and g_after["resume"]["dossiers_conformes"] != r1["dossiers_conformes"] else "")
        indep_txt = (f" Nouvelle mesure indépendante après correction (graine {g_indep['resume']['seed']}, lancée une seule fois) : "
                     f"<b>{g_indep['resume']['dossiers_conformes']}/{g_indep['resume']['dossiers']}</b>, "
                     f"{g_indep['resume']['paiements_automatiques_a_tort']} paiement automatique à tort."
                     if g_indep else " Mesure indépendante après correction à lancer : <code>python -m evaluation.heldout --seed 2027</code>.")
        mini = "".join([
            _tile("Exactitude de la décision", _pct(r1["exactitude_decision"][0], 1)),
            _tile("Route sûre", _pct(r1["route_sure"][0]), "un humain chaque fois qu'il le faut"),
            _tile("Clauses requises citées", _pct(r1["clauses_requises_citees"][0])),
            _tile("Montant éligible exact", _pct(r1["montant_eligible_exact"][0]), "franchise déduite"),
            _tile("Taux de revue humaine", _pct(r1["taux_revue_humaine_obtenu"]), f"attendu {_pct(r1['taux_revue_humaine_attendu'])}"),
            _tile("Plantages", str(r1["plantages"])),
        ])
        generated_html = (f"<div class='card'><b>Jeu généré : {r1['dossiers']} dossiers nouveaux (graine {r1['seed']})</b>"
                          f"<p class='sub'>7 familles de scénarios, attendus fixés à partir des clauses du contrat. "
                          f"Chiffres de la <b>première exécution</b>, avant toute correction.</p>"
                          f"<div class='kpis small'>{mini}</div>{_family_table(g_first, True)}"
                          f"<p class='sub'>Les deux écarts ont révélé deux défauts réels de l'arbitre. {after_txt}{indep_txt}</p></div>")
    elif g_after:
        generated_html = (f"<div class='card'><b>Jeu généré : {g_after['resume']['dossiers']} dossiers</b>"
                          f"{_family_table(g_after, False)}</div>")
    else:
        generated_html = ("<div class='card'><b>Jeu généré</b><p class='sub'>lancer <code>python -m evaluation.heldout</code>.</p></div>")

    sample_html = ""
    if sp:
        comp = sp.get("comparaison_expected_evidence_store", [])
        sample_html = (f"<div class='card'><b>Dossier de démonstration de l'organisateur (data/sample-claim)</b>"
                       f"<p>{e(sp['decision']['claim_id'])} : {e(_outcome(sp['decision']))}. Faits conformes à "
                       f"<code>expected-evidence-store.json</code> : {sum(c['ok'] for c in comp)}/{len(comp)}.</p>"
                       f"<p class='sub'>Écart : cohérence « ambiguë », car les dates de la police ne sont pas fournies dans ce dossier ; "
                       f"le système préfère alors une revue humaine.</p></div>")

    # --- 2. Fraude --------------------------------------------------------------------------
    scores = sorted(fr["scores"].items())
    cm = fr["matrice_confusion"]
    rules_html = (f"<div class='card'><b>Score à règles sur les 4 cas</b> <span class='sub'>(seuil de revue fraude {_num(fr['seuil_revue'], 1)})</span>"
                  f"{hbars(scores, vmax=1.0, threshold=fr['seuil_revue'], threshold_label='seuil')}"
                  f"<p class='sub'>Positif = revue fraude. VP {cm['vrai_positif']} · FP {cm['faux_positif']} · FN {cm['faux_negatif']} · "
                  f"VN {cm['vrai_negatif']}. 4 cas seulement : indicatif. Une contradiction matérielle seule (devis antérieur, montant "
                  f"très supérieur au devis) envoie directement en revue fraude (clause C-04). Un score n'est jamais une preuve.</p></div>")
    links_path = RESULTS_DIR / "fraud" / "lien_signaux_regles.csv"
    if fm and best:
        mrows = "".join(
            f"<tr{' class=best' if t['modele'] == fm['modele_retenu'] else ''}><td>{e(_label(DASH_MODEL, t['modele']))}"
            f"{' <span class=sub>(retenu)</span>' if t['modele'] == fm['modele_retenu'] else ''}</td>"
            f"<td class='num'>{_num(t['precision'])}</td><td class='num'>{_num(t['rappel'])}</td><td class='num'>{_num(t['f1'])}</td>"
            f"<td class='num'>{_num(t['pr_auc'])}</td><td class='num'>{_num(t['roc_auc'])}</td><td class='num'>{_pct(t['exactitude'])}</td></tr>"
            for t in fm["test"])
        cmx = (f"<div class='cm'><div></div><div class='h'>prédit : fraude</div><div class='h'>prédit : pas fraude</div>"
               f"<div class='h'>réel : fraude</div><div class='c ok'>{best['vp']}<span>fraudes détectées</span></div>"
               f"<div class='c ko'>{best['fn']}<span>fraudes manquées</span></div>"
               f"<div class='h'>réel : pas fraude</div><div class='c ko'>{best['fp']}<span>honnêtes envoyés en revue</span></div>"
               f"<div class='c ok'>{_int(best['vn'])}<span>honnêtes acceptés</span></div></div>")
        top = [(r["variable"], round(r["perte_pr_auc"], 3)) for r in fm.get("top_variables", [])[:8]]
        ds, pr = fm["dataset"], fm["protocole"]
        links_html = ""
        if links_path.exists():
            import csv
            with links_path.open(encoding="utf-8") as fh:
                lrows = list(csv.DictReader(fh))
            links_html = ("<table><tr><th>Signal de VeriClaim</th><th>Ce que disent les données</th></tr>" + "".join(
                f"<tr><td>{e(r['signal_vericlaim'])}</td><td>{e(r['verdict'])}</td></tr>" for r in lrows) + "</table>")
        model_html = (
            f"<div class='card'><b>Modèle appris sur de vrais dossiers</b>"
            f"<p class='sub'>Vehicle Insurance Claim Fraud Detection (Kaggle, CC0) : {_int(ds['lignes_apres_nettoyage'])} dossiers, "
            f"{_pct(ds['taux_fraude'], 1)} de fraudes. Découpage {e(pr['split'].replace('stratifie', 'stratifié'))}, seuil choisi "
            f"sur la validation, test de {_int(pr['tailles']['test'])} dossiers utilisé une seule fois.</p>"
            f"<table><tr><th>Modèle (test)</th><th style='text-align:right'>Précision</th><th style='text-align:right'>Rappel</th>"
            f"<th style='text-align:right'>F1</th><th style='text-align:right'>PR-AUC</th><th style='text-align:right'>ROC-AUC</th>"
            f"<th style='text-align:right'>Exactitude</th></tr>{mrows}</table>"
            f"<p class='sub'>L'exactitude est trompeuse : la référence naïve atteint 94 % sans détecter une seule fraude.</p></div>"
            f"<div class='two'><div class='card'><b>Matrice de confusion du modèle retenu (test)</b>{cmx}"
            f"<p class='sub'>Un dossier signalé sur cinq est une vraie fraude : le modèle priorise la revue, il ne décide pas.</p></div>"
            f"<div class='card'><b>Variables les plus utiles</b> <span class='sub'>(perte de PR-AUC si on les mélange)</span>"
            f"{hbars(top)}</div></div>"
            + (f"<div class='card'><b>Les données confirment-elles les règles ?</b>{links_html}"
               f"<p class='sub'>Le modèle n'est pas branché sur la décision : ses variables n'existent pas dans les dossiers "
               f"synthétiques. Il sert à mesurer et à vérifier le sens des règles.</p></div>" if links_html else ""))
    else:
        model_html = ("<div class='card'><b>Modèle appris</b><p class='sub'>results/fraud/metrics.json absent "
                      "(notebook 01_fraud_eda_model.ipynb).</p></div>")

    # --- 3. Preuves, citations et robustesse ---------------------------------------------------------
    proofs = "".join([
        _tile("Citations qui existent", _pct(ci["taux_citations_existantes"]), "dans l'EvidenceStore ou le contrat"),
        _tile("Clauses attendues citées", _pct(ci["clauses_attendues_citees"])),
        _tile("Citations inventées rejetées", str(ci["test_arbitre_defaillant"]["citations_inventees_rejetees"]),
              f"décisions identiques après régénération : {ci['test_arbitre_defaillant']['decisions_identiques_apres_regeneration']}"),
        _tile("Erreurs de schéma", str(ci["erreurs_schema"]), "EvidenceStore validé à chaque dossier"),
    ])
    by_name: dict[str, list] = {}
    for p in pert["cas"]:
        by_name.setdefault(p["name"], []).append(p)
    pert_rows = "".join(
        f"<tr><td>{e(_label(DASH_PERTURBATION, name))}</td><td class='num'>{sum(x['pass'] for x in ps)} / {len(ps)}</td>"
        f"<td>{e(', '.join(sorted({_label(DASH_ROUTE, x['route']) for x in ps})))}</td>"
        f"<td>{e(', '.join(sorted({_label(DASH_STATE, er) for x in ps for er in x['errors'] if er != 'needs_human_review'})) or '-')}</td>"
        f"<td>{OK_BADGE if all(x['pass'] for x in ps) else KO_BADGE}</td></tr>"
        for name, ps in by_name.items())
    step_err = pert.get("erreurs_par_etape", {})
    step_rows = "".join(f"<tr><td>{e(k)}</td><td class='num'>{v['pannes_detectees']}</td><td class='num'>{v['executions']}</td></tr>"
                        for k, v in step_err.items())
    pert_html = (f"<div class='two'><div class='card'><b>{len(by_name)} perturbations appliquées aux 4 cas</b> "
                 f"<span class='sub'>(une seule chose modifiée à chaque fois ; la route « automatique » vient du cas 004, refusé par exclusion quoi qu'il arrive)</span>"
                 f"<table><tr><th>Perturbation</th><th style='text-align:right'>Réussies</th><th>Routes obtenues</th>"
                 f"<th>États signalés</th><th></th></tr>{pert_rows}</table></div>"
                 f"<div class='card'><b>Pannes détectées par étape</b> <span class='sub'>(sur toutes les perturbations)</span>"
                 f"<table><tr><th>Étape</th><th style='text-align:right'>Pannes</th><th style='text-align:right'>Exécutions</th></tr>"
                 f"{step_rows}</table><p class='sub'>Chaque panne devient un état explicite ; la chaîne va toujours jusqu'à une "
                 f"décision exploitable.</p></div></div>")

    # --- 4. Exploitation -------------------------------------------------------------------------
    lat = sorted(ex["latence_moyenne_par_agent_ms"].items(), key=lambda kv: -kv[1])
    fails = ex.get("taux_echec_par_agent", {})
    if fails and not any(fails.values()):
        fail_html = (f"<p><b>0 % d'échec</b> pour les {len(fails)} étapes sur les dossiers normaux.</p>"
                     f"<p class='sub'>Les pannes provoquées volontairement sont mesurées dans la section 3.</p>")
    else:
        fail_html = ("<table><tr><th>Agent</th><th style='text-align:right'>Échecs</th></tr>" + "".join(
            f"<tr><td>{e(k)}</td><td class='num'>{_pct(v)}</td></tr>" for k, v in sorted(fails.items())) + "</table>")
    ops = "".join([
        _tile("Latence moyenne à chaud", f"{ex['latence_moyenne_ms']:.0f} ms", f"{ex['repetitions']} répétitions des 4 cas"),
        _tile("Latence p95 à chaud", f"{ex['latence_p95_ms']:.0f} ms"),
        _tile("Démarrage à froid", "≈ 1 min", "chargement des modèles, une seule fois"),
        _tile("Coût par dossier", f"{ex['cout_estime_par_dossier_eur']:.2f} €".replace(".", ","), "CPU local, aucune API payante"),
    ])

    # --- 5. Vision ------------------------------------------------------------------------------------
    vision = m.get("vision_test_vehide")
    vis_html = "<p class='sub'>results/vision/test_metrics.json absent.</p>"
    vpath = RESULTS_DIR / "vision" / "test_metrics.json"
    if vision and vpath.exists():
        per = json.loads(vpath.read_text(encoding="utf-8")).get("par_classe_box", {})
        vis_html = (f"<p class='sub'>YOLOv8n-seg, split test VehiDE (1 162 images jamais vues à l'entraînement). "
                    f"mAP50 boîtes {_num(vision['box_mAP50'])}, masques {_num(vision['mask_mAP50'])}.</p>"
                    + grouped_hbars([(VISION_LABEL.get(k, k.replace("_", " ")), v["precision"], v["rappel"]) for k, v in per.items()],
                                    ("précision", "rappel")))
    vc = m.get("vision_chaine")
    vc_html = ("<p class='sub'>Mesure de l'agent complet sur les photos test (qualité, JPEG tronqués, latence CPU) : "
               "<code>python -m evaluation.eval_vision</code> sur la machine qui a le dataset VehiDE.</p>" if not vc else
               f"<p>{vc['images_evaluees']} photos test passées dans l'agent complet : rejet qualité "
               f"{_pct(vc.get('taux_rejet_qualite') or 0)}, JPEG tronqués {vc['jpeg_tronques']}, rappel « au moins un dommage » "
               f"{_num(vc.get('rappel_au_moins_un_dommage'))}, latence CPU {vc['latence_cpu_ms']['moyenne']} ms "
               f"(p95 {vc['latence_cpu_ms']['p95']} ms).</p>")
    demo_html = ""
    if demo:
        d = demo["decision"]
        imgs = [x for x in demo["evidence_store"]["evidences"] if x["source_type"] == "image"]
        irows = "".join(f"<tr><td><code>{e(x['evidence_id'])}</code></td><td>{e(x['claim'])}</td>"
                        f"<td class='num'>{_num(x['confidence'])}</td></tr>" for x in imgs)
        demo_html = (f"<div class='card'><b>Démonstration avec une vraie photo</b> <span class='sub'>(dossier CLM-SYN-001, "
                     f"dessin remplacé par une photo de voiture ; <code>python -m evaluation.demo_photo</code>)</span>"
                     f"<table><tr><th>Preuve image</th><th>Affirmation</th><th style='text-align:right'>Confiance</th></tr>{irows}</table>"
                     f"<p>Résultat : <b>{e(_outcome(d))}</b>, confiance {_num(d['confidence'])}. Sous le seuil de 0,7, l'arbitre ne paie pas "
                     f"seul : montant indicatif de 1 550 € à valider par un gestionnaire.</p></div>")

    nav = "".join(f"<a href='#{a}'>{e(t)}</a>" for a, t in [
        ("resume", "Résumé"), ("decision", "Décision et routage"), ("fraude", "Fraude"),
        ("preuves", "Preuves et robustesse"), ("exploitation", "Exploitation"), ("vision", "Vision"), ("limites", "Limites")])

    body = f"""<h1 id="resume">Tableau de bord d'évaluation</h1>
<p class="sub">Organisé selon les familles de métriques de RESULTS_EXPECTATIONS.md · recherche contrat : {e(str(m.get('contract_retrieval_mode')))}</p>
<nav class="toc">{nav}</nav>
<div class="kpis">{''.join(tiles)}</div>

{_section('decision', '1. Décision et routage', "Le système rend-il la bonne décision, l'envoie-t-il au bon endroit et cite-t-il le contrat ?")}
{official}
{hidden_html}
{generated_html}
{sample_html}

{_section('fraude', '2. Fraude', "Deux niveaux : le score explicable qui route les dossiers, et un modèle appris qui vérifie ces règles sur de vrais dossiers.")}
{rules_html}
{model_html}

{_section('preuves', '3. Preuves, citations et robustesse', "Chaque conclusion cite une preuve qui existe ; une pièce manquante, illisible ou piégée n'arrête jamais la chaîne.")}
<div class="kpis small">{proofs}</div>
{pert_html}

{_section('exploitation', '4. Exploitation', "Ce que coûte un dossier en temps et en argent, et quelle étape échoue.")}
<div class="kpis small">{ops}</div>
<div class="two"><div class="card"><b>Latence moyenne par étape</b>{hbars([(k, round(v, 2)) for k, v in lat], unit=' ms')}</div>
<div class="card"><b>Taux d'échec par agent</b> <span class="sub">(4 cas × {ex['repetitions']} répétitions)</span>{fail_html}
<p class="sub">Fonctionne hors ligne : sans accès à Hugging Face, le modèle de recherche déjà téléchargé est réutilisé.</p></div></div>

{_section('vision', '5. Vision', "Détecteur de dommages entraîné sur VehiDE, mesuré sur des images jamais vues, puis utilisé dans la chaîne complète.")}
<div class="card">{vis_html}{vc_html}</div>
{demo_html}

{_section('limites', '6. Limites et améliorations', "Ce qui reste fragile, mesuré ou non.")}
<div class="card"><ul class="lim">
<li>Peu de dossiers étiquetés (4 + 12 écrits par l'équipe, 35 générés) : chiffres indicatifs. Un jeu de 200 dossiers écrit par un tiers serait plus probant.</li>
<li>Le jeu généré a révélé deux défauts de l'arbitre, corrigés ensuite (contradiction unique → revue fraude ; photo sans dommage → décision « Indéterminé »). Sur ce même jeu, la mesure après correction n'est plus indépendante.</li>
<li>Règle prudente : une police de moins de 180 jours rend le dossier « ambigu » et bloque l'automatisation (écart CLM-HLD-012).</li>
<li>Poids des signaux de fraude fixés à la main ; le modèle appris confirme deux signaux mais n'est pas branché sur la décision.</li>
<li>Les images synthétiques du kit sont des dessins vectoriels (SVG) : l'agent lit leur structure (zone rouge, libellés du dessin) au lieu du modèle de vision. Sur une vraie photo, seul YOLO est utilisé.</li>
<li>Le détecteur d'images trouve mal les petites rayures et bosses (rappel 0,27 et 0,23) et ne localise pas la pièce du véhicule.</li>
<li>Recherche contrat : vol et bris de glace remontent C-01 ; l'arbitre vérifie donc toujours la garantie dans la police.</li>
<li>Non mesuré automatiquement : la part des citations qui soutiennent réellement la conclusion (seule leur existence est vérifiée), l'équité. Pas de modalité audio.</li></ul></div>"""
    return page("Tableau de bord", body)


# --- API JSON ------------------------------------------------------------------------------
@app.get("/api/claims")
def api_claims():
    _load()
    return [s["result"].decision.model_dump(mode="json") for s in STATE.values()]


@app.get("/api/claims/{claim_id}")
def api_claim(claim_id: str):
    return JSONResponse(_get(claim_id)["result"].to_dict())


@app.get("/api/metrics")
def api_metrics():
    return _metrics() or {}
