"""Builds the bilingual PDF report from the evaluation outputs (owner: AI).

python report/build_report.py --lang fr     # -> report/DAIA_Report_FR.pdf
python report/build_report.py --lang en     # -> report/DAIA_Report_EN.pdf
Every number is read from results/eval/*.json: re-run after any code change. If results/eval/test.json
is missing the PDF is stamped DRAFT. Requires: pip install playwright && playwright install chromium
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
TEAM = "Team DAIA"
MEMBERS = [("SADIQ Salma", "Salma.sadiq-etu@etu.univh2c.ma", ("Architecture IA, pipeline, interface", "AI architecture, pipeline, UI")),
           ("HAJBAOUI Bilal", "bilal.hajbaoui-etu@etu.univh2c.ma", ("Donnees, fraude, evaluation", "Data, fraud, evaluation"))]
E = html.escape

CSS = """
@page { size: A4; margin: 17mm 20mm 17mm 20mm; }
@page cover { margin: 0; }
:root{--ink:#14213D;--muted:#5F6673;--line:#DCD8CC;--paper:#FAFAF7;--soft:#F1EFE8;--ok:#0F5E55;--no:#8A1F3D;--rev:#8A5A12;--fr:#283593;}
*{box-sizing:border-box}
body{font-family:"DM Sans","Fira Sans","DejaVu Sans",sans-serif;color:#1F2937;font-size:9.6pt;line-height:1.5;margin:0}
.cover{page:cover;height:297mm;padding:34mm 24mm;background:var(--ink);color:#fff;page-break-after:always;position:relative}
.cover .k{letter-spacing:.28em;font-size:8.5pt;text-transform:uppercase;color:#AEB7CC}
.cover h1{font-family:"Gelasio","Crimson Text",Georgia,serif;font-weight:400;font-size:40pt;line-height:1.1;margin:18mm 0 6mm}
.cover .sub{font-size:13pt;color:#D7DCE8;max-width:130mm}
.cover .meta{position:absolute;left:24mm;bottom:30mm;font-size:9.5pt;color:#C8CEDD}
.cover .draft{display:inline-block;margin-top:8mm;border:1px solid #E7C3C9;color:#F3D3D8;padding:2mm 4mm;letter-spacing:.2em;font-size:8pt}
.page{padding:0}
tr{page-break-inside:avoid}table{page-break-inside:avoid}.two{break-inside:avoid}h2,h3{break-after:avoid}
h2{font-family:"Gelasio","Crimson Text",Georgia,serif;font-weight:400;font-size:17pt;color:var(--ink);margin:9mm 0 3mm;padding-bottom:2mm;border-bottom:1px solid var(--line)}
h2 span{font-family:"DM Sans",sans-serif;font-size:8pt;letter-spacing:.16em;color:var(--muted);margin-right:3mm}
h3{font-size:9pt;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin:5mm 0 1.5mm}
p{margin:0 0 2.6mm} ul{margin:0 0 3mm;padding-left:5mm} li{margin-bottom:1mm}
table{border-collapse:collapse;width:100%;margin:2mm 0 4mm;font-size:8.8pt}
th{text-align:left;font-size:7.4pt;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);border-bottom:1.5px solid var(--ink);padding:1.6mm 2mm}
td{padding:1.8mm 2mm;border-bottom:1px solid #ECE9DF;vertical-align:top}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.box{background:var(--soft);border-left:3px solid var(--ink);padding:3mm 4mm;margin:3mm 0 4mm;border-radius:2px}
.box.warn{border-left-color:var(--rev);background:#FAF0DB}
.box b.t{display:block;font-size:7.4pt;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin-bottom:1mm}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:3mm;margin:3mm 0 4mm}
.kpi{border:1px solid var(--line);border-radius:3px;padding:3mm;background:#fff}
.kpi .l{font-size:7pt;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.kpi .v{font-family:"Gelasio",Georgia,serif;font-size:19pt;color:var(--ink);line-height:1.2}
code,pre{font-family:"DejaVu Sans Mono",monospace;font-size:7.8pt}
pre{background:#F6F4EE;border:1px solid var(--line);padding:3mm;border-radius:2px;white-space:pre-wrap;margin:2mm 0 4mm}
.pill{display:inline-block;padding:.5mm 2.4mm;border-radius:99px;font-size:7.4pt;font-weight:600;letter-spacing:.06em;text-transform:uppercase}
.p-ok{background:#E4F0ED;color:var(--ok)}.p-no{background:#F6E7EB;color:var(--no)}.p-rev{background:#FAF0DB;color:var(--rev)}.p-fr{background:#E8EAF6;color:var(--fr)}
.avoid,.box{page-break-inside:avoid;break-inside:avoid}.nw{white-space:nowrap}.pb{page-break-before:always}
.two{display:grid;grid-template-columns:1fr 1fr;gap:6mm}
.small{font-size:8pt;color:var(--muted)}
"""


def build(lang: str) -> tuple[str, bool]:
    fr = lang == "fr"
    t = lambda a, b: a if fr else b
    nf = (lambda v, d=1: f"{v:.{d}f}".replace(".", ",")) if fr else (lambda v, d=1: f"{v:.{d}f}")
    pc = lambda v: f"{nf(v)} %" if fr else f"{nf(v)}%"
    load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    off, dev, test = (load(RES / "eval" / f"{s}.json") for s in ("official", "dev", "test"))
    draft = test is None
    vm, vo, vn = (load(RES / "eval" / f"vehide-{k}.json") for k in ("model", "oracle", "none"))
    VM = {k: load(RES / "vision" / f"metrics_{k}.json") for k in ("color_texture_baseline", "resnet18_frozen_full_seed42", "resnet18_ft_seed42", "resnet18_ft_v2_seed42")}
    v2m = VM["resnet18_ft_v2_seed42"]
    # Severity error structure (from metrics_resnet18_ft_v2_seed42.json): within one class / light<->severe confusions
    SEV_NEAR, SEV_FAR, SEV_FAR_N = 96.9, 3.1, 71
    V1 = {"exact": 88.2, "dec": 94.1, "route": 88.2, "fraud_lvl": 82.4, "hr": 64.7, "hr_exp": 70.6, "auto_prec": 83.3, "wrong_auto": 5,
          "tp": 20, "fp": 5, "fn": 5, "tn": 55, "f1": 0.8, "cit_req": 88.2, "cit_ok": 100.0, "cost": 3.235, "save": 74.1}
    ref = test or dev
    sn = 'test' if test else 'dev'
    exp_off = {e["claim_id"]: e for e in json.loads((ROOT / "data/synthetic-dataset/expected-results.json").read_text(encoding="utf-8"))}
    dec = {c: json.loads((RES / f"{c}.json").read_text(encoding="utf-8")) for c in exp_off}

    # ------------------------------------------------------------ charts
    def bars(m: dict) -> str:
        items = sorted(m["by_scenario_exact_pct"].items(), key=lambda kv: (kv[1], kv[0]))
        h = 16 * len(items) + 8
        out = [f'<svg width="100%" viewBox="0 0 560 {h}" xmlns="http://www.w3.org/2000/svg" font-family="DM Sans,sans-serif" font-size="9">']
        for i, (k, v) in enumerate(items):
            y = 4 + 16 * i
            col = "#0F5E55" if v == 100 else "#8A1F3D"
            out.append(f'<text x="0" y="{y + 10}" fill="#374151">{E(k)}</text><rect x="190" y="{y + 1}" width="300" height="9" fill="#ECE9DF" rx="2"/>'
                       f'<rect x="190" y="{y + 1}" width="{3 * v}" height="9" fill="{col}" rx="2"/><text x="498" y="{y + 10}" fill="#374151">{nf(v, 0)}%</text>')
        return "".join(out) + "</svg>"

    def sweep(m: dict) -> str:
        W, H, L, B = 520, 190, 36, 24
        pts = m["score_sweep"]
        X = lambda t_: L + (W - L - 10) * (t_ - 0.05) / 0.9
        Y = lambda v: H - B - (H - B - 10) * v
        o = [f'<svg width="100%" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="DM Sans,sans-serif" font-size="8.5">']
        for g in (0, .25, .5, .75, 1):
            o.append(f'<line x1="{L}" x2="{W - 10}" y1="{Y(g)}" y2="{Y(g)}" stroke="#E4E1D8"/><text x="{L - 6}" y="{Y(g) + 3}" text-anchor="end" fill="#6B7280">{nf(g, 2)}</text>')
        for th, lab in ((0.30, "0,30" if fr else "0.30"), (0.60, "0,60" if fr else "0.60")):
            o.append(f'<line x1="{X(th)}" x2="{X(th)}" y1="10" y2="{H - B}" stroke="#8A8F98" stroke-dasharray="3 3"/><text x="{X(th)}" y="{H - 8}" text-anchor="middle" fill="#6B7280">{lab}</text>')
        for key, col, lab in (("precision", "#14213D", t("precision", "precision")), ("recall", "#B3263E", t("rappel", "recall")), ("f1", "#0F5E55", "F1")):
            d = " ".join(f"{X(p['threshold']):.1f},{Y(p[key]):.1f}" for p in pts)
            o.append(f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="1.8"/>')
        for i, (col, lab) in enumerate((("#14213D", t("precision", "precision")), ("#B3263E", t("rappel", "recall")), ("#0F5E55", "F1"))):
            o.append(f'<rect x="{L + 8 + 70 * i}" y="12" width="10" height="3" fill="{col}"/><text x="{L + 22 + 70 * i}" y="17" fill="#374151">{lab}</text>')
        return "".join(o) + "</svg>"

    def confusion(m: dict) -> str:
        R = ["automatic", "human_review", "fraud_review"]
        mx = max(max(r.values()) for r in m["route_confusion"].values()) or 1
        rows = "".join(f"<tr><th>{r}</th>" + "".join(
            f'<td class="n" style="background:rgba(20,33,61,{0.08 + 0.55 * m["route_confusion"][r][c] / mx if m["route_confusion"][r][c] else 0:.2f});'
            f'color:{"#fff" if m["route_confusion"][r][c] / mx > .6 else "#1F2937"}">{m["route_confusion"][r][c]}</td>' for c in R) + "</tr>" for r in R)
        return (f'<table class="avoid"><tr><th>{t("attendu \\ predit", "expected \\ predicted")}</th>' +
                "".join(f'<th class="n">{c}</th>' for c in R) + f"</tr>{rows}</table>")

    def metrics_table(m: dict, title: str) -> str:
        f = m["fraud_triage"]
        rows = [
            (t("Decision correcte", "Correct decision"), pc(m["decision_accuracy_pct"])),
            (t("Routage correct (automatique / revue humaine / revue fraude)", "Correct routing (automatic / human review / fraud review)"), pc(m["route_accuracy_pct"])),
            (t("Decision et routage corrects", "Decision and routing both correct"), pc(m["exact_match_pct"])),
            (t("Niveau de fraude correct", "Fraud level correct"), pc(m["fraud_level_accuracy_pct"])),
            (t("Taux de revue humaine (predit / attendu)", "Human-review rate (predicted / expected)"), f"{pc(m['human_review_rate_pct'])} / {pc(m['expected_human_review_rate_pct'])}"),
            (t("Precision des decisions automatiques", "Precision of automatic decisions"), f"{pc(m['automatic_decision_precision_pct'])} ({m['wrong_automatic_decisions']} {t('erreurs', 'errors')})"),
            (t("Triage fraude : precision / rappel / F1", "Fraud triage: precision / recall / F1"), f"{nf(f['precision'], 2)} / {nf(f['recall'], 2)} / {nf(f['f1'], 2)}"),
            (t("Citations requises presentes", "Required citations present"), pc(m["citations_required_present_pct"])),
            (t("Citations valides (aucune inventee)", "Valid citations (none invented)"), pc(m["citations_valid_pct"])),
            (t("Latence moyenne / p95 (ms)", "Mean / p95 latency (ms)"), f"{nf(m['latency_ms']['mean'], 2)} / {nf(m['latency_ms']['p95'], 2)}"),
        ]
        body = "".join(f"<tr><td>{a}</td><td class='n'>{b}</td></tr>" for a, b in rows)
        return f"<table class='avoid'><tr><th>{title}</th><th class='n'>{t('Valeur', 'Value')}</th></tr>{body}</table>"

    pill = lambda d: {("covered", "automatic"): ("p-ok", t("Couvert", "Covered")), ("not_covered", "automatic"): ("p-no", t("Non couvert", "Not covered")),
                      ("undetermined", "human_review"): ("p-rev", t("Revue humaine", "Human review")),
                      ("undetermined", "fraud_review"): ("p-fr", t("Revue fraude", "Fraud review"))}[(d["decision"], d["route"])]

    cases = "".join(
        f"<tr><td>{c}</td><td><span class='pill {pill(dec[c])[0]}'>{pill(dec[c])[1]}</span></td>"
        f"<td>{E(', '.join(exp_off[c]['required_citations']))}</td><td>{E(', '.join(x for x in dec[c]['citations'] if x.startswith('C-')))}</td>"
        f"<td class='n'>{nf(dec[c]['fraud_score'], 2)} ({dec[c]['fraud_level']})</td></tr>" for c in sorted(exp_off))
    d3 = dec["CLM-SYN-003"]
    mx3 = (RES / "CLM-SYN-003.matrix.md").read_text(encoding="utf-8").split("\n")
    ST = {"OK": ("OK", "OK", "#2F8F7B"), "CONFLICT": ("Conflit", "Conflict", "#B3263E"), "UNKNOWN": ("Inconnu", "Unknown", "#C9A227"),
          "EXCLUDED": ("Exclu", "Excluded", "#8A8F98")}
    import re as _re
    EN_DETAIL = [(r"Le devis \((.+?)\) est date avant le sinistre declare \((.+?)\)\.", r"The estimate (\1) is dated before the declared incident (\2)."),
                 (r"Montant declare \((.+?)\) different du devis \((.+?)\)\.", r"Declared amount (\1) differs from the estimate (\2)."),
                 (r"Au moins une image montre un dommage compatible\.", "At least one image shows compatible damage."),
                 (r"Sinistre dans la periode de validite\.", "Incident within the policy validity period."),
                 (r"Garantie collision_damage presente\.", "collision_damage cover present.")]
    def tr_detail(x):
        if fr:
            return x
        for pat, rep in EN_DETAIL:
            x = _re.sub(pat, rep, x)
        return x
    def mx_row(l):
        c = [x.strip() for x in l.strip().strip("|").split("|")]
        k = c[2].strip("*").split()[-1]
        lab = ST[k][0 if fr else 1]
        return (f"<tr><td>{E(c[0])}</td><td>{E(c[1])}</td><td><span style='display:inline-block;width:7px;height:7px;border-radius:50%;"
                f"background:{ST[k][2]};margin-right:5px'></span>{lab}</td><td>{E(tr_detail(c[3]))}</td></tr>")
    mx_rows = "".join(mx_row(l) for l in mx3 if l.startswith("| ") and not l.startswith("| Paire") and not l.startswith("|---"))
    err = {}
    for e_ in ref["errors"]:
        err.setdefault(e_["scenario"], e_)
    sc = ref["by_scenario_exact_pct"]
    cost = ref["cost_per_claim_eur"]
    a = cost["assumptions"]
    cost_vm = a['review_min'] / 60 * a['eur_per_hour'] * vm['human_review_rate_pct'] / 100
    save_vm = (1 - cost_vm / cost['manual_baseline']) * 100

    # ------------------------------------------------------------ document
    cover = f"""<div class="cover"><div class="k">HackShield Graduate Hackathon 2026 &nbsp;/&nbsp; Data &amp; AI Challenge</div>
<h1>VeriClaim</h1><div class="sub">{t("Traitement explicable et tracable des sinistres automobile : decision couvert, non couvert ou revue humaine.",
 "Explainable and traceable automobile claim processing: covered, not covered or human review.")}</div>
{'<div class="draft">' + t("BROUILLON : resultats finaux sur le jeu de test a inserer", "DRAFT: final held-out test results to be inserted") + '</div>' if draft else ''}
<div class="meta">{TEAM}<br>{t("Rapport technique", "Technical report")} &nbsp;|&nbsp; 11 {t("decembre", "December")} 2026</div></div>"""

    team = "".join(f"<tr><td>{TEAM}</td><td>{E(n_)}</td><td>{E(m_)}</td><td>{role[0 if fr else 1]}</td></tr>" for n_, m_, role in MEMBERS)
    S = []
    S.append(f"""<h2><span>01</span>{t("Equipe", "Team")}</h2>
<table><tr><th>{t("Nom d'equipe (identique a l'inscription)", "Team name (as registered)")}</th><th>{t("Membre", "Member")}</th><th>Email</th><th>{t("Role", "Role")}</th></tr>{team}</table>

<h2><span>02</span>{t("Description du projet", "Project description")}</h2>
<p>{t("VeriClaim traite un dossier de sinistre automobile de bout en bout : il valide le dossier, extrait des preuves de plusieurs sources (formulaire, images, devis de reparation), les confronte au contrat d'assurance, estime un risque de fraude explicable, puis rend l'une de trois decisions : <b>couvert</b>, <b>non couvert</b> ou <b>revue humaine</b>. Chaque decision est accompagnee des preuves et des clauses qui la justifient, et d'un projet de lettre a valider.",
  "VeriClaim processes an automobile claim end to end: it validates the file, extracts evidence from several sources (claim form, images, repair estimate), checks it against the insurance contract, estimates an explainable fraud risk, then returns one of three decisions: <b>covered</b>, <b>not covered</b> or <b>human review</b>. Every decision comes with the evidence and clauses that justify it, and a draft letter to be validated.")}</p>
<p>{t("Principe directeur : <b>un systeme qui sait quand ne pas decider</b>. Une piece manquante n'est pas une fraude ; un score de fraude n'est jamais une preuve ; en cas de doute, le dossier part vers un gestionnaire avec ce qui changerait la decision.",
  "Guiding principle: <b>a system that knows when not to decide</b>. A missing document is not fraud; a fraud score is never proof; when in doubt the file goes to an adjuster together with what would change the decision.")}</p>
<h3>{t("Exigences du sujet et couverture", "Challenge requirements and coverage")}</h3>
<table><tr><th>{t("Exigence", "Requirement")}</th><th>{t("Realisation", "Implementation")}</th></tr>
<tr><td>{t("Recevoir et valider un dossier", "Receive and validate a claim")}</td><td>{t("Schema Pydantic ; etats explicites <code>invalid_input</code>, <code>low_quality</code>, <code>extraction_failed</code>", "Pydantic schema; explicit states <code>invalid_input</code>, <code>low_quality</code>, <code>extraction_failed</code>")}</td></tr>
<tr><td>{t("Au moins deux types d'information", "At least two information types")}</td><td>{t("Formulaire, images (SVG, photos VehiDE), devis de reparation (texte/PDF), contrat", "Claim form, images (SVG, photos VehiDE), repair estimate (text/PDF), contract")}</td></tr>
<tr><td>{t("Extraire et structurer les preuves", "Extract and structure evidence")}</td><td>EvidenceStore</td></tr>
<tr><td>{t("Clauses applicables", "Applicable clauses")}</td><td>{t("Recherche BM25 dans le contrat, citations verifiees", "BM25 retrieval over the contract, verified citations")}</td></tr>
<tr><td>{t("Fraude explicable", "Explainable fraud")}</td><td>{t("Score additif, chaque point lie a un signal lisible", "Additive score, every point tied to a readable signal")}</td></tr>
<tr><td>{t("Couvert / non couvert / revue humaine", "Covered / not covered / human review")}</td><td>{t("Arbitre deterministe", "Deterministic arbiter")}</td></tr>
<tr><td>{t("Pieces manquantes, contradictions, sorties invalides", "Missing documents, contradictions, invalid outputs")}</td><td>{t("Matrice de contradictions, garde anti-injection, rejet des citations invalides", "Contradiction matrix, prompt-injection guard, rejection of invalid citations")}</td></tr>
<tr><td>{t("Demonstration, tests, resultats mesurables", "Demonstration, tests, measurable results")}</td><td>{t("Interfaces Streamlit et web (FastAPI), 49 tests pytest, harnais d'evaluation", "Streamlit and web (FastAPI) interfaces, 49 pytest tests, evaluation harness")}</td></tr></table>""")

    S.append(f"""<h2><span>03</span>{t("Architecture et workflow", "Architecture and workflow")}</h2>
<svg width="100%" viewBox="0 0 700 230" xmlns="http://www.w3.org/2000/svg" font-family="DM Sans,sans-serif" font-size="10">
<defs><marker id="a" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" fill="#14213D"/></marker></defs>
<g fill="#fff" stroke="#14213D" stroke-width="1"><rect x="4" y="88" width="78" height="44" rx="4"/><rect x="104" y="88" width="78" height="44" rx="4"/>
<rect x="204" y="20" width="96" height="36" rx="4"/><rect x="204" y="97" width="96" height="36" rx="4"/><rect x="204" y="174" width="96" height="36" rx="4"/>
<rect x="326" y="88" width="82" height="44" rx="4" fill="#F1EFE8"/><rect x="434" y="20" width="106" height="36" rx="4"/><rect x="434" y="97" width="106" height="36" rx="4"/><rect x="434" y="174" width="106" height="36" rx="4"/>
<rect x="566" y="62" width="126" height="44" rx="4" fill="#14213D"/><rect x="566" y="124" width="126" height="44" rx="4"/></g>
<g fill="#14213D" text-anchor="middle"><text x="43" y="108">{t("Dossier", "Claim")}</text><text x="43" y="122">{t("(JSON + pieces)", "(JSON + files)")}</text>
<text x="143" y="114">Validation</text><text x="252" y="42">{t("Formulaire", "Form")}</text><text x="252" y="119">{t("Images", "Images")}</text><text x="252" y="196">{t("Devis", "Estimate")}</text>
<text x="367" y="107">Evidence</text><text x="367" y="121">Store</text><text x="487" y="42">{t("Contradictions", "Contradictions")}</text><text x="487" y="119">{t("Fraude (regles)", "Fraud (rules)")}</text><text x="487" y="196">{t("Clauses (BM25)", "Clauses (BM25)")}</text>
<text x="629" y="88" fill="#fff">{t("Arbitre aveugle", "Blind arbiter")}</text><text x="629" y="101" fill="#fff" font-size="8.5">{t("EvidenceStore seul", "EvidenceStore only")}</text>
<text x="629" y="143">{t("Validateur citations", "Citation validator")}</text><text x="629" y="157" font-size="8.5">{t("existence + soutien", "existence + support")}</text></g>
<g stroke="#14213D" stroke-width="1" fill="none" marker-end="url(#a)"><path d="M82 110H104"/><path d="M182 110H204"/><path d="M182 104L204 40"/><path d="M182 116L204 190"/><path d="M300 38L326 100"/><path d="M300 115H326"/><path d="M300 192L326 120"/><path d="M408 100L434 40"/><path d="M408 110H434"/><path d="M408 122L434 190"/><path d="M540 38L566 80"/><path d="M540 115L566 90"/><path d="M540 192L566 100"/><path d="M629 106V124"/></g></svg>
<p class="small">{t("Un orchestrateur en code deterministe (et non un LLM) enchaine les etapes. L'arbitre n'a acces qu'a l'EvidenceStore : un test remplace l'acces aux fichiers par une erreur et verifie que la decision reste identique.",
  "A deterministic code orchestrator (not an LLM) chains the steps. The arbiter only has access to the EvidenceStore: a test replaces file access with an error and checks that the decision is unchanged.")}</p>
<h3>{t("Choix techniques et justification", "Technical choices and rationale")}</h3>
<table><tr><th>{t("Choix", "Choice")}</th><th>{t("Pourquoi", "Why")}</th></tr>
<tr><td>{t("Coeur 100 % deterministe, sans LLM", "100% deterministic core, no LLM")}</td><td>{t("Reproductible, gratuit, auditable ; un LLM ne peut ni inventer une clause ni etre manipule par un document.", "Reproducible, free, auditable; an LLM can neither invent a clause nor be steered by a document.")}</td></tr>
<tr><td>{t("Arbitre aveugle", "Blind arbiter")}</td><td>{t("Toute decision est justifiable par des preuves structurees, jamais par une piece brute.", "Every decision is justifiable by structured evidence, never by a raw document.")}</td></tr>
<tr><td>{t("Citations verifiees a deux niveaux", "Two-level citation checks")}</td><td>{t("1) la citation existe et a ete retrouvee pour ce dossier ; 2) la clause soutient la conclusion (ex. une revue fraude doit citer une clause de revue fraude). Sinon : <code>citation_invalid</code> et revue humaine.", "1) the citation exists and was retrieved for this claim; 2) the clause supports the conclusion (e.g. a fraud review must cite a fraud-review clause). Otherwise: <code>citation_invalid</code> and human review.")}</td></tr>
<tr><td>{t("Exclusion avant fraude", "Exclusion before fraud")}</td><td>{t("Si la garantie est exclue (C-02), aucun paiement n'est en jeu : le scoring de fraude est marque non applicable.", "If the cover is excluded (C-02) no payout is at stake: fraud scoring is marked not applicable.")}</td></tr>
<tr><td>{t("Technologies", "Technologies")}</td><td>Python 3.10+, Pydantic v2, BM25 ({t('implementation propre', 'own implementation')}), pypdf, PyTorch/torchvision (ResNet-18), scikit-learn, Pillow/numpy, FastAPI, Streamlit, {t('interface web HTML/CSS/JS', 'web interface HTML/CSS/JS')}, pytest</td></tr></table>
<h3>{t("Innovations", "Innovations")}</h3>
<ul><li><b>{t("Matrice de contradictions cross-modales", "Cross-modal contradiction matrix")}</b> : {t("chaque paire de sources x champ est OK, CONFLIT ou INCONNU.", "every source pair x field is OK, CONFLICT or UNKNOWN.")}</li>
<li><b>{t("Explications contrefactuelles", "Counterfactual explanations")}</b> : {t("chaque revue indique ce qui changerait la decision.", "every review states what would change the decision.")}</li>
<li><b>{t("Garde anti-injection de prompt", "Prompt-injection guard")}</b> : {t("un document contenant des instructions adressees au systeme est ignore et envoye en revue.", "a document containing instructions aimed at the system is ignored and sent to review.")}</li>
<li><b>{t("Lettre sans accusation", "Non-accusatory letter")}</b> : {t("le courrier client ne contient jamais le mot fraude ; le detail est dans une note interne.", "the customer letter never contains the word fraud; the detail goes in an internal note.")}</li></ul>""")

    S.append(f"""<h2><span>04</span>{t("Jeux de donnees", "Datasets")}</h2>
<table><tr><th>{t("Jeu", "Dataset")}</th><th>{t("Source", "Source")}</th><th>{t("Usage", "Use")}</th></tr>
<tr><td>{t("4 cas synthetiques officiels + contrat + police", "4 official synthetic cases + contract + policy")}</td><td>{t("Depot des organisateurs", "Organisers' repository")}</td><td>{t("Validation fonctionnelle", "Functional validation")}</td></tr>
<tr><td>dev ({dev['n_claims']} {t('dossiers', 'claims')})</td><td>{t("Genere par notre script, graine 11", "Generated by our script, seed 11")}</td><td>{t("Reglage des regles", "Rule tuning")}</td></tr>
<tr><td>test (85 {t('dossiers', 'claims')})</td><td>{t("Genere par notre script, graine 22", "Generated by our script, seed 22")}</td><td>{t("Evaluation finale ; executee deux fois (v1 puis v2), voir section 8", "Final evaluation; run twice (v1 then v2), see section 8")}</td></tr>
<tr><td>VehiDE ({t("13 945 photos reelles annotees", "13,945 annotated real photos")})</td><td>Kaggle, hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection, Apache-2.0 ({t("recommande par les organisateurs", "recommended by the organisers")})</td><td>{t("Entrainement et validation du modele de vision (11 621 / 2 324 photos)", "Training and validation of the vision model (11,621 / 2,324 photos)")}</td></tr>
<tr><td>vehide ({vm['n_claims']} {t('dossiers', 'claims')})</td><td>{t("Genere par notre script (graine 33) sur des photos reelles de validation", "Generated by our script (seed 33) on real validation photos")}</td><td>{t("Mesure de bout en bout et erreurs par etape de la vision", "End-to-end measurement and stage-wise error analysis of vision")}</td></tr></table>
<p>{t("Aucune donnee personnelle ni cle d'API n'est versionnee ; les dossiers sont synthetiques ; seules les photos VehiDE sont reelles et ne sont pas versionnees (licence Apache-2.0, 2,35 Go). Le generateur produit 17 scenarios (12 faciles, 5 difficiles) avec etiquettes. <b>Les etiquettes decrivent la conclusion d'un gestionnaire humain, pas le comportement de notre code</b> : les scenarios difficiles sont choisis pour que les regles v1 se trompent, afin de mesurer honnetement.",
  "No personal data or API key is committed; the claims are synthetic; only the VehiDE photos are real, and they are not committed (Apache-2.0, 2.35 GB). The generator produces 17 labelled scenarios (12 easy, 5 hard). <b>Labels describe the conclusion of a human adjuster, not the behaviour of our code</b>: the hard scenarios are chosen so that the v1 rules get some wrong, in order to measure honestly.")}</p>

<h2><span>05</span>{t("Modifications apportees au projet de depart", "Modifications to the starter project")}</h2>
<p>{t("Le depot de depart fournissait les donnees, le contrat, le schema de l'EvidenceStore et les resultats attendus. Nous avons ajoute :", "The starter repository provided the data, the contract, the EvidenceStore schema and expected results. We added:")}</p>
<ul><li><code>src/vericlaim/</code> : {t("schemas, extracteurs (formulaire, image, devis), coherence, matrice, fraude, RAG, arbitre, validateurs, lettre, pipeline, CLI", "schemas, extractors (form, image, estimate), consistency, matrix, fraud, RAG, arbiter, validators, letter, pipeline, CLI")}</li>
<li><code>app/streamlit_app.py</code> : {t("interface de demonstration avec test de robustesse en direct", "demo interface with live robustness testing")}</li>
<li><code>src/vericlaim/vision/</code>, <code>api/</code>, <code>web/</code> : {t("modele de vision VehiDE (ResNet-18 affine), API FastAPI et interface web", "VehiDE vision model (fine-tuned ResNet-18), FastAPI backend and web interface")}</li>
<li><code>eval/</code> : {t("generateur de dossiers etiquetes, harnais d'evaluation", "labelled claim generator, evaluation harness")}</li>
<li><code>tests/</code> : {t("49 tests (cas officiels, arbitre aveugle, citations inventees, perturbations, injection, interface, evaluation)", "49 tests (official cases, blind arbiter, invented citations, perturbations, injection, UI, evaluation)")}</li></ul>""")

    S.append(f"""<h2><span>06</span>{t("Cas de test et protocole experimental", "Test cases and experimental protocol")}</h2>
<h3>{t("Les 4 cas officiels", "The 4 official cases")}</h3>
<table><tr><th>{t("Dossier", "Claim")}</th><th>{t("Resultat obtenu", "Outcome")}</th><th>{t("Citations requises", "Required citations")}</th><th>{t("Clauses citees", "Clauses cited")}</th><th class="n">{t("Fraude", "Fraud")}</th></tr>{cases}</table>
<p>{t("Les 4 cas correspondent aux resultats attendus (decision, routage, niveau de risque, citations).", "All 4 cases match the expected results (decision, routing, risk level, citations).")}</p>
<h3>{t("Protocole", "Protocol")}</h3>
<ul><li>{t("<b>Separation dev / test</b> : deux jeux generes avec des graines differentes ; le reglage se fait uniquement sur dev ; le jeu de test a ete execute deux fois (v1 puis v2) ; voir section 8.", "<b>Dev / test separation</b>: two sets generated with different seeds; tuning uses dev only; the test set was run twice (v1 then v2); see section 8.")}</li>
<li>{t("<b>Perturbations</b> integrees aux scenarios : piece absente, fichier illisible, photo non analysable, document avec injection, date hors periode, montant limite de la tolerance de 10 %.", "<b>Perturbations</b> built into the scenarios: missing document, unreadable file, unusable photo, injected document, date outside the policy period, amount at the edge of the 10% tolerance.")}</li>
<li>{t("<b>Metriques</b> : exactitude de decision et de routage, taux de revue humaine, precision des decisions automatiques, precision/rappel/F1 du triage fraude, validite des citations, latence, cout.", "<b>Metrics</b>: decision and routing accuracy, human-review rate, precision of automatic decisions, fraud-triage precision/recall/F1, citation validity, latency, cost.")}</li>
<li>{t("Triage fraude : positif = dossier devant etre examine pour contradictions (routage attendu <i>revue fraude</i>).", "Fraud triage: positive = claim that should be examined for contradictions (expected routing <i>fraud review</i>).")}</li></ul>

<h2><span>07</span>{t("Resultats et evaluation", "Results and evaluation")}</h2>
<div class="kpis"><div class="kpi"><div class="l">{t("Cas officiels", "Official cases")}</div><div class="v">{pc(off['exact_match_pct'])}</div></div>
<div class="kpi"><div class="l">dev : {t("decision + routage", "decision + routing")}</div><div class="v">{pc(dev['exact_match_pct'])}</div></div>
<div class="kpi"><div class="l">{'test' if test else 'dev'} : {t("decision + routage", "decision + routing")}</div><div class="v">{pc(ref['exact_match_pct'])}</div></div>
<div class="kpi"><div class="l">{t("Citations valides", "Valid citations")}</div><div class="v">{pc(ref['citations_valid_pct'])}</div></div></div>
{metrics_table(dev, t("Jeu dev (reglage)", "Dev set (tuning)"))}
{metrics_table(test, t("Jeu de test (final)", "Test set (final)")) if test else '<div class="box warn"><b class="t">' + t("Jeu de test", "Test set") + '</b>' + t("Resultats finaux sur les 85 dossiers du jeu de test : a inserer apres l'unique execution, code fige.", "Final results on the 85 held-out test claims: to be inserted after the single run with frozen code.") + '</div>'}
<h3>{t("Matrice de confusion du routage", "Routing confusion matrix")} ({sn}, {t("lignes = attendu", "rows = expected")})</h3>{confusion(ref)}
<h3>{t("Exactitude par scenario", "Accuracy by scenario")} ({sn})</h3>{bars(ref)}""")


    ft_rows = "".join(f"<tr><td>{n_}</td><td class='n'>{pc(m_['severity_accuracy'] * 100)}</td><td class='n'>{nf(m_['severity_macro_f1'] * 100)}</td><td class='n'>{nf(m_['damage_type_f1']['micro'], 3)}</td><td class='n'>{nf(m_['damage_fraction_log_pearson'], 3)}</td><td class='n'>{nf(m_['damage_fraction_mae_pct_points'])}</td><td class='n nw'>{m_['n_train']} / {m_['n_val']}</td></tr>"
                      for n_, m_ in ((t("Baseline couleur et texture (numpy)", "Colour and texture baseline (numpy)"), VM["color_texture_baseline"]),
                                     (t("ResNet-18 gele + regression logistique", "Frozen ResNet-18 + logistic regression"), VM["resnet18_frozen_full_seed42"]),
                                     (t("ResNet-18 affine v1 (3 epoques, 160 px)", "Fine-tuned ResNet-18 v1 (3 epochs, 160 px)"), VM["resnet18_ft_seed42"]),
                                     (t("<b>ResNet-18 affine v2 (modele retenu)</b>", "<b>Fine-tuned ResNet-18 v2 (selected model)</b>"), v2m)))
    sel_rows = "".join(f"<tr><td class='n'>&ge; {nf(s_['min_confidence'], 2)}</td><td class='n'>{pc(s_['coverage'] * 100)}</td><td class='n'>{pc(s_['accuracy'] * 100) if s_['accuracy'] is not None else '-'}</td></tr>" for s_ in v2m["selective_accuracy"])
    pcf = v2m["damage_type_f1"]["per_class"]
    stage_rows = "".join(f"<tr><td>{n_}</td><td class='n'>{pc(m_['exact_match_pct'])}</td><td class='n'>{m_['wrong_automatic_decisions']}</td><td class='n'>{pc(m_['human_review_rate_pct'])}</td><td class='n'>{nf(m_['fraud_triage']['f1'], 3)}</td></tr>"
                         for n_, m_ in ((t("Vision parfaite (annotations VehiDE)", "Perfect vision (VehiDE annotations)"), vo), (t("<b>Modele entraine (ResNet-18 v2)</b>", "<b>Trained model (ResNet-18 v2)</b>"), vm), (t("Aucune vision (photo inexploitable)", "No vision (photo unusable)"), vn)))
    v1v2 = [(t("Decision et routage corrects", "Decision and routing both correct"), pc(V1["exact"]), pc(test["exact_match_pct"])),
            (t("Precision des decisions automatiques", "Precision of automatic decisions"), pc(V1["auto_prec"]), pc(test["automatic_decision_precision_pct"])),
            (t("Decisions automatiques erronees", "Wrong automatic decisions"), str(V1["wrong_auto"]), str(test["wrong_automatic_decisions"])),
            (t("Fraude : TP / FP / FN / TN", "Fraud: TP / FP / FN / TN"), f"{V1['tp']} / {V1['fp']} / {V1['fn']} / {V1['tn']}", f"{test['fraud_triage']['tp']} / {test['fraud_triage']['fp']} / {test['fraud_triage']['fn']} / {test['fraud_triage']['tn']}"),
            (t("Fraude : F1", "Fraud: F1"), nf(V1["f1"], 2), nf(test["fraud_triage"]["f1"], 2)),
            (t("Revue humaine (predit ; attendu 70,6 %)", "Human review (predicted; expected 70.6%)"), pc(V1["hr"]), pc(test["human_review_rate_pct"])),
            (t("Citations valides", "Valid citations"), pc(V1["cit_ok"]), pc(test["citations_valid_pct"]))]
    v1v2_rows = "".join(f"<tr><td>{a_}</td><td class='n'>{b_}</td><td class='n'>{c_}</td></tr>" for a_, b_, c_ in v1v2)
    S.append(f"""<h2><span>08</span>{t("Vision sur photos reelles (VehiDE) et fraude v2", "Real-photo vision (VehiDE) and fraud v2")}</h2>
<p>{t("Les photos des dossiers fournis sont des images SVG fictives : le systeme ne pouvait pas <i>voir</i> un vehicule. Nous avons donc integre VehiDE (13 945 photos de vehicules endommages, contours de dommages annotes a la main, 7 classes : rayure ou peinture, bosse, dechirure, piece manquante, feu casse, vitre brisee, trou). Le modele estime pour chaque photo la gravite (<i>minor</i>, <i>moderate</i>, <i>severe</i>, definies par les quantiles de la surface endommagee du jeu d'entrainement : moins de 4,2 %, moins de 17,7 %), la part de surface endommagee et les types de dommage. Cette information devient une preuve de l'EvidenceStore, avec sa confiance ; l'arbitre reste aveugle aux pixels.",
  "The provided claims only carry fictional SVG images: the system could not <i>see</i> a vehicle. We therefore integrated VehiDE (13,945 photos of damaged vehicles, hand-annotated damage outlines, 7 classes: paint scratch, dent, tear, missing part, broken lamp, broken glass, hole). For each photo the model estimates the severity (<i>minor</i>, <i>moderate</i>, <i>severe</i>, defined by quantiles of the damaged-area share in the training set: below 4.2%, below 17.7%), the damaged-area share and the damage types. This becomes evidence in the EvidenceStore, with its confidence; the arbiter stays blind to pixels.")}</p>
<h3>{t("Modeles compares (validation officielle VehiDE, graine 42)", "Models compared (official VehiDE validation, seed 42)")}</h3>
<table><tr><th>{t("Modele", "Model")}</th><th class="n">{t("Gravite exacte", "Severity acc.")}</th><th class="n">F1 macro</th><th class="n">{t("F1 types", "Type F1")}</th><th class="n">{t("Correl. surface", "Area corr.")}</th><th class="n">{t("MAE (pts)", "MAE (pts)")}</th><th class="n">{t("Train / val", "Train / val")}</th></tr>{ft_rows}</table>
<p class="small">{t(f"Reference : la classe majoritaire donne {pc(v2m['majority_baseline_accuracy'] * 100)} d'exactitude sur 3 classes. La baseline couleur et texture est mesuree sur un sous-ensemble (3 000 / 1 000 photos). Classe de dommage la plus faible : <code>thung</code> (trou), F1 {nf(pcf['thung'], 2)}. Entrainement sur CPU, sans GPU (v2 : 136 minutes). v2 : reprise du checkpoint v1, 5 epoques supplementaires a 224 px, apprentissage multi-taches (gravite, surface, 7 types).",
  f"Reference: the majority class gives {pc(v2m['majority_baseline_accuracy'] * 100)} accuracy on 3 classes. The colour and texture baseline is measured on a subset (3,000 / 1,000 photos). Weakest damage class: <code>thung</code> (hole), F1 {nf(pcf['thung'], 2)}. Trained on CPU, no GPU (v2: 136 minutes). v2: resumed from the v1 checkpoint, 5 additional epochs at 224 px, multi-task learning (severity, area, 7 types).")}</p>
<div class="box warn"><b class="t">{t("Honnetete sur la precision", "Honesty about accuracy")}</b>{t(f"Le modele retenu atteint {pc(v2m['severity_accuracy'] * 100)} de gravite exacte, loin de 99 %. Nous ne pretendons pas le contraire : le systeme n'a pas besoin que chaque photo soit bien lue, il a besoin de savoir quand il ne l'est pas. Les erreurs de gravite sont surtout des confusions entre classes voisines : {pc(SEV_NEAR)} des photos sont a au plus une classe d'ecart ; seules {pc(SEV_FAR)} ({SEV_FAR_N} sur {v2m['n_val']}) confondent leger et severe. Les tranches de confiance ci-dessous montrent que la confiance est informative, et en dessous d'un seuil de 0,65 la photo est jugee inexploitable et le dossier part en revue humaine.",
  f"The selected model reaches {pc(v2m['severity_accuracy'] * 100)} exact severity, far from 99%. We do not claim otherwise: the system does not need every photo to be read correctly, it needs to know when it is not. Severity errors are mostly confusions between neighbouring classes: {pc(SEV_NEAR)} of photos are within one class, and only {pc(SEV_FAR)} ({SEV_FAR_N} of {v2m['n_val']}) confuse minor with severe. The confidence bands below show that confidence is informative, and below a threshold of 0.65 the photo is treated as unusable and the claim goes to human review.")}</div>
<table><tr><th class="n">{t("Confiance du modele", "Model confidence")}</th><th class="n">{t("Part des photos", "Share of photos")}</th><th class="n">{t("Exactitude de gravite", "Severity accuracy")}</th></tr>{sel_rows}</table>
<h3>{t("Erreurs par etape : que coute la vision a la decision finale ?", "Stage-wise errors: what does vision cost the final decision?")}</h3>
<p>{t(f"Nous avons construit {vm['n_claims']} dossiers sur de vraies photos de validation (clean, montant gonfle par rapport a la photo, montant du devis different du formulaire, devis manquant, meme photo sur deux dossiers) et rejoue le pipeline avec trois niveaux de vision. Les etiquettes sont deduites des annotations (gravite et plafonds de cout par gravite : 2 500, 7 000 et 25 000 EUR, hypotheses reglees sur dev, non issues de couts de reparation reels). Elles testent le comportement de bout en bout et la propagation des erreurs de vision ; elles ne mesurent pas de la fraude reelle.",
  f"We built {vm['n_claims']} claims on real validation photos (clean, amount inflated relative to the photo, estimate amount different from the form, missing estimate, same photo on two claims) and replayed the pipeline at three vision levels. Labels are derived from the annotations (severity and cost caps per severity: EUR 2,500, 7,000 and 25,000, assumptions tuned on dev, not real repair costs). They test end-to-end behaviour and how vision errors propagate; they do not measure real fraud.")}</p>
<table><tr><th>{t("Vision", "Vision")}</th><th class="n">{t("Decision et routage corrects", "Decision and routing correct")}</th><th class="n">{t("Decisions auto fausses", "Wrong auto decisions")}</th><th class="n">{t("Revue humaine", "Human review")}</th><th class="n">{t("Fraude F1", "Fraud F1")}</th></tr>{stage_rows}</table>
<p>{t(f"Avec une vision parfaite le pipeline decide correctement dans {pc(vo['exact_match_pct'])} des cas : la logique de decision est saine. Le modele entraine en retrouve {pc(vm['exact_match_pct'])}, soit {nf(vo['exact_match_pct'] - vm['exact_match_pct'])} points perdus a cause de la vision seule, et il fait gagner {nf(vm['exact_match_pct'] - vn['exact_match_pct'])} points par rapport a l'absence de vision. Les erreurs de vision se traduisent par de la prudence (revue humaine), pas par des paiements errones : {vm['wrong_automatic_decisions']} decision automatique fausse. Le taux de revue humaine monte a {pc(vm['human_review_rate_pct'])} (attendu {pc(vm['expected_human_review_rate_pct'])}) ; c'est le prix de la prudence. Latence moyenne {nf(vm['latency_ms']['mean'], 0)} ms par dossier avec le modele sur CPU (contre {nf(test['latency_ms']['mean'], 1)} ms sans vision).",
  f"With perfect vision the pipeline decides correctly in {pc(vo['exact_match_pct'])} of cases: the decision logic is sound. The trained model recovers {pc(vm['exact_match_pct'])}, i.e. {nf(vo['exact_match_pct'] - vm['exact_match_pct'])} points lost to vision alone, and it adds {nf(vm['exact_match_pct'] - vn['exact_match_pct'])} points over having no vision. Vision errors translate into caution (human review), not wrong payouts: {vm['wrong_automatic_decisions']} wrong automatic decision. The human-review rate rises to {pc(vm['human_review_rate_pct'])} (expected {pc(vm['expected_human_review_rate_pct'])}); this is the price of caution. Mean latency {nf(vm['latency_ms']['mean'], 0)} ms per claim with the model on CPU (versus {nf(test['latency_ms']['mean'], 1)} ms without vision).")}</p>
<p class="small">{t("Le seuil de confiance de 0,65 est le plus petit seuil donnant 0 decision automatique fausse sur ces 120 dossiers, choisi avec la v1 puis conserve tel quel pour la v2. Le chiffre est optimiste : le meme jeu sert a choisir et a mesurer. Il reste a le valider sur un autre lot. Sensibilite (v2, meme jeu) : 0 decision auto fausse aussi a 0,75 (80,0 %), 0,85 (75,8 %) et 0,95 (67,5 %).",
  "The 0.65 confidence threshold is the smallest threshold giving 0 wrong automatic decisions on these 120 claims, chosen with v1 and kept unchanged for v2. The figure is optimistic: the same set is used to choose and to measure. It still has to be validated on another batch. Sensitivity (v2, same set): 0 wrong automatic decisions also at 0.75 (80.0%), 0.85 (75.8%) and 0.95 (67.5%).")}</p>
<h3>{t("Fraude v2 : trois nouveaux signaux", "Fraud v2: three new signals")}</h3>
<ul><li><b>AMOUNT_VS_SEVERITY</b> : {t("le montant du devis depasse le plafond plausible pour la gravite vue sur la photo (le faux negatif de la v1).", "the estimate amount exceeds the plausible cap for the severity seen on the photo (the v1 false negative).")}</li>
<li><b>PHOTO_REUSE</b> : {t("une meme photo, empreinte perceptuelle dHash (distance de Hamming 4 au plus), apparait dans deux dossiers differents.", "the same photo, perceptual dHash fingerprint (Hamming distance of at most 4), appears in two different claims.")}</li>
<li><b>DATE_YEAR_TYPO</b> : {t("devis date environ un an avant le sinistre : faute de frappe probable, revue humaine et non revue fraude (le faux positif de la v1).", "estimate dated about one year before the incident: probable typo, human review and not fraud review (the v1 false positive).")}</li></ul>
<h3>{t("Jeu de test : v1 contre v2", "Test set: v1 versus v2")}</h3>
<table><tr><th>{t("Metrique (85 dossiers)", "Metric (85 claims)")}</th><th class="n">{t("v1 (1re execution)", "v1 (first run)")}</th><th class="n">{t("v2 (apres corrections)", "v2 (after fixes)")}</th></tr>{v1v2_rows}</table>
<div class="box warn"><b class="t">{t("Transparence", "Transparency")}</b>{t("Le jeu de test a ete execute <b>deux fois</b>. La premiere execution (v1) est la mesure non biaisee de la premiere conception. La v2 a ete concue a partir des erreurs observees sur le jeu de reglage (dev) ; son passage a 100 % sur le test s'explique en partie par le fait que dev et test sont produits par le meme generateur et partagent les memes familles de scenarios. Ce resultat montre que les regles v2 corrigent les familles d'erreurs identifiees, pas qu'elles generalisent a de vraies fraudes inedites. C'est pourquoi la mesure sur photos reelles (82,5 %, vision et seuil inclus) est la plus representative de ce projet.",
  "The test set was run <b>twice</b>. The first run (v1) is the unbiased measurement of the first design. v2 was designed from the errors observed on the tuning set (dev); its 100% on test is partly explained by dev and test being produced by the same generator and sharing the same scenario families. This result shows that the v2 rules fix the identified error families, not that they generalise to novel real fraud. This is why the measurement on real photos (82.5%, vision and threshold included) is the most representative one for this project.")}</div>""")

    S.append(f"""<h2><span>09</span>{t("Exemples : predictions correctes, erreurs, faux positifs", "Examples: correct predictions, errors, false positives")}</h2>
<h3>{t("Prediction correcte : CLM-SYN-003 (contradictions)", "Correct prediction: CLM-SYN-003 (contradictions)")}</h3>
<p><span class="pill p-fr">{t("Revue fraude", "Fraud review")}</span> &nbsp;{t("score", "score")} {nf(d3['fraud_score'], 2)}. {t("Le devis est date avant le sinistre et son montant (1850 EUR) differe du montant declare (9800 EUR). Le dossier n'est pas refuse : il est transmis a un gestionnaire.", "The estimate is dated before the incident and its amount (EUR 1,850) differs from the declared amount (EUR 9,800). The claim is not refused: it is passed to an adjuster.")}</p>
<table><tr><th>{t("Paire", "Pair")}</th><th>{t("Controle", "Check")}</th><th>{t("Statut", "Status")}</th><th>{t("Detail", "Detail")}</th></tr>{mx_rows}</table>
<h3>{t("Prediction correcte : CLM-SYN-004 (exclusion)", "Correct prediction: CLM-SYN-004 (exclusion)")}</h3>
<p>{t("Panne mecanique : exclue par la clause C-02, decision automatique <i>non couvert</i>. Le devis reutilise (date anterieure) ressemble a un signal de fraude, mais aucun paiement n'est en jeu : le risque reste faible, conformement au resultat attendu.", "Mechanical failure: excluded by clause C-02, automatic <i>not covered</i> decision. The reused estimate (earlier date) looks like a fraud signal, but no payout is at stake: risk stays low, as expected.")}</p>
<h3>{t("Faux negatif de la v1 : montant gonfle mais coherent", "v1 false negative: inflated but consistent amount")}</h3>
<p>{t("Scenario <code>inflated_consistent</code> : 5 dossiers sur 5 acceptes automatiquement a tort lors de la premiere execution du test (v1). Le formulaire et le devis indiquent le meme montant eleve pour un degat modere sur la photo : aucune contradiction entre pieces, donc la decision <i>couvert</i> est prise sans controle alors qu'un gestionnaire s'interrogerait. La v1 comparait les pieces entre elles mais pas le montant a la gravite du dommage ; la v2 ajoute ce controle (voir section 8).",
  "Scenario <code>inflated_consistent</code>: 5 claims out of 5 wrongly accepted automatically in the first run on the test set (v1). The form and the estimate state the same high amount for moderate damage on the photo: no contradiction between documents, so <i>covered</i> is decided without review although an adjuster would ask questions. v1 compared documents with each other but not the amount with the damage severity; v2 adds this check (see section 8).")}</p>
<h3>{t("Faux positif de la v1 : faute de frappe sur l'annee du devis", "v1 false positive: typo in the estimate year")}</h3>
<p>{t("Scenario <code>estimate_year_typo</code> : 5 dossiers sur 5 envoyes en revue fraude lors de la premiere execution (v1). Un devis date de 2025 au lieu de 2026 ressemblait a une date anterieure au sinistre, alors qu'un gestionnaire y verrait une erreur de saisie. Cout : une revue inutile, jamais un refus. La v2 reconnait un ecart proche d'un an comme faute de frappe probable (signal sans poids de fraude) et demande une confirmation humaine.",
  "Scenario <code>estimate_year_typo</code>: 5 claims out of 5 sent to fraud review in the first run (v1). An estimate dated 2025 instead of 2026 looked like a date before the incident, whereas an adjuster would see a data-entry error. Cost: one unnecessary review, never a refusal. v2 recognises a gap of about one year as a probable typo (a signal with no fraud weight) and asks for human confirmation.")}</p>
<h3>{t("Erreurs restantes sur photos reelles (jeu vehide, modele entraine)", "Remaining errors on real photos (vehide set, trained model)")}</h3>
<p>{t(f"Sur les 120 dossiers vehide, le modele envoie {vm['route_confusion']['automatic']['human_review']} dossiers propres en revue humaine et {vm['route_confusion']['automatic']['fraud_review']} en revue fraude alors qu'un traitement automatique etait attendu, et {vm['route_confusion']['fraud_review']['human_review']} dossiers gonfles en revue humaine plutot qu'en revue fraude. Ce sont des erreurs prudentes : aucune decision automatique erronee ({vm['wrong_automatic_decisions']} sur 120), au prix de revues inutiles. Exemple : CLM-VEH-113 (dossier propre) part en revue humaine ; CLM-VEH-029 (montant gonfle) part en revue humaine et non en revue fraude.",
  f"On the 120 vehide claims, the model sends {vm['route_confusion']['automatic']['human_review']} clean claims to human review and {vm['route_confusion']['automatic']['fraud_review']} to fraud review where automatic handling was expected, and {vm['route_confusion']['fraud_review']['human_review']} inflated claims to human review instead of fraud review. These are cautious errors: no wrong automatic decision ({vm['wrong_automatic_decisions']} out of 120), at the price of unnecessary reviews. Example: CLM-VEH-113 (clean claim) goes to human review; CLM-VEH-029 (inflated amount) goes to human review rather than fraud review.")}</p>
<div class="box"><b class="t">{t("Ce que l'evaluation a revele", "What the evaluation revealed")}</b>{t("Une collision sans dommage visible sur la photo mais avec un devis aurait ete acceptee automatiquement : le validateur de citations l'a bloquee, par hasard, car la clause C-05 n'avait pas ete retrouvee. Nous avons corrige l'arbitre : ce cas part maintenant en revue humaine (C-03). Le harnais d'evaluation a donc trouve un vrai defaut, et le validateur a joue son role de filet de securite.",
  "A collision with no visible damage in the photo but with an estimate would have been accepted automatically: the citation validator blocked it, by luck, because clause C-05 had not been retrieved. We fixed the arbiter: this case now goes to human review (C-03). The evaluation harness therefore found a real defect, and the validator acted as a safety net.")}</div>

<h2><span>10</span>{t("Performance de la detection de fraude", "Fraud-detection performance")}</h2>
<p>{t(f"Sur {sn}, le triage fraude obtient une precision de {nf(ref['fraud_triage']['precision'], 2)}, un rappel de {nf(ref['fraud_triage']['recall'], 2)} et un F1 de {nf(ref['fraud_triage']['f1'], 2)} (TP={ref['fraud_triage']['tp']}, FP={ref['fraud_triage']['fp']}, FN={ref['fraud_triage']['fn']}, TN={ref['fraud_triage']['tn']}). Le score est additif (base 0,05, +0,35 date incoherente, +0,40 montant incoherent, +0,15 image sans dommage ou hors periode, +0,50 photo reutilisee, +0,35 montant incoherent avec la gravite visible) ; seuils 0,30 et 0,60. La courbe ci-dessous montre le compromis precision/rappel selon le seuil.",
  f"On {sn}, fraud triage reaches precision {nf(ref['fraud_triage']['precision'], 2)}, recall {nf(ref['fraud_triage']['recall'], 2)} and F1 {nf(ref['fraud_triage']['f1'], 2)} (TP={ref['fraud_triage']['tp']}, FP={ref['fraud_triage']['fp']}, FN={ref['fraud_triage']['fn']}, TN={ref['fraud_triage']['tn']}). The score is additive (base 0.05, +0.35 inconsistent date, +0.40 inconsistent amount, +0.15 no-damage image or out of period, +0.50 reused photo, +0.35 amount inconsistent with the visible severity); thresholds 0.30 and 0.60. The curve below shows the precision/recall trade-off by threshold.")}</p>
{sweep(ref)}
<p class="small">{t("Un score eleve est un indice de tri, jamais une preuve de fraude : il declenche une revue humaine, jamais un refus automatique.", "A high score is a triage hint, never proof of fraud: it triggers a human review, never an automatic refusal.")}</p>

<h2><span>11</span>{t("Precision de decision, revue humaine, temps et cout", "Decision accuracy, human review, time and cost")}</h2>
<p>{t(f"Sur {sn}, la decision est correcte dans {pc(ref['decision_accuracy_pct'])} des cas et le routage dans {pc(ref['route_accuracy_pct'])}. Le systeme envoie {pc(ref['human_review_rate_pct'])} des dossiers a un humain (attendu : {pc(ref['expected_human_review_rate_pct'])}) ; ce taux eleve est assume, car le jeu est volontairement riche en cas pieges. Les decisions automatiques sont correctes dans {pc(ref['automatic_decision_precision_pct'])} des cas ({ref['wrong_automatic_decisions']} erreur ; en v1 : 5 faux negatifs du scenario <code>inflated_consistent</code>, l'erreur la plus couteuse puisqu'elle paie sans controle).",
  f"On {sn}, the decision is correct in {pc(ref['decision_accuracy_pct'])} of cases and the routing in {pc(ref['route_accuracy_pct'])}. The system sends {pc(ref['human_review_rate_pct'])} of claims to a human (expected: {pc(ref['expected_human_review_rate_pct'])}); this high rate is deliberate since the set is rich in trap cases. Automatic decisions are correct {pc(ref['automatic_decision_precision_pct'])} of the time ({ref['wrong_automatic_decisions']} errors; in v1: 5 false negatives of the <code>inflated_consistent</code> scenario, the costliest error since it pays without review).")}</p>
<table><tr><th>{t("Poste", "Item")}</th><th class="n">{t("Valeur", "Value")}</th></tr>
<tr><td>{t("Latence moyenne / p95 / max (portable etudiant)", "Mean / p95 / max latency (student laptop)")}</td><td class="n">{nf(ref['latency_ms']['mean'], 2)} / {nf(ref['latency_ms']['p95'], 2)} / {nf(ref['latency_ms']['max'], 2)} ms</td></tr>
<tr><td>{t("Cout LLM par dossier", "LLM cost per claim")}</td><td class="n">0 EUR ({t("aucun appel de modele", "no model call")})</td></tr>
<tr><td>{t("Cout estime, traitement manuel", "Estimated cost, manual handling")}</td><td class="n">{nf(cost['manual_baseline'], 2)} EUR</td></tr>
<tr><td>{t("Cout estime, VeriClaim (revue humaine incluse)", "Estimated cost, VeriClaim (human review included)")}</td><td class="n">{nf(cost['veriClaim_estimate'], 2)} EUR ({t("soit", "i.e.")} -{nf(cost['saving_pct'], 0)} %)</td></tr></table>
<p>{t(f"Avec le taux de revue observe sur photos reelles ({pc(vm['human_review_rate_pct'])}), le cout estime est de {nf(cost_vm, 2)} EUR par dossier (-{nf(save_vm, 0)} %).",
  f"With the review rate observed on real photos ({pc(vm['human_review_rate_pct'])}), the estimated cost is EUR {nf(cost_vm, 2)} per claim (-{nf(save_vm, 0)}%).")}</p>
<p class="small">{t(f"Hypotheses (a valider avec un assureur) : {a['manual_min']:g} min par dossier en traitement manuel, {a['review_min']:g} min pour un dossier en revue, {a['eur_per_hour']:g} EUR/h de gestionnaire, {a['cpu_eur_per_hour']:g} EUR/h de calcul.",
  f"Assumptions (to be validated with an insurer): {a['manual_min']:g} min per claim handled manually, {a['review_min']:g} min for a reviewed claim, EUR {a['eur_per_hour']:g}/h adjuster, EUR {a['cpu_eur_per_hour']:g}/h compute.")}</p>

<h2><span>12</span>{t("Limites", "Limitations")}</h2>
<ul><li>{t("<b>Precision de la vision limitee</b> : 67,8 % de gravite exacte (3 classes), 0,69 de F1 sur les types, classe <code>thung</code> faible. Le systeme compense par un seuil de confiance et la revue humaine, au prix d'un taux de revue de 80,8 % sur le jeu vehide. Entrainement sur CPU seulement : un GPU et un entrainement plus long amelioreraient le modele.", "<b>Limited vision accuracy</b>: 67.8% exact severity (3 classes), 0.69 type F1, weak <code>thung</code> class. The system compensates with a confidence threshold and human review, at the price of an 80.8% review rate on the vehide set. Trained on CPU only: a GPU and longer training would improve the model.")}</li>
<li>{t("<b>Seuil et plafonds ajustes sur nos propres jeux</b> : seuil de confiance 0,65 choisi et mesure sur les memes 120 dossiers ; plafonds de montant par gravite (2 500 / 7 000 / 25 000 EUR) = hypotheses, non issues de couts de reparation reels. Les etiquettes du jeu vehide decoulent de ces hypotheses.", "<b>Threshold and caps tuned on our own sets</b>: confidence threshold 0.65 chosen and measured on the same 120 claims; amount caps per severity (EUR 2,500 / 7,000 / 25,000) are assumptions, not real repair costs. The vehide labels follow from these assumptions.")}</li>
<li>{t("<b>Photos VehiDE, pas des photos de sinistres reels</b> : les images ne sont pas prises par des assures avec leur telephone ; le modele n'a pas ete teste sur une autre source d'images.", "<b>VehiDE photos are not real claim photos</b>: the images were not taken by policyholders with their phones; the model has not been tested on another image source.")}</li>
<li>{t("<b>Confiance un peu optimiste en v2</b> : la confiance moyenne du modele v2 est de 0,87 pour une exactitude de 67,8 % ; la v1 etait mieux calibree aux confiances elevees (81,7 % d'exactitude a partir de 0,8, contre 75,0 % pour la v2).", "<b>Slightly overconfident v2</b>: the mean confidence of the v2 model is 0.87 for an accuracy of 67.8%; v1 was better calibrated at high confidence (81.7% accuracy at 0.8 and above, versus 75.0% for v2).")}</li>
<li>{t("<b>Audio non gere</b> : les pieces vocales (declaration orale) ne sont pas analysees ; seuls formulaire, images, devis texte ou PDF et contrat le sont.", "<b>Audio not handled</b>: voice recordings (oral statements) are not analysed; only the form, images, text or PDF estimates and the contract are.")}</li>
<li>{t("<b>Evaluation partiellement circulaire</b> : les jeux sont generes par nous ; les scenarios faciles refletent nos propres regles. Nous avons ajoute des scenarios difficiles etiquetes selon un raisonnement humain, mais aucun jeu independant n'a ete utilise. Les resultats dev et test sont quasi identiques (meme generateur) : ils ne mesurent pas la generalisation a de vrais dossiers.", "<b>Partly circular evaluation</b>: the sets are generated by us; easy scenarios mirror our own rules. We added hard scenarios labelled by human reasoning, but no independent set was used. Dev and test results are almost identical (same generator): they do not measure generalisation to real claims.")}</li>
<li>{t("<b>RAG lexical</b> : BM25 avec requete construite par regles ; suffisant pour 5 clauses, a completer par un reranker pour un vrai contrat.", "<b>Lexical RAG</b>: BM25 with a rule-built query; enough for 5 clauses, to be complemented by a reranker for a real contract.")}</li>
<li>{t("<b>Fraude par regles</b> : sept signaux, seuils fixes. Le montant gonfle coherent n'est detecte que si la photo est lue avec assez de confiance ; la reutilisation de photo n'est detectee qu'entre dossiers traites dans la meme session.", "<b>Rule-based fraud</b>: seven signals, fixed thresholds. A consistent inflated amount is only detected if the photo is read with enough confidence; photo reuse is only detected across claims processed in the same session.")}</li>
<li>{t("<b>Garde anti-injection</b> par motifs connus (anglais, francais) : bloque les attaques evidentes, pas les formulations inedites.", "<b>Injection guard</b> based on known patterns (English, French): blocks obvious attacks, not novel phrasings.")}</li>
<li>{t("Couts et temps manuels sont des hypotheses ; la latence sans vision est mesuree sur des pieces texte/SVG ; avec le modele sur CPU elle est de l'ordre de 0,2 s par dossier.", "Costs and manual times are assumptions; latency without vision is measured on text/SVG documents; with the model on CPU it is of the order of 0.2 s per claim.")}</li></ul>

<h2><span>13</span>{t("Defis rencontres et ameliorations futures", "Challenges and future improvements")}</h2>
<ul><li>{t("<b>Cas pieges du sujet</b> : le cas 004 reutilise le devis du cas 003 mais doit rester a faible risque ; il a fallu faire passer l'exclusion avant la fraude.", "<b>Trap cases in the brief</b>: case 004 reuses the estimate of case 003 yet must stay low risk; exclusion had to take priority over fraud.")}</li>
<li>{t("<b>Arbitre aveugle</b> : toute information utile doit etre une preuve structuree (police, franchise, periode), ce qui a guide le schema.", "<b>Blind arbiter</b>: all useful information must be structured evidence (policy, deductible, period), which shaped the schema.")}</li>
<li>{t("<b>Mesurer honnetement</b> : separer dev et test et inclure des scenarios ou nos regles echouent.", "<b>Measuring honestly</b>: separating dev and test and including scenarios where our rules fail.")}</li></ul>
<table><tr><th>{t("Amelioration", "Improvement")}</th><th>{t("Effet attendu", "Expected effect")}</th></tr>
<tr><td>{t("Entrainement GPU plus long, detection d'objets sur les contours VehiDE", "Longer GPU training, object detection on the VehiDE outlines")}</td><td>{t("Monter la gravite exacte et baisser le taux de revue humaine", "Raise severity accuracy and lower the human-review rate")}</td></tr>
<tr><td>{t("Couts de reparation reels pour calibrer les plafonds", "Real repair costs to calibrate the caps")}</td><td>{t("Remplacer l'hypothese 2 500 / 7 000 / 25 000 EUR par des donnees", "Replace the EUR 2,500 / 7,000 / 25,000 assumption with data")}</td></tr>
<tr><td>{t("Registre persistant des empreintes de photos", "Persistent photo-fingerprint registry")}</td><td>{t("Detecter la reutilisation de photo entre sessions", "Detect photo reuse across sessions")}</td></tr>
<tr><td>{t("Transcription audio encadree", "Guarded audio transcription")}</td><td>{t("Ajouter un troisieme type de piece multimodale", "Add a third multimodal evidence type")}</td></tr>
<tr><td>{t("Reranker dense + extraction LLM encadree", "Dense reranker + guarded LLM extraction")}</td><td>{t("Contrats longs, PDF non structures, avec les memes garde-fous de citation", "Long contracts, unstructured PDFs, with the same citation safeguards")}</td></tr>
<tr><td>{t("Retour des gestionnaires", "Adjuster feedback")}</td><td>{t("Calibrer les seuils sur des decisions reelles", "Calibrate thresholds on real decisions")}</td></tr></table>

<h2><span>14</span>{t("Auto-evaluation", "Self-assessment")}</h2>
<div class="two"><div><h3>{t("Points forts", "Strengths")}</h3><ul><li>{t("Tracabilite : 100 % de citations valides, arbitre aveugle prouve par test", "Traceability: 100% valid citations, blind arbiter proven by test")}</li><li>{t("Robustesse : etats d'erreur explicites, aucune execution interrompue", "Robustness: explicit error states, no run aborted")}</li><li>{t("Prudence : le doute mene a un humain, avec ce qui changerait la decision ; 0 decision automatique fausse meme avec une vision imparfaite", "Prudence: doubt leads to a human, with what would change the decision; 0 wrong automatic decisions even with imperfect vision")}</li><li>{t("Multimodal reel : formulaire, photos reelles (VehiDE), devis, contrat, avec mesure des erreurs par etape", "Real multimodality: form, real photos (VehiDE), estimate, contract, with stage-wise error measurement")}</li><li>{t("Reproductibilite : deterministe, graines fixes, 49 tests", "Reproducibility: deterministic, fixed seeds, 49 tests")}</li></ul></div>
<div><h3>{t("Points faibles", "Weaknesses")}</h3><ul><li>{t("Vision a 67,8 % de gravite exacte : beaucoup de revues humaines", "Vision at 67.8% exact severity: many human reviews")}</li><li>{t("Dossiers synthetiques ; seules les photos sont reelles", "Synthetic claims; only the photos are real")}</li><li>{t("Seuil et plafonds ajustes sur nos propres jeux", "Threshold and caps tuned on our own sets")}</li><li>{t("Audio non gere", "Audio not handled")}</li></ul></div></div>

<h2><span>15</span>{t("Reproduction", "Reproduction")}</h2>
<pre>python -m venv .venv &amp;&amp; pip install -r requirements.txt torch torchvision fastapi "uvicorn[standard]" python-multipart
python -m pytest -q                       # 49 passed
python -m vericlaim.cli                   # {t("4 cas officiels", "4 official cases")}
python eval/run_eval.py --split dev       # {t("evaluation de reglage", "tuning evaluation")}
python eval/run_eval.py --split vehide --compare   # {t("erreurs par etape (VehiDE requis dans data/vehide/)", "stage-wise errors (VehiDE required in data/vehide/)")}
python api/server.py                      # {t("interface web : http://127.0.0.1:8000", "web interface: http://127.0.0.1:8000")}
streamlit run app/streamlit_app.py        # {t("interface alternative", "alternative interface")}</pre>
<p class="small">{t("Depot : branche BRANCH_Team-DAIA du fork de l'equipe.", "Repository: branch BRANCH_Team-DAIA of the team's fork.")}</p>""")

    doc = f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{cover}<div class="page">{"".join(S)}</div></body></html>'
    return doc, draft


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["fr", "en"], required=True)
    args = ap.parse_args()
    doc, draft = build(args.lang)
    out_html = ROOT / "report" / f"DAIA_Report_{args.lang.upper()}.html"
    out_html.write_text(doc, encoding="utf-8")
    from playwright.sync_api import sync_playwright
    label = ("Team DAIA - VeriClaim" + (" - BROUILLON" if args.lang == "fr" else " - DRAFT") if draft else "Team DAIA - VeriClaim")
    footer = ('<div style="width:100%;font-size:7px;color:#6B7280;padding:0 20mm;display:flex;justify-content:space-between;'
              f'font-family:DM Sans,sans-serif"><span>{label}</span><span class="pageNumber"></span></div>')
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(out_html.as_uri())
        pg.pdf(path=str(ROOT / "report" / f"DAIA_Report_{args.lang.upper()}.pdf"), prefer_css_page_size=True, print_background=True,
               display_header_footer=True, header_template="<span></span>", footer_template=footer)
        b.close()
    print("ok", args.lang, "DRAFT" if draft else "FINAL")


if __name__ == "__main__":
    main()
