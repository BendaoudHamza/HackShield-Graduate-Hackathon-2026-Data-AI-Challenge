"""Portail de revue humaine (A4) et tableau de bord d'evaluation (A5).

Lancement : python -m vericlaim.portal   (ou : uvicorn vericlaim.portal.app:app)

Pages (barre laterale a gauche sur toutes les pages) :
- /                      file de revue : tous les dossiers, ceux a revoir en premier
- /claims/{id}           dossier, dans l'ordre du deroule impose (SUBMISSION.md) : 1. dossier entrant,
                         2. sorties des agents specialistes, 3. EvidenceStore, 4. decision, citations et score
                         de fraude, 5. cas degrade en un clic, puis revue humaine, lettre et trace
- POST /claims/{id}/degrade   rejoue le dossier avec UNE modification (piece supprimee, date, fichier illisible)
- POST /claims/{id}/review    decision du gestionnaire -> journal d'audit results/reviews.jsonl
- /tester                tester un dossier avec une vraie photo de dommage, ou un dossier JSON
- /dashboard             metriques d'evaluation, dans l'ordre de RESULTS_EXPECTATIONS.md
- /jury                  lancement, modeles utilises, code a examiner, questions de soutenance
- /api/claims, /api/claims/{id}, /api/metrics   JSON

Le gestionnaire voit les pieces brutes (il n'est pas aveugle) ; l'arbitre automatique, lui,
n'a vu que l'EvidenceStore. Toute action humaine est journalisee avec son auteur et sa date.
"""
from __future__ import annotations

import copy
import html
import json
import os
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from vericlaim.agents.checks import run_checks
from vericlaim.config import FRAUD_REVIEW_THRESHOLD, RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import ClaimResult, process_claim
from vericlaim.validators.support import check_support

app = FastAPI(title="VeriClaim - portail de revue")
USE_DENSE = os.environ.get("VERICLAIM_DENSE", "1") != "0"
REVIEWS_PATH = RESULTS_DIR / "reviews.jsonl"
UPLOAD_DIR = RESULTS_DIR / "uploads"          # photos deposees dans le portail : jamais commitees (.gitignore)
STATE: dict[str, dict] = {}       # claim_id -> {"result", "raw", "base_dir", "origin", "change"}
POLICIES: list[dict] = []
WORK = Path(tempfile.mkdtemp(prefix="vericlaim-portal-"))   # copies de travail des cas degrades

ROUTE_LABEL = {"automatic": ("Automatique", "good", "✓"), "human_review": ("Revue humaine", "warning", "!"),
               "fraud_review": ("Revue fraude", "serious", "⚑")}
DECISION_LABEL = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Indéterminé"}
RISK_LABEL = {"low": "faible", "medium": "moyen", "high": "élevé", "unknown": "inconnu"}
SOURCE_LABEL = {"form": "formulaire", "image": "image", "pdf": "devis", "document": "document", "contract": "contrat"}
STATUS_LABEL = {"soutient": ("soutient", "good", "✓"), "contexte": ("contexte", "warning", "·"),
                "contredit": ("contredit", "critical", "✗")}
CASE_TITLE = {"CLM-SYN-001": "Dossier normal : collision couverte",
              "CLM-SYN-002": "Dossier incomplet : devis manquant",
              "CLM-SYN-003": "Dossier suspect : contradictions",
              "CLM-SYN-004": "Dossier exclu : panne mécanique"}
e = html.escape
OK_BADGE = '<span class="badge good"><i>✓</i>conforme</span>'
KO_BADGE = '<span class="badge critical"><i>✗</i>écart</span>'
EXISTS_BADGE = '<span class="badge good"><i>✓</i>existe</span>'
ABSENT_BADGE = '<span class="badge critical"><i>✗</i>absente</span>'


