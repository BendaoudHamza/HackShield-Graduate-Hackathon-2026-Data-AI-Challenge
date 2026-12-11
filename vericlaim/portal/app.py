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
DECISION_LABEL = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Indetermine"}
RISK_LABEL = {"low": "faible", "medium": "moyen", "high": "eleve", "unknown": "inconnu"}
e = html.escape
OK_BADGE = '<span class="badge good"><i>✓</i>conforme</span>'
KO_BADGE = '<span class="badge critical"><i>✗</i>ecart</span>'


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
"""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} - VeriClaim</title>
<style>{CSS}</style></head><body><header><b>VeriClaim</b><a href="/">File de revue</a><a href="/dashboard">Tableau de bord</a>
<span class="sub" style="margin-left:auto">Prototype - donnees synthetiques</span></header><main>{body}</main></body></html>""")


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
                  else ("<span class='sub'>a revoir</span>" if d.needs_human_review else "<span class='sub'>-</span>"))
        amount = f"{d.eligible_amount_eur:.0f} EUR" if d.eligible_amount_eur is not None else "-"
        rows.append(f"<tr><td><a href='/claims/{e(d.claim_id)}'>{e(d.claim_id)}</a></td>"
                    f"<td>{DECISION_LABEL[d.decision]}</td><td>{badge_route(d.route)}</td>"
                    f"<td>{badge_risk(d.fraud_risk, d.fraud_score)}</td><td class='num'>{amount}</td>"
                    f"<td class='num'>{d.confidence:.2f}</td><td>{status}</td></tr>")
    n_review = sum(s["result"].decision.needs_human_review for s in STATE.values())
    body = f"""<h1>File de revue</h1><p class="sub">{len(STATE)} dossiers, dont {n_review} a revoir par un gestionnaire.
Recherche contrat : {'hybride BM25 + dense' if USE_DENSE else 'BM25'}.</p>
<div class="card"><table><tr><th>Dossier</th><th>Decision proposee</th><th>Route</th><th>Risque de fraude</th>
<th style="text-align:right">Montant eligible</th><th style="text-align:right">Confiance</th><th>Revue</th></tr>{''.join(rows)}</table></div>
<h2>Soumettre un dossier (JSON)</h2><div class="card"><form class="review" method="post" action="/submit">
<span class="sub">Les pieces jointes sont relatives a data/synthetic-dataset/. Exemple : copier CLM-SYN-001, changer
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
        raise HTTPException(400, "le dossier doit etre un objet JSON")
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
    issues = "".join(f"<li>{e(x)}</li>" for x in r.store.consistency.issues) or "<li class='sub'>aucun probleme</li>"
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
<p class="sub">Etat a la reception : {e(r.intake_status)} · latence totale {r.total_latency_ms:.0f} ms · etats : {e(errors)}</p>
<div class="grid"><div class="tile"><div class="l">Decision proposee</div><div class="v">{DECISION_LABEL[d.decision]}</div></div>
<div class="tile"><div class="l">Route</div><div style="margin-top:8px">{badge_route(d.route)}</div></div>
<div class="tile"><div class="l">Risque de fraude</div><div style="margin-top:8px">{badge_risk(d.fraud_risk, d.fraud_score)}</div></div>
<div class="tile"><div class="l">Montant eligible</div><div class="v">{amount}</div></div>
<div class="tile"><div class="l">Confiance</div><div class="v">{d.confidence:.2f}</div></div></div>
<div class="card" style="margin-top:16px"><b>Explication</b><p>{e(d.explanation)}</p><b>Preuves citees</b> (surlignees plus bas)<p>{cites}</p></div>
<div class="two"><div class="card"><b>Signaux de fraude</b> <span class="sub">(un signal n'est pas une preuve - clause C-04)</span><ul>{signals}</ul></div>
<div class="card"><b>Coherence : {e(r.store.consistency.status)}</b><ul>{issues}</ul></div></div>
<div class="two"><div class="card"><b>Decision du gestionnaire</b>
<form class="review" method="post" action="/claims/{e(claim_id)}/review">
<select name="action"><option value="valider">Valider la proposition</option><option value="couvrir">Couvrir</option>
<option value="refuser">Refuser</option><option value="demander_pieces">Demander des pieces</option>
<option value="transmettre_enquete">Transmettre a l'enquete fraude</option><option value="classer_sans_suite_fraude">Fraude non confirmee</option></select>
<input name="reviewer" placeholder="Nom du gestionnaire" required><textarea name="comment" rows="3" placeholder="Motif (obligatoire)" required></textarea>
<button type="submit">Enregistrer</button></form><b>Historique</b><ul>{history}</ul></div>
<div class="card"><b>Projet de lettre</b><pre>{e(r.letter)}</pre></div></div>
<h2>Pieces du dossier</h2><div class="card pieces grid">{''.join(pieces) or '<span class="sub">aucune</span>'}</div>
<h2>EvidenceStore ({len(r.store.evidences)} preuves)</h2><div class="card"><table><tr><th>evidence_id</th><th>source</th>
<th>Affirmation</th><th style="text-align:right">Conf.</th><th>Attributs</th></tr>{ev_rows}</table></div>
<h2>Trace de l'orchestrateur</h2><div class="card"><table><tr><th>Etape</th><th>Statut</th><th style="text-align:right">ms</th>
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
        out.append(f'<g><title>{e(label)} : {v:g}{unit}</title>'
                   f'<text x="{lw - 8}" y="{y + 12}" text-anchor="end">{e(label)}</text>'
                   f'<rect x="{lw}" y="{y}" width="{bw:.1f}" height="{bh}" rx="4" fill="var(--s1)"/>'
                   f'<text class="val" x="{lw + bw + 6:.1f}" y="{y + 12}">{v:g}{unit}</text></g>')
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
            out.append(f'<g><title>{e(label)} - {name} : {v:.2f}</title><rect x="{lw}" y="{yy}" width="{max(2, w * v):.1f}" '
                       f'height="{bh}" rx="3" fill="{color}"/><text class="val" x="{lw + w * v + 5:.1f}" y="{yy + 9}">{v:.2f}</text></g>')
    out.append(f'<line x1="{lw}" x2="{lw}" y1="0" y2="{h}" stroke="var(--axis)"/></svg>')
    return "".join(out)


def _metrics() -> dict | None:
    p = RESULTS_DIR / "metrics.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    m = _metrics()
    if not m:
        return page("Tableau de bord", "<h1>Tableau de bord</h1><p>Aucune metrique : lancer "
                                       "<code>python -m evaluation.metrics</code> puis recharger.</p>")
    dr, ex, ci, fr = m["decision_routage"], m["exploitation"], m["citations"], m["fraude_regles"]
    pert = m["robustesse_perturbations"]
    ho = m.get("jeu_test_cache") or {}
    fm = m.get("fraude_modele_appris")
    tiles = [("4 cas de l'organisateur", dr["cas_conformes"]),
             ("Jeu de test cache (gele)", ho.get("cas_conformes", "-")),
             (f"Perturbations reussies ({pert.get('n', len(pert['cas']))})", f"{pert['taux_reussite']:.0%}"),
             ("Decisions sans citation valide", f"{dr['taux_decisions_sans_citation_valide']:.0%}"),
             ("Paiements automatiques a tort", str(len(ho.get("automatique_a_tort", [])))),
             ("Citations inventees rejetees", str(ci["test_arbitre_defaillant"]["citations_inventees_rejetees"])),
             ("Latence moyenne / p95", f"{ex['latence_moyenne_ms']:.0f} / {ex['latence_p95_ms']:.0f} ms"),
             ("Cout par dossier", f"{ex['cout_estime_par_dossier_eur']:.2f} EUR")]
    tiles_html = "".join(f'<div class="tile"><div class="l">{e(l)}</div><div class="v">{e(v)}</div></div>' for l, v in tiles)

    def exp_txt(x):
        route = x.get("route") or "/".join(x.get("route_in", []))
        return f"{x['coverage_decision']} / {route} / {x.get('fraud_risk') or '-'}"

    def case_table(rows):
        return "".join(
            f"<tr><td>{e(r['claim_id'])}</td><td>{e(exp_txt(r['expected']))}</td>"
            f"<td>{e(r['got']['decision'])} / {e(r['got']['route'])} / {e(r['got']['fraud_risk'])}</td>"
            f"<td>{e(', '.join(c for c in r['got']['citations'] if c.startswith('C-')))}</td>"
            f"<td>{OK_BADGE if r['pass'] else KO_BADGE}"
            f"{'' if r['pass'] else ' <span class=sub>' + e(', '.join(k for k, v in r['checks'].items() if not v)) + '</span>'}</td></tr>"
            for r in rows)
    case_rows = case_table(dr["par_cas"])
    hold_rows = case_table(ho.get("cas", []))
    hold_html = (f"<table><tr><th>Dossier</th><th>Attendu</th><th>Obtenu</th><th>Clauses</th><th></th></tr>{hold_rows}</table>"
                 f"<p class='sub'>Exactitude par champ : {e(json.dumps(ho.get('exactitude_par_champ', {})))}. "
                 "Etiquettes ecrites a partir du contrat et figees (empreinte SHA-256) avant la premiere execution ; "
                 "les ecarts sont laisses tels quels.</p>") if ho else "<p class='sub'>non calcule</p>"
    by_name: dict[str, list] = {}
    for p in pert["cas"]:
        by_name.setdefault(p["name"], []).append(p)
    pert_rows = "".join(
        f"<tr><td>{e(name)}</td><td>{sum(x['pass'] for x in ps)}/{len(ps)}</td>"
        f"<td>{e(', '.join(sorted({x['route'] for x in ps})))}</td>"
        f"<td>{e(', '.join(sorted({er for x in ps for er in x['errors'] if er != 'needs_human_review'})) or '-')}</td>"
        f"<td>{OK_BADGE if all(x['pass'] for x in ps) else KO_BADGE}</td></tr>"
        for name, ps in by_name.items())
    step_err = pert.get("erreurs_par_etape", {})
    step_html = "".join(f"<tr><td>{e(k)}</td><td class='num'>{v['pannes_detectees']}</td><td class='num'>{v['executions']}</td></tr>"
                        for k, v in step_err.items())
    lat = sorted(ex["latence_moyenne_par_agent_ms"].items(), key=lambda kv: -kv[1])
    scores = sorted(fr["scores"].items())
    cm = fr["matrice_confusion"]
    vision = m.get("vision_test_vehide")
    vis_html = "<p class='sub'>results/vision/test_metrics.json absent.</p>"
    vpath = RESULTS_DIR / "vision" / "test_metrics.json"
    if vision and vpath.exists():
        per = json.loads(vpath.read_text(encoding="utf-8")).get("par_classe_box", {})
        vis_html = (f"<p class='sub'>YOLOv8n-seg, split test VehiDE (images jamais vues a l'entrainement). "
                    f"mAP50 boites {vision['box_mAP50']:.2f}, masques {vision['mask_mAP50']:.2f}.</p>"
                    + grouped_hbars([(k, v["precision"], v["rappel"]) for k, v in per.items()], ("precision", "rappel")))
    vc = m.get("vision_chaine")
    vc_html = ("<p class='sub'>Lancer <code>python -m evaluation.eval_vision</code> sur la machine qui a le dataset.</p>"
               if not vc else
               f"<p>{vc['images_evaluees']} photos test passees dans l'agent complet : rejet qualite "
               f"{(vc.get('taux_rejet_qualite') or 0):.0%}, JPEG tronques {vc['jpeg_tronques']}, rappel « au moins un dommage » "
               f"{vc.get('rappel_au_moins_un_dommage')}, micro precision {vc['micro']['precision']} / rappel {vc['micro']['rappel']}, "
               f"latence CPU {vc['latence_cpu_ms']['moyenne']} ms (p95 {vc['latence_cpu_ms']['p95']} ms).</p>")
    ab = None
    ab_path = RESULTS_DIR / "vision" / "ablation.json"
    if ab_path.exists():
        try:
            ab = json.loads(ab_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ab = None
    if ab:
        conf = ab.get("A_confiance_moyenne_detection", {})
        vc_html += (f"<p><b>Ablation</b> ({ab['photos']} vraies photos, dossier CLM-SYN-001) : la vision change la route "
                    f"dans {ab['dossiers_dont_la_route_change_A_vs_B']} dossiers sur {ab['photos']} ; "
                    f"{ab['A_acceptations_automatiques']} acceptations automatiques avec la vision, 0 sans (detecteur "
                    f"aveugle ou sans photo : revue humaine) ; paiements automatiques sans dommage detecte : "
                    f"{ab['A_paiements_automatiques_sans_dommage_detecte']}. Confiance moyenne de detection : "
                    f"{conf.get('routes_automatiques')} (automatique) contre {conf.get('revues')} (revue).</p>")
    if fm and isinstance(fm.get("test"), list):
        retenu = fm.get("modele_retenu")
        rows = "".join(
            f"<tr><td>{e(t['modele'])}{' (retenu)' if t['modele'] == retenu else ''}</td><td class='num'>{t['roc_auc']}</td>"
            f"<td class='num'>{t['pr_auc']}</td><td class='num'>{t['precision']}</td><td class='num'>{t['rappel']}</td>"
            f"<td class='num'>{t['f1']}</td><td class='num'>{t['vp']} / {t['fp']} / {t['fn']}</td></tr>" for t in fm["test"])
        best = next((t for t in fm["test"] if t["modele"] == retenu), fm["test"][-1])
        prot = fm.get("protocole", {})
        top = ", ".join(v["variable"] for v in fm.get("top_variables", [])[:5])
        fm_html = (f"<p class='sub'>{e(str(prot.get('split', '')))}, graine {e(str(prot.get('graine', '')))}, seuil : "
                   f"{e(str(prot.get('seuil', '')))} ; test utilise une seule fois. Taux de fraude "
                   f"{fm.get('dataset', {}).get('taux_fraude', '')}.</p>"
                   f"<div class='grid'><div class='tile'><div class='l'>ROC-AUC test ({e(str(retenu))})</div>"
                   f"<div class='v'>{best['roc_auc']}</div></div><div class='tile'><div class='l'>PR-AUC test</div>"
                   f"<div class='v'>{best['pr_auc']}</div></div></div>"
                   "<table><tr><th>Modele</th><th>ROC-AUC</th><th>PR-AUC</th><th>Precision</th><th>Rappel</th><th>F1</th>"
                   f"<th>VP / FP / FN</th></tr>{rows}</table>"
                   f"<p class='sub'>Variables les plus utiles : {e(top)}. Precision faible : un score est un motif de revue, "
                   "jamais une preuve. Detail : notebooks/01_fraud_eda_model.ipynb.</p>")
    elif fm:
        fm_html = f"<pre>{e(json.dumps(fm, indent=2, ensure_ascii=False))[:2000]}</pre>"
    else:
        fm_html = "<p class='sub'>results/fraud/metrics.json absent (notebooks/01_fraud_eda_model.ipynb).</p>"
    sp = m.get("sample_claim_organisateur")
    sp_html = ("" if not sp else
               f"<p>{e(sp['decision']['claim_id'])} : {e(sp['decision']['decision'])} / {e(sp['decision']['route'])}. "
               f"Faits conformes a expected-evidence-store.json : "
               f"{sum(c['ok'] for c in sp['comparaison_expected_evidence_store'])}/{len(sp['comparaison_expected_evidence_store'])} "
               "(ecart : coherence « ambigue » car les dates de la police ne sont pas fournies dans ce dossier).</p>")
    body = f"""<h1>Tableau de bord d'evaluation</h1>