# --- Donnees ------------------------------------------------------------------------
def _load() -> None:
    if STATE:
        return
    POLICIES.extend(json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8")))
    for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8")):
        _run(c, SYNTHETIC_DIR, origin="organisateur")


def _run(raw: dict, base_dir: Path, origin: str = "soumis", change: str = "", detector=None) -> ClaimResult:
    r = process_claim(raw, POLICIES, base_dir, use_dense=USE_DENSE, image_detector=detector)
    STATE[r.claim_id] = {"result": r, "raw": raw, "base_dir": base_dir, "origin": origin, "change": change}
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


def _policy(policy_id: str | None) -> dict | None:
    return next((p for p in POLICIES if p.get("policy_id") == policy_id), None)


# --- Mise en page ---------------------------------------------------------------------
CSS = """
:root{color-scheme:light;--page:#f6f6f4;--surface:#fff;--ink:#191919;--ink2:#666;--line:#e7e7e7;--axis:#c2c2c2;
--s1:#257de0;--s2:#f47230;--good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d;--hl:#fff6d6;
--ring:rgba(11,11,11,.10);--side:#14213d;--side2:#22325a;--sideink:#dfe6f3}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
--line:#303030;--axis:#474747;--s1:#338ced;--s2:#e76624;--good:#0aac23;--hl:#3a3218;--ring:rgba(255,255,255,.10);--side:#0f1628;--side2:#1c2744}}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--page);color:var(--ink);
display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}
aside.side{position:sticky;top:0;height:100vh;overflow:auto;background:var(--side);color:var(--sideink);padding:18px 12px 24px}
aside .brand{display:flex;align-items:center;gap:10px;padding:0 8px 14px;border-bottom:1px solid var(--side2);margin-bottom:10px}
aside .logo{width:30px;height:30px;border-radius:8px;background:var(--s1);display:grid;place-items:center;font-weight:700;color:#fff}
aside .brand b{font-size:16px;color:#fff;display:block}aside .brand span{font-size:11px;opacity:.7}
aside h6{margin:16px 8px 6px;font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;opacity:.55;font-weight:600}
aside a{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:7px;color:var(--sideink);text-decoration:none;font-size:13.5px}
aside a:hover{background:var(--side2)}aside a.act{background:var(--s1);color:#fff}
aside a.sub2{padding-left:26px;font-size:12.5px;opacity:.85}aside .dot{width:8px;height:8px;border-radius:50%;flex:none}
aside .foot{margin:18px 8px 0;font-size:11px;opacity:.55}
main{max-width:1180px;width:100%;padding:26px 34px 60px}h1{font-size:23px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
.crumb{font-size:12px;color:var(--ink2);margin-bottom:6px}.crumb a{color:var(--ink2)}
.sub{color:var(--ink2)}.card{background:var(--surface);border:1px solid var(--ring);border-radius:10px;padding:16px;margin-bottom:16px}
.card>b:first-child{display:block;margin-bottom:6px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--ink2);font-weight:600;font-size:12px}tr.cited td{background:var(--hl)}td.num{text-align:right}
table.kv th{width:38%;font-size:13px;font-weight:500}
.badge{display:inline-flex;gap:6px;align-items:center;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--ring);white-space:nowrap}
.badge i{font-style:normal;display:inline-grid;place-items:center;width:16px;height:16px;border-radius:50%;color:#0b0b0b;font-size:11px}
.good i{background:var(--good);color:#fff}.warning i{background:var(--warning)}.serious i{background:var(--serious)}.critical i{background:var(--critical);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.tile{background:var(--surface);border:1px solid var(--ring);border-radius:10px;padding:14px}
.tile .v{font-size:26px;font-weight:650}.tile .l{color:var(--ink2);font-size:12px}
code{font:12px ui-monospace,Consolas,monospace}pre{white-space:pre-wrap;font:13px ui-monospace,Consolas,monospace;margin:0}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}.three{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
@media(max-width:1100px){.three{grid-template-columns:1fr 1fr}}@media(max-width:900px){.two,.three{grid-template-columns:1fr}}
.pieces{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.piece{border:1px solid var(--line);border-radius:8px;padding:10px;background:var(--surface)}
.piece img{width:100%;max-height:300px;object-fit:contain;border-radius:6px;background:#fff;display:block}
.piece pre{max-height:300px;overflow:auto;background:var(--page);padding:8px;border-radius:6px;font-size:12px}
.piece .cap{display:flex;justify-content:space-between;gap:8px;margin-top:6px;font-size:12px;color:var(--ink2)}
form.review{display:grid;gap:8px}select,input,textarea,button{font:inherit;padding:6px 8px;border:1px solid var(--axis);border-radius:6px;background:var(--surface);color:var(--ink)}
button{background:var(--s1);color:#fff;border:0;cursor:pointer;font-weight:600;padding:8px 12px}button.ghost{background:var(--surface);color:var(--ink);border:1px solid var(--axis)}
a{color:var(--s1)}svg text{fill:var(--ink2);font-size:11px}svg .val{fill:var(--ink);font-size:11px}
.legend{display:flex;gap:14px;color:var(--ink2);font-size:12px;margin:4px 0 8px}.legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;background:var(--c)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0 8px}.kpis.small{grid-template-columns:repeat(auto-fit,minmax(160px,1fr));margin:8px 0 16px}
.kpis .tile .v{font-size:24px}.kpis.small .tile .v{font-size:20px}.tile .n{color:var(--ink2);font-size:12px;margin-top:4px}
.tile.good{border-color:var(--good);box-shadow:inset 4px 0 0 var(--good)}
nav.toc{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}nav.toc a{padding:4px 10px;border:1px solid var(--ring);border-radius:999px;background:var(--surface);color:var(--ink);text-decoration:none;font-size:13px}
nav.toc a:hover{border-color:var(--s1)}h2.sec{font-size:19px;margin:36px 0 2px;padding-top:12px;border-top:1px solid var(--line);scroll-margin-top:12px}
h2.step{display:flex;align-items:center;gap:10px;font-size:18px;margin:34px 0 4px;scroll-margin-top:12px}
h2.step .n{width:28px;height:28px;border-radius:50%;background:var(--s1);color:#fff;display:grid;place-items:center;font-size:14px;flex:none}
p.lead{color:var(--ink2);margin:0 0 12px}.card>svg{max-width:640px;display:block}tr.best td{background:var(--hl)}ul.lim li{margin-bottom:6px}.nw{white-space:nowrap}
.cm{display:grid;grid-template-columns:110px 1fr 1fr;gap:6px;margin:12px 0;font-variant-numeric:tabular-nums}
.cm .h{color:var(--ink2);font-size:12px;display:flex;align-items:center;justify-content:center;text-align:center}
.cm .c{border-radius:8px;padding:12px;text-align:center;font-size:22px;font-weight:650}.cm .c span{display:block;font-size:11px;font-weight:400;color:var(--ink2)}
.cm .ok{background:color-mix(in srgb,var(--good) 14%,transparent)}.cm .ko{background:color-mix(in srgb,var(--critical) 12%,transparent)}
.banner{border-radius:10px;padding:12px 16px;margin:10px 0 4px;border:1px solid var(--ring);display:flex;gap:12px;align-items:center}
.banner.good{background:color-mix(in srgb,var(--good) 10%,var(--surface))}.banner.warning{background:color-mix(in srgb,var(--warning) 16%,var(--surface))}
.banner.serious{background:color-mix(in srgb,var(--serious) 16%,var(--surface))}.banner.info{background:color-mix(in srgb,var(--s1) 10%,var(--surface))}
.ev{padding:6px 0;border-bottom:1px dashed var(--line);font-size:13px}.ev:last-child{border:0}.ev code{color:var(--s1)}
.agent{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px}
.degrade{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}.degrade form{display:grid;gap:6px}
.meter{position:relative;height:12px;border-radius:6px;background:linear-gradient(90deg,color-mix(in srgb,var(--good) 35%,transparent),color-mix(in srgb,var(--warning) 45%,transparent) 50%,color-mix(in srgb,var(--critical) 40%,transparent));margin:12px 0 34px}
.meter .mk{position:absolute;top:-4px;width:4px;height:20px;border-radius:2px;background:var(--ink)}
.meter .th{position:absolute;top:-6px;height:24px;border-left:2px dashed var(--critical)}.meter .th span{position:absolute;top:24px;left:-14px;font-size:11px;color:var(--ink2)}
@media(max-width:900px){body{grid-template-columns:1fr}aside.side{position:static;height:auto}}
"""

DASH_SECTIONS = [("tests", "1. Tests minimaux"), ("decision", "2. Décision et routage"), ("fraude", "3. Fraude"),
                 ("preuves", "4. Extraction et preuves"), ("exploitation", "5. Exploitation"), ("limites", "6. Limites")]
ROUTE_DOT = {"automatic": "var(--good)", "human_review": "var(--warning)", "fraud_review": "var(--serious)"}


def _sidebar(active: str) -> str:
    def link(href: str, label: str, key: str, cls: str = "", dot: str = "") -> str:
        d = f"<span class='dot' style='background:{dot}'></span>" if dot else ""
        return f"<a href='{href}' class='{cls} {'act' if key == active else ''}'>{d}{e(label)}</a>"

    if STATE:
        claims = [(cid, s["result"].decision.route) for cid, s in STATE.items()]
    else:
        try:
            claims = [(c["claim_id"], "") for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            claims = []
    dossiers = "".join(link(f"/claims/{e(cid)}", cid, f"claim:{cid}", dot=ROUTE_DOT.get(route, "var(--axis)"))
                       for cid, route in claims)
    dash = "".join(link(f"/dashboard#{a}", t, f"dash:{a}", "sub2") for a, t in DASH_SECTIONS)
    return f"""<aside class="side"><div class="brand"><div class="logo">V</div><div><b>VeriClaim</b>
<span>Sinistres auto · équipe Netro</span></div></div>
<h6>Démonstration</h6>{link('/', 'File de revue', 'queue')}{link('/tester', 'Tester un dossier', 'tester')}
<h6>Dossiers</h6>{dossiers}
<h6>Évaluation</h6>{link('/dashboard', 'Tableau de bord', 'dashboard')}{dash}
<h6>Pour le jury</h6>{link('/jury', 'Guide du jury', 'jury')}{link('/api/claims', 'API JSON', 'api')}
<div class="foot">Prototype · données synthétiques<br>Aucune décision d'assurance réelle.</div></aside>"""


def page(title: str, body: str, active: str = "") -> HTMLResponse:
    return HTMLResponse(f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} - VeriClaim</title>
<style>{CSS}</style></head><body>{_sidebar(active)}<main>{body}</main></body></html>""")


def fr(x: float, d: int = 2) -> str:
    """Nombre au format francais (virgule decimale)."""
    return f"{x:.{d}f}".replace(".", ",")


def badge_route(route: str) -> str:
    label, cls, icon = ROUTE_LABEL.get(route, (route, "warning", "?"))
    return f'<span class="badge {cls}"><i>{icon}</i>{label}</span>'


def badge_risk(risk: str, score: float) -> str:
    cls = {"low": "good", "medium": "warning", "high": "serious", "unknown": "warning"}.get(risk, "warning")
    icon = {"low": "✓", "medium": "!", "high": "⚑", "unknown": "?"}.get(risk, "?")
    return f'<span class="badge {cls}"><i>{icon}</i>{RISK_LABEL.get(risk, risk)} ({fr(score)})</span>'


def badge_status(status: str) -> str:
    cls = {"ok": "good", "low": "good", "consistent": "good", "automatic": "good"}.get(status, "warning")
    icon = "✓" if cls == "good" else "!"
    return f'<span class="badge {cls}"><i>{icon}</i>{e(status)}</span>'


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
        amount = f"{d.eligible_amount_eur:.0f} €" if d.eligible_amount_eur is not None else "-"
        what = CASE_TITLE.get(d.claim_id) or s.get("change") or {"photo": "Vraie photo déposée"}.get(s.get("origin"), "Dossier soumis")
        rows.append(f"<tr><td><a href='/claims/{e(d.claim_id)}'><b>{e(d.claim_id)}</b></a><div class='sub'>{e(what)}</div></td>"
                    f"<td>{DECISION_LABEL[d.decision]}</td><td>{badge_route(d.route)}</td>"
                    f"<td>{badge_risk(d.fraud_risk, d.fraud_score)}</td><td class='num'>{amount}</td>"
                    f"<td class='num'>{fr(d.confidence)}</td><td>{status}</td></tr>")
    n_review = sum(s["result"].decision.needs_human_review for s in STATE.values())
    n_auto = len(STATE) - n_review
    body = f"""<h1>File de revue</h1>
<p class="sub">Chaque dossier est traité par la chaîne complète. Les dossiers que le système refuse de trancher seul
remontent en premier ; un gestionnaire les valide ou les corrige, avec un motif obligatoire.</p>
<div class="kpis small">
<div class="tile"><div class="l">Dossiers</div><div class="v">{len(STATE)}</div></div>
<div class="tile"><div class="l">À revoir par un humain</div><div class="v">{n_review}</div></div>
<div class="tile"><div class="l">Traités automatiquement</div><div class="v">{n_auto}</div></div>
<div class="tile"><div class="l">Recherche contrat</div><div class="v" style="font-size:16px;margin-top:6px">{'BM25 + dense' if USE_DENSE else 'BM25'}</div></div></div>
<div class="card"><table><tr><th>Dossier</th><th>Décision proposée</th><th>Route</th><th>Risque de fraude</th>
<th style="text-align:right">Montant éligible</th><th style="text-align:right">Confiance</th><th>Revue</th></tr>{''.join(rows)}</table></div>
<p class="sub">Pour la démonstration : ouvrir <a href="/claims/CLM-SYN-001">CLM-SYN-001</a> (dossier normal) puis
<a href="/claims/CLM-SYN-003">CLM-SYN-003</a> (dossier suspect), et lancer un cas dégradé depuis la page d'un dossier.</p>"""
    return page("File de revue", body, "queue")


# --- Detail d'un dossier ---------------------------------------------------------------
def _piece_html(claim_id: str, i: int, ref: str, base_dir: Path) -> str:
    ext = Path(ref).suffix.lower()
    name = Path(ref).name
    path = (base_dir / ref).resolve() if not Path(ref).is_absolute() else Path(ref)
    exists = path.is_file()
    url = f"/claims/{e(claim_id)}/attachment/{i}"
    if not exists:
        inner = "<p class='sub'>pièce absente du dossier</p>"
        kind = "manquante"
    elif ext in (".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        inner = f"<a href='{url}' target='_blank'><img src='{url}' alt='{e(name)}'></a>"
        kind = "dessin vectoriel (kit)" if ext == ".svg" else "photo"
    elif ext == ".txt":
        try:
            txt = path.read_text(encoding="utf-8", errors="replace")[:1500]
        except OSError:
            txt = ""
        inner = f"<pre>{e(txt)}</pre>"
        kind = "document texte"
    else:
        inner = f"<p><a href='{url}' target='_blank'>Ouvrir {e(name)}</a></p>"
        kind = {".pdf": "PDF"}.get(ext, ext or "fichier")
    return f"<div class='piece'>{inner}<div class='cap'><span>{e(name)}</span><span>{e(kind)}</span></div></div>"


def _ev_lines(evs) -> str:
    return "".join(f"<div class='ev'><a href='#{e(x.evidence_id)}'><code>{e(x.evidence_id)}</code></a> "
                   f"<span class='sub'>({fr(x.confidence)})</span><br>{e(x.claim)}</div>" for x in evs) \
        or "<p class='sub'>aucune preuve produite</p>"


def _step(r: ClaimResult, prefix: str) -> str:
    st = [s for s in r.steps if s.name == prefix or s.name.startswith(prefix + ":")]
    if not st:
        return "<span class='sub'>non exécuté</span>"
    worst = next((s for s in st if s.status not in ("ok",)), st[0])
    ms = sum(s.latency_ms for s in st)
    return f"{badge_status(worst.status)} <span class='sub'>{ms:.0f} ms</span>"


@app.get("/claims/{claim_id}", response_class=HTMLResponse)
def claim_page(claim_id: str):
    s = _get(claim_id)
    r: ClaimResult = s["result"]
    d = r.decision
    raw = s["raw"] if isinstance(s["raw"], dict) else {}
    cited = set(d.citations)
    evs = r.store.evidences
    by_id = {x.evidence_id: x for x in evs}
    support = {x["citation"]: x for x in check_support(d, evs)}
    findings = run_checks(evs)

    # En-tete
    amount = f"{d.eligible_amount_eur:.2f} €".replace(".", ",") if d.eligible_amount_eur is not None else "-"
    errors = ", ".join(x.value for x in d.errors) or "aucun"
    route_txt = {"automatic": ("good", "Décision automatique : le dossier est complet, cohérent et couvert par une clause citée."
                               if d.decision == "covered" else "Décision automatique : une clause du contrat tranche sans ambiguïté."),
                 "human_review": ("warning", "Transmis à un gestionnaire : le système ne tranche pas seul (pièce manquante, "
                                  "incohérence ou confiance insuffisante)."),
                 "fraud_review": ("serious", "Transmis en revue fraude : des contradictions sont signalées. Ce n'est pas une "
                                  "accusation : un humain vérifie.")}[d.route]
    origin = ""
    if s.get("change"):
        origin = (f"<div class='banner info'><b>Cas dégradé</b> {e(s['change'])} "
                  f"<a href='/claims/{e(s['origin'])}'>← dossier d'origine {e(s['origin'])}</a></div>"
                  if s["origin"] in STATE else f"<div class='banner info'>{e(s['change'])}</div>")

    # 1. Dossier entrant
    inc = raw.get("incident") or {}
    pol = _policy(raw.get("policy_id"))
    decl = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in [
        ("Police", e(str(raw.get("policy_id", "-")))), ("Date du sinistre", e(str(inc.get("date", "-")))),
        ("Type déclaré", e(str(inc.get("type", "-")))), ("Description", e(str(inc.get("description", "-")))),
        ("Montant déclaré", f"{raw['estimated_amount_eur']} €" if raw.get("estimated_amount_eur") is not None else "-"),
        ("Déclaré par", e(str(raw.get("reported_by", "-")))), ("Pièces jointes", str(len(raw.get("attachments", []))))])
    poltab = ("<p class='sub'>police introuvable</p>" if not pol else "".join(
        f"<tr><th>{k}</th><td>{e(str(v))}</td></tr>" for k, v in [
            ("Produit", pol.get("product")), ("Garanties", ", ".join(pol.get("coverage", []))),
            ("Franchise", f"{pol.get('deductible_eur')} €"), ("Période", f"{pol.get('effective_from')} → {pol.get('effective_to')}")]))
    pieces = "".join(_piece_html(claim_id, i, ref, s["base_dir"]) for i, ref in enumerate(raw.get("attachments", [])))

    # 2. Agents specialistes
    def src(*types):
        return [x for x in evs if x.source_type in types and not x.evidence_id.startswith("ev-contract")]
    contract_evs = [x for x in evs if x.evidence_id.startswith("ev-contract")]
    policy_evs = [x for x in evs if x.source_type == "contract" and not x.evidence_id.startswith("ev-contract")]
    clauses = "".join(f"<div class='ev'><a href='#{e(x.evidence_id)}'><code>{e(x.attributes.get('clause_id', ''))}</code></a> "
                      f"{e(x.attributes.get('title', ''))} <span class='sub'>score {fr(x.attributes.get('retrieval_score', 0))}</span></div>"
                      for x in contract_evs)
    issues = "".join(f"<li>{e(x)}</li>" for x in r.store.consistency.issues) or "<li class='sub'>aucune incohérence</li>"
    agents = f"""<div class="three">
<div class="card"><div class="agent"><b>Formulaire</b>{_step(r, 'form')}</div>{_ev_lines(src('form'))}</div>
<div class="card"><div class="agent"><b>Images</b>{_step(r, 'image')}</div>{_ev_lines(src('image'))}</div>
<div class="card"><div class="agent"><b>Devis / documents</b>{_step(r, 'document')}</div>{_ev_lines(src('pdf', 'document'))}</div>
<div class="card"><div class="agent"><b>Police de l'assuré</b>{_step(r, 'contract')}</div>{_ev_lines(policy_evs)}</div>
<div class="card"><div class="agent"><b>Contrat (RAG)</b><span class="sub">{e(next(iter(r.contract_trace.values()), {}).get('mode', '') if r.contract_trace else '')}</span></div>
{clauses or "<p class='sub'>aucune clause</p>"}</div>
<div class="card"><div class="agent"><b>Cohérence</b>{badge_status(r.store.consistency.status)}</div><ul>{issues}</ul></div></div>"""

    # 3. EvidenceStore
    ev_rows = "".join(
        f"<tr class='{'cited' if x.evidence_id in cited else ''}' id='{e(x.evidence_id)}'>"
        f"<td><code>{e(x.evidence_id)}</code></td><td>{e(SOURCE_LABEL.get(x.source_type, x.source_type))}</td><td>{e(x.claim)}</td>"
        f"<td class='num'>{fr(x.confidence)}</td><td><code>{e(json.dumps(x.attributes, ensure_ascii=False))[:220]}</code></td></tr>"
        for x in evs)

    # 4. Decision, citations, fraude
    def cite_text(c: str) -> str:
        if c in by_id:
            return e(by_id[c].claim)
        x = by_id.get(f"ev-contract-{c.lower()}")
        return e(x.claim) if x else "<span class='sub'>introuvable</span>"
    cite_rows = []
    for c in d.citations:
        exists = c in by_id or f"ev-contract-{c.lower()}" in by_id
        anchor = c if c in by_id else f"ev-contract-{c.lower()}"
        sp = support.get(c, {})
        lab, cls, icon = STATUS_LABEL.get(sp.get("statut", ""), ("?", "warning", "?"))
        cite_rows.append(f"<tr><td><a href='#{e(anchor)}'><code>{e(c)}</code></a></td>"
                         f"<td>{EXISTS_BADGE if exists else ABSENT_BADGE}</td>"
                         f"<td>{cite_text(c)}</td><td><span class='badge {cls}'><i>{icon}</i>{lab}</span>"
                         f"<div class='sub'>{e(sp.get('motif', ''))}</div></td></tr>")
    sig_rows = "".join(
        f"<tr><td><code>{e(f.code)}</code><div class='sub'>{e(f.message)}</div></td><td class='num'>{fr(f.fraud_weight)}</td>"
        f"<td class='num'>{fr(f.confidence)}</td><td class='num'>{fr(f.fraud_weight * f.confidence)}</td>"
        f"<td>{' '.join(f'<a href=#{e(i)}><code>{e(i)}</code></a>' for i in f.evidence_ids)}</td></tr>"
        for f in findings if f.fraud_weight > 0)
    sig_html = (f"<table><tr><th>Signal</th><th style='text-align:right'>Poids</th><th style='text-align:right'>Confiance</th>"
                f"<th style='text-align:right'>Contribution</th><th>Preuves</th></tr>{sig_rows}</table>"
                if sig_rows else "<p class='sub'>Aucun signal de fraude.</p>")
    pos = min(max(d.fraud_score, 0), 1) * 100
    meter = (f"<div class='meter'><div class='th' style='left:{FRAUD_REVIEW_THRESHOLD * 100:.0f}%'><span>seuil {fr(FRAUD_REVIEW_THRESHOLD, 1)}</span></div>"
             f"<div class='mk' style='left:calc({pos:.1f}% - 2px)' title='score {fr(d.fraud_score)}'></div></div>")
    journal = "".join(f"<li>essai {e(str(j.get('attempt')))} : {e(j.get('status', ''))} "
                      f"{e(', '.join(map(str, j.get('rejected') or j.get('citations') or [])))}</li>"
                      for j in r.citation_journal if j.get("status") != "valid")

    # 5. Cas degrade
    base_id = s["origin"] if s.get("change") and s["origin"] in STATE else claim_id
    deg = "".join(
        f"<form method='post' action='/claims/{e(base_id)}/degrade' class='card' style='margin:0'><b>{t}</b>"
        f"<span class='sub'>{x}</span><input type='hidden' name='kind' value='{k}'><button class='ghost'>Lancer</button></form>"
        for k, t, x in [("supprimer", "Supprimer une pièce", "Retire le devis (ou la photo s'il n'y a pas de devis)."),
                        ("date", "Modifier une date", "Déplace le sinistre un an plus tôt, hors de la période de la police."),
                        ("illisible", "Fournir un fichier illisible", "Remplace le devis (ou la photo) par des octets aléatoires.")])

    # 6. Revue humaine
    history = "".join(f"<li>{e(h['at'])} - <b>{e(h['reviewer'])}</b> : {e(h['action'])} - {e(h['comment'])}</li>"
                      for h in _reviews(claim_id)) or "<li class='sub'>aucune action humaine</li>"
    steps = "".join(f"<tr><td>{e(st.name)}</td><td>{badge_status(st.status)}</td><td class='num'>{fr(st.latency_ms, 1)}</td>"
                    f"<td>{e('; '.join(map(str, st.issues)))[:300]}</td></tr>" for st in r.steps)
    nav = "".join(f"<a href='#{a}'>{t}</a>" for a, t in [
        ("s1", "1. Dossier entrant"), ("s2", "2. Agents spécialistes"), ("s3", "3. EvidenceStore"),
        ("s4", "4. Décision et fraude"), ("s5", "5. Cas dégradé"), ("s6", "6. Revue humaine et lettre"), ("s7", "Trace")])

    def step_h(n: str, anchor: str, title: str, lead: str) -> str:
        return f"<h2 class='step' id='{anchor}'><span class='n'>{n}</span>{e(title)}</h2><p class='lead'>{e(lead)}</p>"

    body = f"""<div class="crumb"><a href="/">File de revue</a> / {e(claim_id)}</div>
<h1>{e(claim_id)} <span class="sub" style="font-size:15px;font-weight:400">{e(CASE_TITLE.get(claim_id, ''))}</span></h1>
{origin}
<div class="banner {route_txt[0]}">{badge_route(d.route)}<span>{e(route_txt[1])}</span></div>
<div class="grid" style="margin-top:12px">
<div class="tile"><div class="l">Décision proposée</div><div class="v">{DECISION_LABEL[d.decision]}</div></div>
<div class="tile"><div class="l">Risque de fraude</div><div style="margin-top:8px">{badge_risk(d.fraud_risk, d.fraud_score)}</div></div>
<div class="tile"><div class="l">Montant éligible</div><div class="v">{amount}</div></div>
<div class="tile"><div class="l">Confiance</div><div class="v">{fr(d.confidence)}</div></div>
<div class="tile"><div class="l">États signalés</div><div style="margin-top:8px;font-size:13px">{e(errors)}</div>
<div class="n">réception : {e(r.intake_status)} · {r.total_latency_ms:.0f} ms</div></div></div>
<nav class="toc">{nav}</nav>

{step_h('1', 's1', 'Dossier entrant', "Ce que l'assuré a déclaré et les pièces qu'il a jointes, avant tout traitement.")}
<div class="two"><div class="card"><b>Déclaration</b><table class="kv">{decl}</table></div>
<div class="card"><b>Police de l'assuré</b><table class="kv">{poltab}</table></div></div>
<div class="card"><b>Pièces du dossier</b><div class="pieces">{pieces or "<p class='sub'>aucune pièce</p>"}</div>
<p class="sub">Les images des 4 dossiers officiels sont des dessins vectoriels fournis par l'organisateur. Pour une vraie photo
de dommage, utiliser <a href="/tester">Tester un dossier</a> : elle passe par le détecteur YOLOv8n-seg entraîné sur VehiDE.</p></div>

{step_h('2', 's2', 'Sorties des agents spécialistes', "Chaque agent lit uniquement les pièces de son rôle et écrit des preuves structurées, en parallèle.")}
{agents}

{step_h('3', 's3', 'EvidenceStore', f"{len(evs)} preuves validées par le schéma. C'est la seule entrée de l'arbitre : il ne reçoit jamais les pièces brutes. Les preuves citées par la décision sont surlignées.")}
<div class="card" style="overflow:auto"><table><tr><th>evidence_id</th><th>Source</th><th>Affirmation</th>
<th style="text-align:right">Conf.</th><th>Attributs</th></tr>{ev_rows}</table>
<p class="sub">JSON complet : <a href="/api/claims/{e(claim_id)}">/api/claims/{e(claim_id)}</a></p></div>

{step_h('4', 's4', 'Décision, citations et score de fraude', "L'arbitre aveugle décide à partir de l'EvidenceStore ; chaque citation est vérifiée : elle doit exister et soutenir la conclusion.")}
<div class="card"><b>Explication</b><p style="margin:0">{e(d.explanation)}</p></div>
<div class="card"><b>Vérification des citations</b><table><tr><th>Citation</th><th>Existe</th><th>Texte de la preuve</th><th>Soutient la décision ?</th></tr>
{''.join(cite_rows)}</table>
{f"<p class='sub'>Citations rejetées puis régénérées :</p><ul>{journal}</ul>" if journal else "<p class='sub'>Aucune citation rejetée : la décision est passée au premier essai du validateur.</p>"}</div>
<div class="card"><b>Score de fraude : {fr(d.fraud_score)}</b> <span class="sub">score = 1 − ∏(1 − poids × confiance) ; revue fraude à partir de {fr(FRAUD_REVIEW_THRESHOLD, 1)}</span>
{meter}{sig_html}<p class="sub">Un signal n'est pas une preuve de fraude (clause C-04) : il sert seulement à envoyer le dossier vers un humain.</p></div>

{step_h('5', 's5', 'Exécuter un cas dégradé', "Une seule modification à la fois, sur une copie du dossier : le système doit expliquer son échec et rester dans un état exploitable.")}
<div class="degrade">{deg}</div>

{step_h('6', 's6', 'Revue humaine et projet de lettre', "Le gestionnaire valide ou corrige la proposition ; sa décision est journalisée avec son nom et son motif.")}
<div class="two"><div class="card"><b>Décision du gestionnaire</b>
<form class="review" method="post" action="/claims/{e(claim_id)}/review">
<select name="action"><option value="valider">Valider la proposition</option><option value="couvrir">Couvrir</option>
<option value="refuser">Refuser</option><option value="demander_pieces">Demander des pièces</option>
<option value="transmettre_enquete">Transmettre à l'enquête fraude</option><option value="classer_sans_suite_fraude">Fraude non confirmée</option></select>
<input name="reviewer" placeholder="Nom du gestionnaire" required><textarea name="comment" rows="3" placeholder="Motif (obligatoire)" required></textarea>
<button type="submit">Enregistrer</button></form><b style="display:block;margin-top:12px">Historique</b><ul>{history}</ul></div>
<div class="card"><b>Projet de lettre</b> <span class="sub">(jamais envoyé sans validation)</span><pre>{e(r.letter)}</pre></div></div>

<h2 class="step" id="s7">Trace de l'orchestrateur</h2><p class="lead">Graphe fixe écrit en code : chaque étape, son statut et sa durée.</p>
<div class="card"><table><tr><th>Étape</th><th>Statut</th><th style="text-align:right">ms</th><th>Détails</th></tr>{steps}</table></div>"""
    return page(claim_id, body, f"claim:{claim_id}")


@app.get("/claims/{claim_id}/attachment/{index}")
def attachment(claim_id: str, index: int):
    s = _get(claim_id)
    refs = s["raw"].get("attachments", [])
    if not 0 <= index < len(refs):
        raise HTTPException(404)
    ref = Path(refs[index])
    path = (ref if ref.is_absolute() else (s["base_dir"] / ref)).resolve()
    if not path.is_file():
        raise HTTPException(404, "piece absente")
    # Une piece est une donnee non fiable : aucun script ne doit s'executer.
    return FileResponse(path, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                                       "X-Content-Type-Options": "nosniff"})


# --- Cas degrade en un clic (EVALUATOR_GUIDE.md : supprimer une piece, modifier une date, fichier illisible) ----
DEGRADE = {"supprimer": "pièce supprimée", "date": "date du sinistre déplacée hors de la période de la police",
           "illisible": "pièce remplacée par un fichier illisible"}


def _copy_attachments(raw: dict, base_dir: Path, work: Path) -> dict:
    new = copy.deepcopy(raw)
    new["attachments"] = []
    for ref in raw.get("attachments", []):
        p = Path(ref) if Path(ref).is_absolute() else (base_dir / ref).resolve()
        if p.is_file():
            shutil.copy(p, work / p.name)
        new["attachments"].append(p.name)
    return new


@app.post("/claims/{claim_id}/degrade")
def degrade(claim_id: str, kind: str = Form(...)):
    s = _get(claim_id)
    if kind not in DEGRADE:
        raise HTTPException(400, "modification inconnue")
    raw = s["raw"]
    work = WORK / uuid.uuid4().hex[:8]
    work.mkdir(parents=True)
    new = _copy_attachments(raw, s["base_dir"], work)
    docs = [a for a in new["attachments"] if Path(a).suffix.lower() in (".txt", ".pdf")]
    imgs = [a for a in new["attachments"] if Path(a).suffix.lower() in (".svg", ".jpg", ".jpeg", ".png", ".webp")]
    victim = (docs or imgs or [None])[0]
    if kind == "supprimer":
        if not victim:
            raise HTTPException(400, "aucune pièce à supprimer")
        (work / victim).unlink(missing_ok=True)
        change = f"{DEGRADE[kind]} : {victim}."
    elif kind == "illisible":
        if not victim:
            raise HTTPException(400, "aucune pièce à remplacer")
        (work / victim).write_bytes(b"\x00\x01\x02\xff" * 50)
        change = f"{DEGRADE[kind]} : {victim}."
    else:
        inc = new.get("incident") or {}
        old = str(inc.get("date", ""))
        try:
            y, rest = old.split("-", 1)
            inc["date"] = f"{int(y) - 1}-{rest}"
        except ValueError:
            raise HTTPException(400, "date du sinistre absente")
        change = f"{DEGRADE[kind]} : {old} → {inc['date']}."
    n = sum(1 for k in STATE if k.startswith(f"{claim_id}-{kind}"))
    new["claim_id"] = f"{claim_id}-{kind}{'-' + str(n + 1) if n else ''}"
    r = _run(new, work, origin=claim_id, change=change)
    return RedirectResponse(f"/claims/{r.claim_id}", status_code=303)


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


# --- Tester un dossier : vraie photo ou JSON ------------------------------------------------
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


@app.get("/tester", response_class=HTMLResponse)
def tester():
    _load()
    opts = "".join(f"<option value='{e(cid)}'>{e(cid)} - {e(CASE_TITLE.get(cid, ''))}</option>"
                   for cid in STATE if cid in CASE_TITLE)
    body = f"""<h1>Tester un dossier</h1>
<p class="sub">Deux façons de faire passer un nouveau dossier dans la chaîne complète.</p>
<div class="two"><div class="card"><b>Avec une vraie photo de dommage</b>
<p class="sub">La photo remplace le dessin du dossier choisi ; tout le reste (déclaration, devis, police) est conservé.
Elle passe par le contrôle qualité puis par le détecteur YOLOv8n-seg entraîné sur VehiDE. Elle reste sur cette machine
(dossier <code>results/uploads/</code>, exclu de Git).</p>
<form class="review" method="post" action="/tester/photo" enctype="multipart/form-data">
<label>Dossier de départ <select name="base">{opts}</select></label>
<input type="file" name="photo" accept="image/*" required>
<button type="submit">Analyser la photo</button></form>
<p class="sub">Une photo floue, trop petite ou tronquée est refusée avec l'état <code>low_quality</code>. Une photo sans
dommage détecté n'est jamais payée automatiquement.</p></div>
<div class="card"><b>Avec un dossier JSON</b>
<p class="sub">Les pièces jointes sont relatives à <code>data/synthetic-dataset/</code>. Exemple : changer l'identifiant,
la date ou le montant de CLM-SYN-001.</p>
<form class="review" method="post" action="/submit">
<textarea name="claim_json" rows="12">{e(json.dumps(STATE.get('CLM-SYN-001', {}).get('raw', {}), indent=2, ensure_ascii=False))}</textarea>
<button type="submit">Analyser ce dossier</button></form></div></div>"""
    return page("Tester un dossier", body, "tester")


@app.post("/tester/photo")
async def tester_photo(base: str = Form(...), photo: UploadFile = File(...)):
    s = _get(base)
    ext = Path(photo.filename or "").suffix.lower()
    if ext not in PHOTO_EXT:
        raise HTTPException(400, "format d'image non supporté (jpg, png, webp, bmp)")
    data = await photo.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(400, "photo trop lourde (15 Mo maximum)")
    n = sum(1 for k in STATE if k.startswith("CLM-PHOTO-")) + 1
    cid = f"CLM-PHOTO-{n:03d}"
    work = UPLOAD_DIR / cid
    work.mkdir(parents=True, exist_ok=True)
    new = _copy_attachments(s["raw"], s["base_dir"], work)
    imgs = [a for a in new["attachments"] if Path(a).suffix.lower() in {".svg"} | PHOTO_EXT]
    for a in imgs:
        (work / a).unlink(missing_ok=True)
    target = f"photo-dommage{ext}"
    (work / target).write_bytes(data)
    new["attachments"] = [target] + [a for a in new["attachments"] if a not in imgs]
    new["claim_id"] = cid
    _run(new, work, origin="photo", change=f"Vraie photo déposée ({photo.filename}) à la place de la photo de {base}.")
    return RedirectResponse(f"/claims/{cid}", status_code=303)


@app.post("/submit")
def submit(claim_json: str = Form(...)):
    _load()
    try:
        raw = json.loads(claim_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, f"JSON invalide : {exc}") from exc
    if not isinstance(raw, dict):
        raise HTTPException(400, "le dossier doit être un objet JSON")
    r = _run(raw, SYNTHETIC_DIR, origin="soumis", change="Dossier JSON soumis depuis le portail.")
    return RedirectResponse(f"/claims/{r.claim_id}", status_code=303)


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


def _outcome_txt(key: str) -> str:
    """'covered / automatic' -> texte lisible."""
    dec, _, route = key.partition(" / ")
    d = {"covered": "couvert", "not_covered": "non couvert", "undetermined": "indéterminé"}.get(dec.strip(), dec)
    r = {"automatic": "automatique", "human_review": "revue humaine", "fraud_review": "revue fraude"}.get(route.strip(), route)
    return f"{d}, {r}" if route else d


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



def score_strip(points: list[tuple[str, float, str, str]], threshold: float) -> str:
    """Distribution des scores de fraude : un point par dossier, une ligne par route attendue,
    couleur = route obtenue, ligne pointillee = seuil de revue fraude."""
    rows = [("automatic", "attendu : automatique"), ("human_review", "attendu : revue humaine"),
            ("fraud_review", "attendu : revue fraude")]
    lw, w, rh = 150, 420, 34
    h = len(rows) * rh + 26
    col = {"automatic": "var(--good)", "human_review": "var(--warning)", "fraud_review": "var(--critical)"}
    out = [f'<div class="legend"><span style="--c:var(--good)">obtenu : automatique</span>'
           f'<span style="--c:var(--warning)">obtenu : revue humaine</span><span style="--c:var(--critical)">obtenu : revue fraude</span></div>',
           f'<svg viewBox="0 0 {lw + w + 20} {h}" width="100%" role="img">']
    for i, (key, label) in enumerate(rows):
        y = 10 + i * rh
        out.append(f'<text x="{lw - 8}" y="{y + 15}" text-anchor="end">{e(label)}</text>'
                   f'<line x1="{lw}" x2="{lw + w}" y1="{y + 11}" y2="{y + 11}" stroke="var(--line)"/>')
        pts = [p for p in points if p[2] == key]
        seen: dict[float, int] = {}
        for cid, sc, _, got in sorted(pts, key=lambda p: p[1]):
            k = round(sc, 2)
            j = seen.get(k, 0)
            seen[k] = j + 1
            cx = lw + w * min(max(sc, 0), 1)
            cy = y + 11 + ((j % 5) - 2) * 4
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.5" fill="{col.get(got, "var(--axis)")}" '
                       f'stroke="var(--surface)" stroke-width="1"><title>{e(cid)} : score {fr(sc)}, obtenu {e(got)}</title></circle>')
    x = lw + w * threshold
    out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{h - 16}" stroke="var(--critical)" stroke-dasharray="4 3" stroke-width="1.5"/>'
               f'<text x="{x + 4:.1f}" y="{h - 18}">seuil {fr(threshold, 1)}</text>')
    for t in (0, 0.25, 0.5, 0.75, 1):
        out.append(f'<text x="{lw + w * t:.1f}" y="{h - 2}" text-anchor="middle">{_num(t)}</text>')
    out.append("</svg>")
    return "".join(out)


def _prf(points) -> dict:
    tp = sum(1 for p in points if p[2] == "fraud_review" and p[3] == "fraud_review")
    fp = sum(1 for p in points if p[2] != "fraud_review" and p[3] == "fraud_review" and p[2] is not None)
    fn = sum(1 for p in points if p[2] == "fraud_review" and p[3] != "fraud_review")
    tn = sum(1 for p in points if p[2] != "fraud_review" and p[3] != "fraud_review")
    pr = tp / (tp + fp) if tp + fp else None
    rc = tp / (tp + fn) if tp + fn else None
    f1 = 2 * pr * rc / (pr + rc) if pr and rc else None
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": pr, "rappel": rc, "f1": f1}


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    m = _metrics()
    if not m:
        return page("Tableau de bord", "<h1>Tableau de bord</h1><p>Aucune métrique : lancer "
                                       "<code>python -m evaluation.metrics</code> puis recharger.</p>", "dashboard")
    dr, ex, ci, fr = m["decision_routage"], m["exploitation"], m["citations"], m["fraude_regles"]
    pert = m["robustesse_perturbations"]
    hc = m.get("jeu_test_cache") or _json_file("holdout_report.json") or {}
    sp = m.get("sample_claim_organisateur")
    fm = m.get("fraude_modele_appris") or _json_file("fraud", "metrics.json")
    best = next((t for t in (fm or {}).get("test", []) if t["modele"] == fm.get("modele_retenu")), None) if fm else None
    g_first = _json_file("heldout", "premiere-execution", "report.json")
    g_after = _json_file("heldout", "report.json")
    g_indep = _json_file("heldout", "seed-2027", "report.json")
    cs = _json_file("citation_support.json")
    vc = m.get("vision_chaine") or _json_file("vision", "eval_pipeline.json")
    ab = _json_file("vision", "ablation.json")

    n_pert, n_pert_ok = len(pert["cas"]), sum(p["pass"] for p in pert["cas"])
    auto_wrong = len(hc.get("automatique_a_tort", []))
    if g_indep:
        auto_wrong += g_indep["resume"]["paiements_automatiques_a_tort"]
    n_test = len(hc.get("cas", [])) + (g_indep["resume"]["dossiers"] if g_indep else 0)

    # --- Resume ---------------------------------------------------------------------------
    tiles = [
        _tile("Paiements automatiques à tort", str(auto_wrong), f"sur {n_test} dossiers de test jamais vus", "good"),
        _tile("4 cas de l'organisateur", dr["cas_conformes"], "décision, route, risque, clauses"),
        _tile("Jeu caché", hc.get("cas_conformes", "-"), "12 dossiers, étiquettes figées"),
        _tile(f"Jeu généré (graine {g_indep['resume']['seed']})" if g_indep else "Jeu généré",
              f"{g_indep['resume']['dossiers_conformes']}/{g_indep['resume']['dossiers']}" if g_indep else "-",
              (f"1re graine avant correction : {g_first['resume']['dossiers_conformes']}/{g_first['resume']['dossiers']}"
               if g_first else "")),
        _tile("Décisions sans citation valide", _pct(dr["taux_decisions_sans_citation_valide"]), "doit être nul"),
        _tile("Citations qui soutiennent la décision", _pct(cs["taux"], 1) if cs else "-",
              f"{cs['contredisent']} citation contraire sur {cs['citations']}" if cs else "python -m evaluation.citation_support"),
        _tile("Perturbations gérées", f"{n_pert_ok}/{n_pert}", "aucun plantage"),
    ]

    # --- 1. Tests minimaux ------------------------------------------------------------------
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
            link = f"<a href='/claims/{e(r['claim_id'])}'>{e(r['claim_id'])}</a>" if r["claim_id"] in STATE else e(r["claim_id"])
            out.append(f"<tr><td class='nw'>{link}</td><td>{e(exp)}{why}</td><td>{e(got)}</td>"
                       f"<td class='nw'>{e(', '.join(c for c in r['got'].get('citations', []) if c.startswith('C-')))}</td>"
                       f"<td>{OK_BADGE if r['pass'] else KO_BADGE + f' <span class=sub>{e(gaps)}</span>'}</td></tr>")
        return "".join(out)

    head = "<tr><th>Dossier</th><th>Attendu</th><th>Obtenu</th><th>Clauses citées</th><th></th></tr>"
    by_name: dict[str, list] = {}
    for p in pert["cas"]:
        by_name.setdefault(p["name"], []).append(p)
    guide = [("piece_supprimee", "Supprimer une pièce"), ("date_hors_periode", "Modifier une date"),
             ("fichier_illisible", "Fournir un fichier illisible")]
    guide_rows = "".join(
        f"<tr><td>{t}</td><td class='num'>{sum(x['pass'] for x in by_name.get(k, []))} / {len(by_name.get(k, []))}</td>"
        f"<td>{e(', '.join(sorted({_label(DASH_STATE, er) for x in by_name.get(k, []) for er in x['errors']})) or 'refus par la clause C-01')}</td>"
        f"<td>{OK_BADGE if by_name.get(k) and all(x['pass'] for x in by_name[k]) else KO_BADGE}</td></tr>" for k, t in guide)
    tests_html = (f"<div class='card'><b>Les 4 cas de data/synthetic-dataset</b><table>{head}{case_rows(dr['par_cas'])}</table></div>"
                  f"<div class='card'><b>Test perturbé demandé par le guide d'évaluation</b>"
                  f"<table><tr><th>Modification</th><th style='text-align:right'>Réussies</th><th>États signalés</th><th></th></tr>{guide_rows}</table>"
                  f"<p class='sub'>Appliqué aux 4 cas. Le système explique l'échec et garde un état exploitable. Le même test se lance "
                  f"en un clic depuis la page d'un dossier (étape 5). Les {len(by_name)} perturbations sont dans la section 5.</p></div>")

    # --- 2. Decision et routage -----------------------------------------------------------
    acc = hc.get("exactitude_par_champ", {})
    ri = g_indep["resume"] if g_indep else None
    dec_tiles = "".join([
        _tile("Exactitude décision, jeu caché", _pct(acc.get("decision")), "12 dossiers"),
        _tile(f"Exactitude décision, graine {ri['seed']}" if ri else "Exactitude décision, jeu généré",
              _pct(ri["exactitude_decision"][0]) if ri else "-", f"{ri['dossiers']} dossiers" if ri else ""),
        _tile("Précision du routage automatique", _num(hc.get("precision_routage_automatique")),
              "jeu caché : part des dossiers automatiques qui devaient l'être"),
        _tile("Revue humaine quand il le faut", _pct(ri["route_sure"][0]) if ri else "-",
              "jeu généré : route sûre"),
        _tile("Taux de revue / abstention", _pct(ri["taux_revue_humaine_obtenu"]) if ri else _pct(dr["taux_abstention_revue"]),
              f"attendu {_pct(ri['taux_revue_humaine_attendu'])}" if ri else ""),
        _tile("Décisions sans citation valide", _pct(dr["taux_decisions_sans_citation_valide"]), "4 cas + 39 perturbations"),
    ])
    hidden_html = (f"<div class='card'><b>Jeu caché : 12 dossiers écrits à la main</b>"
                   f"<p class='sub'>Vrais PDF (dont un scan), formats de devis variés, description en français. Étiquettes écrites à "
                   f"partir du contrat et figées (empreinte SHA-256) avant la première exécution ; jamais utilisé pour régler les règles.</p>"
                   f"<table>{head}{case_rows(hc.get('cas', []), True)}</table></div>") if hc.get("cas") else ""
    if g_first:
        r1 = g_first["resume"]
        after_txt = (f"Après correction de ces deux règles, le même jeu donne {g_after['resume']['dossiers_conformes']}/"
                     f"{g_after['resume']['dossiers']} ; il a servi à trouver les défauts et n'est donc plus une mesure indépendante. "
                     if g_after and g_after["resume"]["dossiers_conformes"] != r1["dossiers_conformes"] else "")
        indep_txt = (f"Mesure indépendante après correction : nouvelle graine {ri['seed']}, lancée une seule fois : "
                     f"<b>{ri['dossiers_conformes']}/{ri['dossiers']}</b>, {ri['paiements_automatiques_a_tort']} paiement automatique à tort."
                     if ri else "")
        generated_html = (f"<div class='card'><b>Jeu généré : {r1['dossiers']} dossiers, 7 familles de scénarios</b>"
                          f"<p class='sub'>Attendus fixés à partir des clauses du contrat. Tableau : <b>première exécution</b> "
                          f"(graine {r1['seed']}), avant toute correction : {r1['dossiers_conformes']}/{r1['dossiers']}.</p>"
                          f"{_family_table(g_first, True)}<p class='sub'>Les deux écarts ont révélé deux défauts réels de "
                          f"l'arbitre. {after_txt}{indep_txt}</p></div>")
    else:
        generated_html = ""

    # --- 3. Fraude ------------------------------------------------------------------------
    pts: list[tuple[str, float, str, str]] = []
    for r in dr["par_cas"]:
        pts.append((r["claim_id"], fr["scores"].get(r["claim_id"], 0.0), r["expected"]["route"], r["got"]["route"]))
    for r in hc.get("cas", []):
        x = r["expected"]
        pts.append((r["claim_id"], r["got"].get("fraud_score") or 0.0, x.get("route") or "human_review", r["got"]["route"]))
    if g_indep:
        for r in g_indep["dossiers"]:
            x = r["expected"]
            pts.append((r["claim_id"], r["got"].get("fraud_score") or 0.0, x.get("route") or "human_review", r["got"]["route"]))
    strict = [p for p in pts if not p[0].startswith("CLM-HLD-011")]
    q = _prf(strict)
    counts = f"{q['tp']} · {q['fp']} · {q['fn']} · {q['tn']}"
    fn_first = [r for r in (g_first or {}).get("dossiers", []) if r["expected"].get("route") == "fraud_review"
                and r["got"]["route"] != "fraud_review"]
    near = sorted((p for p in pts if p[2] != "fraud_review" and p[3] != "fraud_review"), key=lambda p: -p[1])[:3]
    ex_rows = "".join(
        f"<tr><td>Faux négatif <span class='sub'>(1re exécution)</span></td><td class='nw'>{e(r['claim_id'])}</td>"
        f"<td class='num'>{_num(r['got']['fraud_score'])}</td><td>Devis daté avant le sinistre, seule contradiction : score sous le "
        f"seuil, envoyé en revue humaine au lieu de revue fraude. <b>Corrigé</b> : une contradiction matérielle seule suffit "
        f"désormais (clause C-04).</td></tr>" for r in fn_first[:2])
    ex_rows += "".join(
        f"<tr><td>Faux positif évité</td><td class='nw'>{e(c)}</td><td class='num'>{_num(sc)}</td>"
        f"<td>Plus haut score parmi les dossiers non frauduleux : resté sous le seuil, route {e(_label(DASH_ROUTE, got))}.</td></tr>"
        for c, sc, _, got in near)
    if best:
        ex_rows += (f"<tr><td>Faux positifs du modèle appris</td><td>test Kaggle</td><td class='num'>{best['fp']}</td>"
                    f"<td>{best['fp']} dossiers honnêtes signalés sur {_int(best['fp'] + best['vn'])} : le modèle sert à prioriser la "
                    f"revue, jamais à refuser. C'est pourquoi un signal envoie vers un humain et ne conclut pas.</td></tr>"
                    f"<tr><td>Faux négatifs du modèle appris</td><td>test Kaggle</td><td class='num'>{best['fn']}</td>"
                    f"<td>{best['fn']} fraudes manquées sur {best['vp'] + best['fn']} : un score bas ne prouve pas qu'un dossier "
                    f"est honnête ; les contrôles de cohérence restent appliqués à tous les dossiers.</td></tr>")
    rules_html = (f"<div class='card'><b>Score à règles (celui qui route les dossiers)</b>"
                  f"<p class='sub'>Positif = revue fraude attendue. {len(strict)} dossiers : 4 cas, jeu caché et jeu généré "
                  f"(graine {ri['seed'] if ri else '-'}). CLM-HLD-011 est exclu du calcul : pour ce dossier, revue humaine "
                  f"et revue fraude sont toutes deux acceptées, il n'est donc ni positif ni négatif (il figure sur le graphique).</p>"
                  f"<div class='kpis small'>{_tile('Précision', _num(q['precision']))}{_tile('Rappel', _num(q['rappel']))}"
                  f"{_tile('F1', _num(q['f1']))}{_tile('VP · FP · FN · VN', counts)}</div>"
                  f"<b>Distribution des scores et seuil de revue</b>{score_strip(pts, fr['seuil_revue'])}"
                  f"<p class='sub'>Un dossier part en revue fraude si le score dépasse {_num(fr['seuil_revue'], 1)} <b>ou</b> si une "
                  f"contradiction matérielle est relevée (clause C-04) : c'est pourquoi des dossiers à 0,30-0,34 sont en revue fraude. "
                  f"Un score n'est jamais une preuve.</p></div>"
                  f"<div class='card'><b>Exemples de faux positifs et de faux négatifs</b><table><tr><th>Type</th><th>Dossier</th>"
                  f"<th style='text-align:right'>Score</th><th>Explication</th></tr>{ex_rows}</table></div>")
    links_path = RESULTS_DIR / "fraud" / "lien_signaux_regles.csv"
    if fm and best:
        mrows = "".join(
            f"<tr{' class=best' if t['modele'] == fm['modele_retenu'] else ''}><td>{e(_label(DASH_MODEL, t['modele']))}"
            f"{' <span class=sub>(retenu)</span>' if t['modele'] == fm['modele_retenu'] else ''}</td>"
            f"<td class='num'>{_num(t['precision'])}</td><td class='num'>{_num(t['rappel'])}</td><td class='num'>{_num(t['f1'])}</td>"
            f"<td class='num'>{_num(t['pr_auc'])}</td><td class='num'>{_num(t['roc_auc'])}</td></tr>"
            for t in fm["test"])
        cmx = (f"<div class='cm'><div></div><div class='h'>prédit : fraude</div><div class='h'>prédit : pas fraude</div>"
               f"<div class='h'>réel : fraude</div><div class='c ok'>{best['vp']}<span>fraudes détectées</span></div>"
               f"<div class='c ko'>{best['fn']}<span>fraudes manquées</span></div>"
               f"<div class='h'>réel : pas fraude</div><div class='c ko'>{best['fp']}<span>honnêtes envoyés en revue</span></div>"
               f"<div class='c ok'>{_int(best['vn'])}<span>honnêtes acceptés</span></div></div>")
        ds, pr = fm["dataset"], fm["protocole"]
        links_html = ""
        if links_path.exists():
            import csv
            with links_path.open(encoding="utf-8") as fh:
                lrows = list(csv.DictReader(fh))
            links_html = ("<table><tr><th>Signal de VeriClaim</th><th>Ce que disent les données</th></tr>" + "".join(
                f"<tr><td>{e(r['signal_vericlaim'])}</td><td>{e(r['verdict'])}</td></tr>" for r in lrows) + "</table>")
        model_html = (
            f"<div class='card'><b>Modèle appris sur des dossiers étiquetés</b>"
            f"<p class='sub'>Vehicle Insurance Claim Fraud Detection (Kaggle, CC0) : {_int(ds['lignes_apres_nettoyage'])} dossiers, "
            f"{_pct(ds['taux_fraude'], 1)} de fraudes. Découpage {e(pr['split'].replace('stratifie', 'stratifié'))}, seuil choisi "
            f"sur la validation, test de {_int(pr['tailles']['test'])} dossiers utilisé une seule fois. Il mesure et vérifie les "
            f"signaux ; il n'est pas branché sur la décision (ses variables n'existent pas dans les dossiers synthétiques).</p>"
            f"<div class='two'><div><table><tr><th>Modèle (test)</th><th style='text-align:right'>Précision</th>"
            f"<th style='text-align:right'>Rappel</th><th style='text-align:right'>F1</th><th style='text-align:right'>PR-AUC</th>"
            f"<th style='text-align:right'>ROC-AUC</th></tr>{mrows}</table>"
            f"<p class='sub'>Hasard : PR-AUC 0,06. L'exactitude n'est pas affichée : la référence naïve atteint 94 % sans "
            f"détecter une seule fraude.</p></div><div><b>Matrice de confusion (test)</b>{cmx}</div></div></div>"
            + (f"<div class='card'><b>Les données confirment-elles les signaux du score ?</b>{links_html}</div>" if links_html else ""))
    else:
        model_html = ""

    # --- 4. Extraction et preuves -------------------------------------------------------------
    comp = (sp or {}).get("comparaison_expected_evidence_store", [])
    fields = [c for c in comp if not c["expected_id"].startswith("consistency")]
    comp_rows = "".join(
        f"<tr><td><code>{e(c['expected_id'])}</code></td><td>{e(str(c['expected']))}</td><td>{e(str(c['got']))}</td>"
        f"<td>{OK_BADGE if c['ok'] else KO_BADGE}</td></tr>" for c in fields)
    other = [c for c in comp if c["expected_id"].startswith("consistency")]
    extract_html = (f"<div class='card'><b>Champs extraits comparés à la référence de l'organisateur</b> "
                    f"<span class='sub'>(data/sample-claim/expected-evidence-store.json)</span>"
                    f"<table><tr><th>Preuve attendue</th><th>Attendu</th><th>Extrait</th><th></th></tr>{comp_rows}</table>"
                    f"<p class='sub'>Exact match : <b>{sum(c['ok'] for c in fields)}/{len(fields)}</b> champs. "
                    + (f"Seul écart hors extraction : cohérence « {e(str(other[0]['got']))} » au lieu de « {e(str(other[0]['expected']))} », "
                       f"car les dates de la police ne sont pas fournies dans ce dossier." if other and not other[0]["ok"] else "")
                    + "</p></div>") if fields else ""
    vision = m.get("vision_test_vehide")
    vpath = RESULTS_DIR / "vision" / "test_metrics.json"
    vis_html = ""
    if vc:
        per = vc.get("par_classe_niveau_image", {})
        vis_html = (f"<div class='card'><b>Champs extraits des photos</b> <span class='sub'>({vc['images_evaluees']} photos test "
                    f"VehiDE jamais vues à l'entraînement, agent complet)</span>"
                    f"<div class='kpis small'>{_tile('Précision (type de dommage)', _num((vc.get('micro') or {}).get('precision')))}"
                    f"{_tile('Rappel (type de dommage)', _num((vc.get('micro') or {}).get('rappel')))}"
                    f"{_tile('Au moins un dommage trouvé', _pct(vc.get('rappel_au_moins_un_dommage')))}"
                    f"{_tile('Photos refusées (qualité)', _pct(vc.get('taux_rejet_qualite')), 'floues, trop petites, tronquées')}</div>"
                    + grouped_hbars([(VISION_LABEL.get(k, k.replace("_", " ")), v["precision"], v["rappel"]) for k, v in per.items()],
                                    ("précision", "rappel"))
                    + (f"<p class='sub'>Détecteur seul (YOLOv8n-seg) : mAP50 boîtes {_num(vision['box_mAP50'])}, masques "
                       f"{_num(vision['mask_mAP50'])}. Les images du kit étant des dessins, elles sont lues par leur structure (SVG).</p>"
                       if vision and vpath.exists() else "") + "</div>")
    cs_rows = ""
    if cs:
        cs_rows = "".join(f"<tr><td>{e(s['jeu'])}</td><td class='num'>{s['dossiers']}</td><td class='num'>{s['soutiennent']}/{s['citations']}</td>"
                          f"<td class='num'>{s['contredisent']}</td></tr>" for s in cs["jeux"])
    proofs = "".join([
        _tile("Citations qui existent", _pct(ci["taux_citations_existantes"]), "dans l'EvidenceStore ou le contrat"),
        _tile("Citations qui soutiennent la conclusion", _pct(cs["taux"], 1) if cs else "-",
              f"{cs['contexte']} citations de contexte, {cs['contredisent']} contraire" if cs else ""),
        _tile("Erreurs de schéma", str(ci["erreurs_schema"]), "EvidenceStore validé à chaque dossier"),
        _tile("Sorties régénérées", str(ci["test_arbitre_defaillant"]["citations_inventees_rejetees"]),
              f"citations inventées rejetées ; décisions identiques : {ci['test_arbitre_defaillant']['decisions_identiques_apres_regeneration']}"),
    ])
    support_html = (f"<div class='card'><b>Les citations soutiennent-elles la conclusion ?</b>"
                    f"<p class='sub'>Vérification automatique par règles (<code>vericlaim/validators/support.py</code>) : la fonction "
                    f"de chaque clause et les attributs de chaque preuve sont comparés à la décision (ex. un dossier couvert ne peut "
                    f"pas s'appuyer sur une photo sans dommage). Une citation « contexte » ne contredit pas la décision mais ne la fonde "
                    f"pas seule (ex. la photo d'un dossier dont le devis manque).</p>"
                    f"<table><tr><th>Jeu</th><th style='text-align:right'>Dossiers</th><th style='text-align:right'>Soutiennent</th>"
                    f"<th style='text-align:right'>Contraires</th></tr>{cs_rows}</table></div>") if cs else ""

    # --- 5. Exploitation -------------------------------------------------------------------------
    lat = sorted(ex["latence_moyenne_par_agent_ms"].items(), key=lambda kv: -kv[1])
    fails = ex.get("taux_echec_par_agent", {})
    fail_html = (f"<p><b>0 % d'échec</b> pour les {len(fails)} étapes sur les dossiers normaux ({ex['repetitions']} répétitions des 4 cas).</p>"
                 if fails and not any(fails.values()) else
                 "<table><tr><th>Agent</th><th style='text-align:right'>Échecs</th></tr>" + "".join(
                     f"<tr><td>{e(k)}</td><td class='num'>{_pct(v)}</td></tr>" for k, v in sorted(fails.items())) + "</table>")
    step_err = pert.get("erreurs_par_etape", {})
    step_rows = "".join(f"<tr><td>{e(k)}</td><td class='num'>{v['pannes_detectees']}</td><td class='num'>{v['executions']}</td></tr>"
                        for k, v in step_err.items())
    ops = "".join([
        _tile("Latence moyenne par dossier", f"{ex['latence_moyenne_ms']:.0f} ms", "à chaud, CPU"),
        _tile("Latence p95 par dossier", f"{ex['latence_p95_ms']:.0f} ms"),
        _tile("Coût estimé par dossier", f"{ex['cout_estime_par_dossier_eur']:.2f} €".replace(".", ","), "local, aucune API payante"),
        _tile("Démarrage à froid", "≈ 1 min", "chargement des modèles, une fois"),
    ])
    pert_rows = "".join(
        f"<tr><td>{e(_label(DASH_PERTURBATION, name))}</td><td class='num'>{sum(x['pass'] for x in ps)} / {len(ps)}</td>"
        f"<td>{e(', '.join(sorted({_label(DASH_ROUTE, x['route']) for x in ps})))}</td>"
        f"<td>{e(', '.join(sorted({_label(DASH_STATE, er) for x in ps for er in x['errors'] if er != 'needs_human_review'})) or '-')}</td>"
        f"<td>{OK_BADGE if all(x['pass'] for x in ps) else KO_BADGE}</td></tr>"
        for name, ps in by_name.items())
    abl_rows = ""
    if ab:
        dist = ab.get("distribution", {})

        def _dist(v):
            if isinstance(v, dict):
                return " ; ".join(f"{n} × {_outcome_txt(k)}" for k, n in v.items())
            return f"{ab.get('photos', '?')} × {_outcome_txt(str(v))}"
        abl_rows = "".join(f"<tr><td>{e(n)}</td><td>{e(_dist(v))}</td></tr>" for n, v in [
            ("Vraie vision (YOLOv8n-seg)", dist.get("A_vision_reelle")), ("Détecteur aveugle (ne voit rien)", dist.get("B_vision_aveugle")),
            ("Aucune photo", dist.get("C_sans_photo"))] if v is not None)
    abl_html = (f"<div class='card'><b>Si l'image ou le modèle de vision manque</b> <span class='sub'>(dossier CLM-SYN-001 rejoué "
                f"avec {ab.get('photos', '?')} vraies photos VehiDE)</span><table><tr><th>Condition</th><th>Résultat</th></tr>{abl_rows}</table>"
                f"<p class='sub'>Sans photo exploitable, aucun dossier n'est payé automatiquement : il part en revue humaine. "
                f"Paiements automatiques sans dommage détecté : {ab.get('A_paiements_automatiques_sans_dommage_detecte', '?')}.</p></div>") if ab else ""

    nav = "".join(f"<a href='#{a}'>{e(t)}</a>" for a, t in DASH_SECTIONS)
    body = f"""<h1 id="resume">Tableau de bord d'évaluation</h1>
<p class="sub">Sections et métriques dans l'ordre de RESULTS_EXPECTATIONS.md. Les mesures portent sur des dossiers non utilisés
pour régler le système (jeu caché, jeu généré), en plus des 4 cas de l'organisateur.</p>
<nav class="toc">{nav}</nav>
<div class="kpis">{''.join(tiles)}</div>

{_section('tests', '1. Tests minimaux', "Les quatre cas de l'organisateur et au moins une perturbation.")}
{tests_html}

{_section('decision', '2. Décision et routage', "Exactitude des décisions, précision du routage, taux de revue humaine, décisions sans citation valide.")}
<div class="kpis small">{dec_tiles}</div>
{hidden_html}
{generated_html}

{_section('fraude', '3. Fraude', "Précision, rappel et F1, matrice de confusion, distribution des scores et seuil, faux positifs et faux négatifs.")}
{rules_html}
{model_html}

{_section('preuves', '4. Extraction et preuves', "Champs extraits, citations existantes et qui soutiennent la conclusion, erreurs de schéma et sorties régénérées.")}
<div class="kpis small">{proofs}</div>
{extract_html}
{vis_html}
{support_html}

{_section('exploitation', '5. Exploitation', "Latence moyenne et p95, taux d'échec par agent, coût, comportement quand une pièce ou le modèle est indisponible.")}
<div class="kpis small">{ops}</div>
<div class="two"><div class="card"><b>Latence moyenne par étape</b>{hbars([(k, round(v, 2)) for k, v in lat], unit=' ms')}</div>
<div class="card"><b>Taux d'échec par agent</b>{fail_html}<b>Pannes provoquées, par étape</b>
<table><tr><th>Étape</th><th style='text-align:right'>Pannes détectées</th><th style='text-align:right'>Exécutions</th></tr>{step_rows}</table>
<p class="sub">Chaque panne devient un état explicite ; la chaîne va toujours jusqu'à une décision exploitable.</p></div></div>
<div class="card"><b>Si une pièce, un document ou le modèle est indisponible : {len(by_name)} perturbations sur les 4 cas</b>
<span class="sub">(une seule modification à la fois ; « automatique » vient du cas 004, refusé par exclusion quoi qu'il arrive)</span>
<table><tr><th>Perturbation</th><th style='text-align:right'>Réussies</th><th>Routes obtenues</th><th>États signalés</th><th></th></tr>{pert_rows}</table></div>
{abl_html}

{_section('limites', '6. Limites', "Ce qui reste fragile ou non mesuré.")}
<div class="card"><ul class="lim">
<li>Peu de dossiers étiquetés (4 + 12 écrits par l'équipe, 35 générés) : chiffres indicatifs. Un jeu écrit par un tiers serait plus probant.</li>
<li>Le jeu généré (graine 2026) a révélé deux défauts de l'arbitre, corrigés ensuite ; sur ce jeu, la mesure après correction n'est plus indépendante. La graine 2027 a été lancée une seule fois après correction.</li>
<li>Règle prudente : une police de moins de 180 jours bloque l'automatisation (écart CLM-HLD-012, envoyé en revue au lieu d'être accepté).</li>
<li>Poids des signaux de fraude fixés à la main ; le modèle appris confirme deux signaux mais n'est pas branché sur la décision.</li>
<li>La vérification « la citation soutient la conclusion » est faite par des règles écrites par l'équipe : elle repère une citation contraire ou hors sujet, pas une nuance ; elle ne remplace pas une relecture humaine.</li>
<li>Images du kit = dessins vectoriels, lus par leur structure. Sur vraie photo, le détecteur trouve mal les petites rayures et bosses et ne localise pas la pièce du véhicule.</li>
<li>Le contrat synthétique ne compte que 5 clauses : la recherche de clauses (BM25 + dense) est peu mise à l'épreuve ici. Elle est conçue pour un contrat réel de plusieurs dizaines de pages, et l'arbitre vérifie toujours la garantie dans la police.</li>
<li>Pas de modalité audio ; équité non mesurée.</li></ul></div>"""
    return page("Tableau de bord", body, "dashboard")