<p class="sub">{e(m['jeu'])} · recherche contrat : {e(str(m.get('contract_retrieval_mode')))} · {ex['repetitions']} repetitions pour la latence</p>
<div class="grid">{tiles_html}</div>
<h2>Decisions sur les 4 cas de l'organisateur</h2><div class="card"><table><tr><th>Dossier</th><th>Attendu (decision / route / risque)</th>
<th>Obtenu</th><th>Clauses citees</th><th></th></tr>{case_rows}</table>
<p class="sub">Precision du routage automatique {dr['precision_routage_automatique']} · rappel revue humaine {dr['rappel_revue_humaine']}
· taux de revue {dr['taux_abstention_revue']:.0%}</p></div>
<h2>Jeu de test cache (12 dossiers jamais utilises pour regler les regles)</h2><div class="card">{hold_html}</div>
<div class="two"><div class="card"><b>Score de fraude des 4 cas</b> <span class="sub">(seuil de revue {fr['seuil_revue']})</span>
{hbars(scores, vmax=1.0, threshold=fr['seuil_revue'], threshold_label='seuil')}
<p class="sub">Positif = revue fraude. VP {cm['vrai_positif']} · FP {cm['faux_positif']} · FN {cm['faux_negatif']} · VN {cm['vrai_negatif']}. {e(fr['remarque'])}</p></div>
<div class="card"><b>Modele de fraude appris (fraud_oracle, CC0)</b>{fm_html}</div></div>
<h2>Robustesse : {pert.get('n', len(pert['cas']))} perturbations sur les 4 cas</h2><div class="two">
<div class="card"><table><tr><th>Perturbation</th><th>Reussies</th><th>Routes obtenues</th><th>Etats d'erreur</th><th></th></tr>{pert_rows}</table></div>
<div class="card"><b>Pannes detectees par etape</b> <span class="sub">(sur toutes les perturbations)</span>
<table><tr><th>Etape</th><th style="text-align:right">Pannes</th><th style="text-align:right">Executions</th></tr>{step_html}</table></div></div>
<div class="two"><div class="card"><b>Vision : precision et rappel par classe (boites)</b>{vis_html}</div>
<div class="card"><b>Vision dans la chaine</b>{vc_html}<b>Latence moyenne par etape (ms)</b>{hbars([(k, round(v, 2)) for k, v in lat], unit=' ms')}</div></div>
<h2>Dossier de demonstration de l'organisateur (data/sample-claim)</h2><div class="card">{sp_html}</div>
<h2>Limites connues</h2><div class="card"><ul>
<li>Peu de dossiers etiquetes (4 + 12, ecrits par l'equipe) : chiffres indicatifs ; un jeu de 200 dossiers ecrit par un tiers serait plus probant.</li>
<li>Poids des signaux de fraude fixes a la main ; le modele appris (fraud_oracle) n'est pas branche sur la decision : ses variables n'existent pas dans les dossiers synthetiques.</li>
<li>Regle prudente : une police de moins de 180 jours rend le dossier « ambigu » et bloque l'automatisation (ecart HLD-012).</li>
<li>Le detecteur d'images trouve mal les petites rayures et bosses et ne localise pas la piece du vehicule.</li>
<li>Recherche contrat : vol et bris de glace remontent C-01 ; l'arbitre verifie donc toujours la garantie dans la police.</li>
<li>Pas de modalite audio. Un score de fraude n'est jamais une preuve : il route vers une revue humaine.</li></ul></div>"""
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