# --- Guide du jury ---------------------------------------------------------------------------
@app.get("/jury", response_class=HTMLResponse)
def jury():
    code = [("Schéma Pydantic de l'EvidenceStore", "vericlaim/schemas.py", "contracts/evidence-store.schema.json"),
            ("Validateur qui rejette une citation inexistante", "vericlaim/validators/citations.py", "tests : test_invented_citation_is_rejected_then_regenerated"),
            ("Vérification « la citation soutient la décision »", "vericlaim/validators/support.py", "tests/test_support.py"),
            ("Orchestrateur : erreurs et revue humaine", "vericlaim/orchestrator.py", "graphe fixe, 5 états d'erreur"),
            ("Score de fraude et signaux", "vericlaim/agents/fraud_agent.py", "vericlaim/agents/checks.py (poids des signaux)"),
            ("Arbitre aveugle", "vericlaim/agents/arbiter.py", "test : test_blind_arbiter_works_without_raw_files"),
            ("Tests des 4 cas et des perturbations", "tests/test_pipeline.py", "evaluation/perturbations.py")]
    code_rows = "".join(f"<tr><td>{e(a)}</td><td><code>{e(b)}</code></td><td class='sub'>{e(c)}</td></tr>" for a, b, c in code)
    models = [("Images (vraies photos)", "YOLOv8n-seg (Ultralytics) entraîné par l'équipe sur VehiDE (Kaggle, Apache 2.0)", "local, CPU"),
              ("Images du kit (SVG)", "lecture de la structure du dessin, sans modèle", "local"),
              ("Devis PDF / texte", "pypdf + expressions régulières ; PDF scanné → extraction échouée signalée", "local"),
              ("Contrat (RAG)", "BM25 + all-MiniLM-L6-v2 (sentence-transformers) ; BM25 seul hors ligne", "local"),
              ("Fraude", "règles pondérées (décision) ; gradient boosting scikit-learn sur Kaggle CC0 (mesure seulement)", "local"),
              ("Arbitre, lettre", "règles déterministes, aucun LLM", "local")]
    model_rows = "".join(f"<tr><td>{e(a)}</td><td>{e(b)}</td><td>{e(c)}</td></tr>" for a, b, c in models)
    qa = [("Quelle partie est déterministe, laquelle est probabiliste ?",
           "Déterministes : réception, orchestrateur, extraction du formulaire et du devis, contrôles de cohérence, score de fraude, "
           "arbitre, validateurs, lettre. Probabilistes : le détecteur d'images (YOLO) et la recherche dense des clauses ; leur "
           "sortie entre dans l'EvidenceStore avec une confiance."),
          ("Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?",
           "L'arbitre reçoit uniquement l'objet EvidenceStore validé (decide(store)) ; un test supprime toutes les pièces du disque "
           "et vérifie que la décision est identique."),
          ("Comment détectez-vous une citation inventée ?",
           "Chaque citation doit être un evidence_id du store ou une clause du contrat. Sinon : état citation_invalid, journalisé, "
           "régénération ; après échec répété, revue humaine. Testé avec un arbitre défaillant (4/4 rejetées)."),
          ("Quels cas doivent obligatoirement aller à un humain ?",
           "Pièce manquante ou illisible, incohérence entre modalités, contradiction matérielle ou score ≥ 0,5 (revue fraude), "
           "confiance < 0,7, photo sans dommage visible, police de moins de 180 jours, instruction cachée dans un document."),
          ("Qu'avez-vous mesuré, et quelles erreurs restent non mesurées ?",
           "Mesuré : 4 cas, jeu caché de 12, jeu généré de 35, 39 perturbations, citations, fraude (règles et modèle), vision "
           "sur 1 162 photos, latence et coût. Non mesuré : audio, équité, jugement humain sur la pertinence des citations.")]
    qa_html = "".join(f"<div class='card'><b>{e(q)}</b><p style='margin:6px 0 0'>{e(a)}</p></div>" for q, a in qa)
    body = f"""<h1>Guide du jury</h1>
<p class="sub">Ce que demandent EVALUATOR_GUIDE.md, RESULTS_EXPECTATIONS.md et SUBMISSION.md, au même endroit.</p>
<h2 class="sec">Lancer le prototype</h2>
<div class="card"><pre>pip install -r requirements.txt
python -m pytest -q                # tests : 4 cas, perturbations, arbitre aveugle, citations, portail
python -m vericlaim                # 4 dossiers de l'organisateur -> results/
python -m vericlaim.portal         # ce portail : http://127.0.0.1:8000</pre>
<p class="sub">Aucune clé API, aucun service payant : tout tourne en local sur CPU (coût estimé 0 € par dossier).
Données : uniquement les dossiers synthétiques du dépôt ; les datasets externes restent en local.</p></div>
<h2 class="sec">Modèles et services utilisés</h2>
<div class="card"><table><tr><th>Étape</th><th>Méthode ou modèle</th><th>Exécution</th></tr>{model_rows}</table></div>
<h2 class="sec">Déroulé de démonstration (SUBMISSION.md)</h2>
<div class="card"><ol>
<li>Présenter le dossier entrant : <a href="/claims/CLM-SYN-001#s1">CLM-SYN-001</a> (normal), puis <a href="/claims/CLM-SYN-003#s1">CLM-SYN-003</a> (suspect).</li>
<li>Montrer les sorties des spécialistes : étape 2 de la page du dossier.</li>
<li>Montrer l'EvidenceStore et les identifiants de preuves : étape 3.</li>
<li>Afficher la décision, les citations et le score de fraude : étape 4.</li>
<li>Exécuter un cas dégradé : étape 5, un clic (pièce supprimée, date modifiée, fichier illisible).</li></ol></div>
<h2 class="sec">Code à examiner</h2>
<div class="card"><table><tr><th>Élément demandé</th><th>Fichier</th><th>Preuve</th></tr>{code_rows}</table></div>
<h2 class="sec">Questions de soutenance</h2>
{qa_html}"""
    return page("Guide du jury", body, "jury")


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
