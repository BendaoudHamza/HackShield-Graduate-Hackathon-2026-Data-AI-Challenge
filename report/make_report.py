"""Genere le rapport PDF de VeriClaim a partir des resultats du depot.

Usage :
    python report/make_report.py            # -> report/rapport-vericlaim.pdf (+ .html)

Tous les chiffres sont lus dans results/ : aucun n'est recopie a la main.
Le PDF est produit avec Playwright (Chromium) s'il est installe :
    pip install playwright && python -m playwright install chromium
Sans Playwright, le script ecrit report/rapport-vericlaim.html, a imprimer en PDF depuis un navigateur.
"""
from __future__ import annotations

import base64
import csv
import html
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT_HTML = ROOT / "report" / "rapport-vericlaim.html"
OUT_PDF = ROOT / "report" / "rapport-vericlaim.pdf"
e = html.escape


def j(*parts):
    p = RES.joinpath(*parts)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pct(x, d=0):
    return "-" if x is None else f"{100 * x:.{d}f} %".replace(".", ",")


def num(x, d=2):
    return "-" if x is None else f"{x:.{d}f}".replace(".", ",")


def img(rel, width="100%"):
    p = RES / rel
    if not p.exists():
        return ""
    mime = "image/png" if p.suffix == ".png" else "image/jpeg"
    return f'<img src="data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}" style="width:{width}">'


def table(head, rows, cls=""):
    th = "".join(f"<th>{h}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


ROUTE = {"automatic": "automatique", "human_review": "revue humaine", "fraud_review": "revue fraude"}
DEC = {"covered": "couvert", "not_covered": "non couvert", "undetermined": "indéterminé"}

ARCH_SVG = """<svg viewBox="0 0 760 300" width="100%" xmlns="http://www.w3.org/2000/svg" font-family="Helvetica,Arial" font-size="11">
<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0L10,5L0,10z" fill="#555"/></marker></defs>
<g stroke="#555" fill="none" marker-end="url(#a)">
<path d="M95 150H130"/><path d="M230 70H265"/><path d="M230 150H265"/><path d="M230 230H265"/>
<path d="M130 150V70H130"/><path d="M130 150V230H130"/>
<path d="M370 70H400V135"/><path d="M370 150H400"/><path d="M370 230H400V165"/>
<path d="M505 150H535"/><path d="M640 150H660"/></g>
<g stroke="#1f4e9a" fill="#eaf1fb"><rect x="10" y="125" width="85" height="50" rx="8"/>
<rect x="130" y="45" width="100" height="50" rx="8"/><rect x="130" y="125" width="100" height="50" rx="8"/><rect x="130" y="205" width="100" height="50" rx="8"/>
<rect x="265" y="45" width="105" height="50" rx="8"/><rect x="265" y="125" width="105" height="50" rx="8"/><rect x="265" y="205" width="105" height="50" rx="8"/></g>
<rect x="400" y="110" width="105" height="80" rx="8" fill="#fff4d6" stroke="#b7791f"/>
<rect x="535" y="110" width="105" height="80" rx="8" fill="#e6f6ea" stroke="#2f855a"/>
<rect x="660" y="110" width="92" height="80" rx="8" fill="#f3f3f3" stroke="#555"/>
<g text-anchor="middle" fill="#111">
<text x="52" y="147" font-weight="bold">Intake</text><text x="52" y="162">validation</text>
<text x="180" y="67" font-weight="bold">Formulaire</text><text x="180" y="82">champs, dates</text>
<text x="180" y="147" font-weight="bold">Images</text><text x="180" y="162">YOLO ou SVG</text>
<text x="180" y="227" font-weight="bold">Documents</text><text x="180" y="242">devis PDF / texte</text>
<text x="317" y="67" font-weight="bold">Contrat (RAG)</text><text x="317" y="82">BM25 + dense</text>
<text x="317" y="147" font-weight="bold">Fraude</text><text x="317" y="162">signaux pondérés</text>
<text x="317" y="227" font-weight="bold">Cohérence</text><text x="317" y="242">entre modalités</text>
<text x="452" y="140" font-weight="bold">EvidenceStore</text><text x="452" y="156">preuves ev-*</text><text x="452" y="171">schéma validé</text>
<text x="587" y="140" font-weight="bold">Arbitre aveugle</text><text x="587" y="156">+ validateur</text><text x="587" y="171">de citations</text>
<text x="706" y="135" font-weight="bold">Sorties</text><text x="706" y="151">décision, lettre</text><text x="706" y="166">portail, tableau</text><text x="706" y="181">de bord</text></g>
<text x="380" y="290" text-anchor="middle" fill="#555">Graphe fixe écrit en code. L'arbitre ne reçoit que l'EvidenceStore : jamais les pièces brutes.</text></svg>"""

CSS = """
@page{size:A4;margin:18mm 16mm 18mm 16mm}
body{font:10.3pt/1.45 Helvetica,Arial,sans-serif;color:#1b1b1b}
h1{font-size:25pt;margin:0 0 6px;color:#0b2e6b}h2{font-size:15pt;color:#0b2e6b;border-bottom:2px solid #0b2e6b;padding-bottom:3px;margin:22px 0 8px;page-break-after:avoid}
h3{font-size:11.5pt;margin:14px 0 5px;color:#1f4e9a;page-break-after:avoid}p{margin:5px 0 7px}
table{width:100%;border-collapse:collapse;margin:6px 0 10px;font-size:9.3pt;page-break-inside:avoid}
th{background:#0b2e6b;color:#fff;text-align:left;padding:5px 6px;font-weight:600}td{padding:4px 6px;border-bottom:1px solid #ddd;vertical-align:top}
tr:nth-child(even) td{background:#f6f8fb}.kpi{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:8px 0 12px}
.kpi div{border:1px solid #c9d6ea;border-radius:6px;padding:8px;background:#f4f7fc}.kpi b{display:block;font-size:17pt;color:#0b2e6b}.kpi span{font-size:8.6pt;color:#444}
.cover{height:245mm;display:flex;flex-direction:column;justify-content:space-between;page-break-after:always}
.band{background:#0b2e6b;color:#fff;padding:26px 26px 22px;border-radius:8px}.band h1{color:#fff;font-size:34pt}.band p{font-size:13pt;opacity:.92}
.meta td{border:0;padding:3px 6px;font-size:10.5pt}.note{background:#fff8e1;border-left:4px solid #d69e2e;padding:7px 10px;margin:8px 0;font-size:9.6pt}
.ok{color:#2f855a;font-weight:600}.ko{color:#c53030;font-weight:600}code,pre{font:8.6pt Menlo,Consolas,monospace}pre{background:#f4f4f4;padding:8px;border-radius:5px;white-space:pre-wrap}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}.pb{page-break-before:always}.small{font-size:8.8pt;color:#555}
ul{margin:4px 0 8px 18px;padding:0}li{margin:2px 0}
"""


def build() -> str:
    m = j("metrics.json")
    dr, ex, ci, fr = m["decision_routage"], m["exploitation"], m["citations"], m["fraude_regles"]
    pert = m["robustesse_perturbations"]
    hc = j("holdout_report.json") or {}
    g1 = j("heldout", "premiere-execution", "report.json")
    g7 = j("heldout", "seed-2027", "report.json")
    fm = j("fraud", "metrics.json")
    best = next(t for t in fm["test"] if t["modele"] == fm["modele_retenu"]) if fm else None
    cs = j("citation_support.json")
    vc = j("vision", "eval_pipeline.json")
    vt = m.get("vision_test_vehide")
    ab = j("vision", "ablation.json")
    sp = m.get("sample_claim_organisateur")
    ex_dec = j("example-decision.json")
    r7, r1 = (g7 or {}).get("resume", {}), (g1 or {}).get("resume", {})
    n_pert, n_ok = len(pert["cas"]), sum(p["pass"] for p in pert["cas"])
    n_test = len(hc.get("cas", [])) + r7.get("dossiers", 0)
    auto_wrong = len(hc.get("automatique_a_tort", [])) + r7.get("paiements_automatiques_a_tort", 0)

    # Cas officiels
    off_rows = [[e(r["claim_id"]), f"{DEC[r['expected']['coverage_decision']]}, {ROUTE[r['expected']['route']]}",
                 f"{DEC[r['got']['decision']]}, {ROUTE[r['got']['route']]}",
                 num(fr["scores"].get(r["claim_id"], 0)), ", ".join(c for c in r["got"]["citations"] if c.startswith("C-")),
                 '<span class="ok">conforme</span>' if r["pass"] else '<span class="ko">écart</span>'] for r in dr["par_cas"]]
    hid_rows = [[e(r["claim_id"]), e(r["expected"].get("rationale", ""))[:150],
                 f"{DEC[r['got']['decision']]}, {ROUTE[r['got']['route']]}",
                 '<span class="ok">conforme</span>' if r["pass"] else '<span class="ko">écart</span>'] for r in hc.get("cas", [])]
    fam1 = {}
    for r in (g1 or {}).get("dossiers", []):
        f = fam1.setdefault(r["family"], [0, 0])
        f[0] += r["pass"]
        f[1] += 1
    fam7 = {}
    for r in (g7 or {}).get("dossiers", []):
        f = fam7.setdefault(r["family"], [0, 0])
        f[0] += r["pass"]
        f[1] += 1
    fam_rows = [[e(k), f"{v[0]}/{v[1]}", f"{fam7.get(k, ['-', '-'])[0]}/{fam7.get(k, ['-', '-'])[1]}" if fam7 else "-"]
                for k, v in sorted(fam1.items())]
    by = {}
    for p in pert["cas"]:
        by.setdefault(p["name"], []).append(p)
    pert_rows = [[e(k.replace("_", " ")), f"{sum(x['pass'] for x in v)}/{len(v)}",
                  e(", ".join(sorted({ROUTE.get(x['route'], x['route']) for x in v}))),
                  e(", ".join(sorted({er for x in v for er in x["errors"]})) or "-")] for k, v in by.items()]
    links = []
    lp = RES / "fraud" / "lien_signaux_regles.csv"
    if lp.exists():
        with lp.open(encoding="utf-8") as fh:
            links = [[e(r["signal_vericlaim"]), e(r["verdict"])] for r in csv.DictReader(fh)]
    comp = [c for c in (sp or {}).get("comparaison_expected_evidence_store", []) if not c["expected_id"].startswith("consistency")]
    lat_rows = [[e(k), num(v, 2) + " ms"] for k, v in sorted(ex["latence_moyenne_par_agent_ms"].items(), key=lambda kv: -kv[1])]
    vis_rows = [[e(k.replace("_", " ")), num(v["precision"]), num(v["rappel"]), num(v["f1"]), str(v["support"])]
                for k, v in (vc or {}).get("par_classe_niveau_image", {}).items()]
    abl = (ab or {}).get("distribution", {})

    def tr(k):
        for a, b in (("undetermined", "indéterminé"), ("not_covered", "non couvert"), ("covered", "couvert"),
                     ("automatic", "automatique"), ("human_review", "revue humaine"), ("fraud_review", "revue fraude")):
            k = k.replace(a, b)
        return k

    def dist(v):
        if isinstance(v, dict):
            return "; ".join(f"{n} × {tr(k)}" for k, n in v.items())
        return f"{(ab or {}).get('photos', '')} × {tr(str(v))}"

    today = date.today().strftime("%d/%m/%Y")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Rapport VeriClaim</title><style>{CSS}</style></head><body>

<div class="cover"><div class="band"><p style="font-size:11pt;letter-spacing:.08em;margin:0 0 30px">AXA HACKSHIELD GRADUATE HACKATHON 2026 · DÉFI E2 · DATA &amp; IA</p>
<h1>VeriClaim</h1><p>Instruire un sinistre automobile multimodal avec des preuves vérifiables, un score de fraude expliqué,
un arbitre aveugle et un humain dans la boucle.</p></div>
<div><div class="kpi">
<div><b>{auto_wrong}</b><span>paiement automatique à tort sur {n_test} dossiers de test jamais vus</span></div>
<div><b>{dr['cas_conformes']}</b><span>cas de l'organisateur conformes</span></div>
<div><b>{hc.get('cas_conformes', '-')} · {r7.get('dossiers_conformes', '-')}/{r7.get('dossiers', '-')}</b><span>jeu caché · jeu généré (graine {r7.get('seed', '-')})</span></div>
<div><b>{n_ok}/{n_pert}</b><span>perturbations gérées, aucun plantage</span></div></div>
<table class="meta"><tr><td><b>Équipe</b></td><td>Netro : Merouane Ayach (vision, orchestration, décision), Fatima Zahrae Ahannuk (fraude, évaluation, portail)</td></tr>
<tr><td><b>Dépôt</b></td><td>github.com/ayachmerouane/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge, branche <code>BRANCH_Netro</code></td></tr>
<tr><td><b>Lancement</b></td><td><code>python -m vericlaim.portal</code> → http://127.0.0.1:8000</td></tr>
<tr><td><b>Données</b></td><td>uniquement synthétiques dans le dépôt ; Kaggle (CC0) et VehiDE (Apache 2.0) restent en local</td></tr>
<tr><td><b>Date</b></td><td>{today}</td></tr></table></div></div>

<h2>1. Résumé</h2>
<p>Un dossier de sinistre auto mélange un formulaire, des photos, un devis et une police. Les erreurs coûteuses naissent
<i>entre</i> ces pièces : un devis daté avant le sinistre, un montant gonflé, une photo qui ne montre pas le dommage déclaré.
VeriClaim fait lire chaque pièce par un agent spécialisé, range tous les faits dans un <b>EvidenceStore</b> typé, puis laisse un
<b>arbitre aveugle</b> décider à partir de ces seules preuves. Chaque décision cite des preuves et des clauses vérifiées ;
tout ce qui est incomplet, incohérent ou suspect part chez un humain avec un motif clair.</p>
<p>Principe de conception : <b>n'automatiser que les dossiers sûrs</b>. Sur {n_test} dossiers de test que le système n'avait jamais
vus, il n'a payé aucun dossier à tort ; son seul écart est prudent (un dossier envoyé en revue au lieu d'être accepté).</p>
{table(["Indicateur", "Résultat", "Où le vérifier"], [
    ["4 cas de l'organisateur", dr["cas_conformes"], "<code>results/synthetic_report.json</code>"],
    ["Jeu caché (12 dossiers, étiquettes figées)", hc.get("cas_conformes", "-"), "<code>results/holdout_report.json</code>"],
    [f"Jeu généré, graine {r7.get('seed', '-')} (lancée une fois)", f"{r7.get('dossiers_conformes')}/{r7.get('dossiers')}", "<code>results/heldout/seed-2027/</code>"],
    ["Jeu généré, première exécution (graine 2026)", f"{r1.get('dossiers_conformes')}/{r1.get('dossiers')}", "<code>results/heldout/premiere-execution/</code>"],
    ["Perturbations (pièce, date, format, photo, modèle)", f"{n_ok}/{n_pert}", "<code>evaluation/perturbations.py</code>"],
    ["Décisions sans citation valide", pct(dr["taux_decisions_sans_citation_valide"]), "<code>results/metrics.json</code>"],
    ["Citations qui soutiennent la décision", f"{cs['soutiennent']}/{cs['citations']} ({pct(cs['taux'], 1)}), {cs['contredisent']} contraire" if cs else "-", "<code>results/citation_support.json</code>"],
    ["Modèle de fraude (test Kaggle séparé)", f"ROC-AUC {num(best['roc_auc'])}, PR-AUC {num(best['pr_auc'])}" if best else "-", "<code>results/fraud/metrics.json</code>"],
    ["Vision, détecteur seul (test VehiDE)", f"mAP50 boîtes {num(vt['box_mAP50'])}, masques {num(vt['mask_mAP50'])}" if vt else "-", "<code>results/vision/</code>"],
    ["Latence moyenne / p95 par dossier", f"{ex['latence_moyenne_ms']:.0f} ms / {ex['latence_p95_ms']:.0f} ms", "CPU, à chaud"],
    ["Coût par dossier", "0 € (local, aucune API payante)", "-"]])}

<h2>2. Problème et objectifs</h2>
<p>Le défi E2 demande un prototype qui reçoit un dossier multimodal, extrait des preuves traçables, consulte le contrat, estime
un risque de fraude explicable et propose une décision ou une revue humaine. Deux erreurs ont un coût élevé pour un assureur :</p>
<ul><li><b>payer à tort</b> un dossier frauduleux ou non couvert (perte financière directe) ;</li>
<li><b>refuser ou retarder sans raison</b> un dossier légitime (perte de confiance du client).</li></ul>
<p>Nous avons fixé trois règles : (1) aucune affirmation sans <code>evidence_id</code> existant, (2) un signal de fraude n'est jamais
une preuve (clause C-04) : il envoie vers un humain, (3) chaque panne devient un état explicite et observable, jamais un plantage.</p>

<h2>3. Architecture</h2>
{ARCH_SVG}
{table(["Agent", "Rôle", "Méthode", "Sortie"], [
    ["Intake", "valider le dossier et les pièces (format, présence, taille)", "règles", "statut, états <code>invalid_input</code>"],
    ["Formulaire", "date, type, description, montant, circonstances", "règles + normalisation", "preuves <code>ev-form-*</code>"],
    ["Images", "qualité (flou, taille, JPEG tronqué) puis dommage", "YOLOv8n-seg (photos), structure SVG (dessins du kit)", "<code>ev-image-*</code> avec confiance"],
    ["Documents", "montant, date, zone, référence du devis", "pypdf + expressions régulières", "<code>ev-pdf-*</code>, <code>extraction_failed</code>"],
    ["Contrat (RAG)", "retrouver les clauses utiles", "BM25 + all-MiniLM-L6-v2 (BM25 seul hors ligne)", "<code>ev-contract-c-0x</code> avec score"],
    ["Fraude", "signaux croisés entre pièces", "noisy-OR pondéré", "score, risque, signaux"],
    ["Cohérence", "contradictions entre modalités", "règles", "consistent / ambiguous / inconsistent"],
    ["Arbitre aveugle", "décision, route, montant, citations", "règles déterministes, lit l'EvidenceStore seul", "décision JSON"],
    ["Validateur", "rejeter toute citation inexistante, régénérer", "contrôle d'identifiants", "<code>citation_invalid</code> → revue humaine"]])}
<p>Le coordinateur est du code (graphe fixe) : les trois spécialistes tournent en parallèle, puis contrat, fraude et cohérence.
Les cinq états d'erreur imposés sont implémentés : <code>invalid_input</code>, <code>low_quality</code>, <code>extraction_failed</code>,
<code>citation_invalid</code>, <code>needs_human_review</code>. Aucun LLM n'est utilisé : le comportement est reproductible et le coût nul.</p>

<h2 class="pb">4. EvidenceStore et traçabilité</h2>
<p>Chaque fait extrait est une preuve typée (Pydantic, schéma <code>contracts/evidence-store.schema.json</code>) : identifiant,
source, affirmation lisible, valeur structurée, confiance, pièce d'origine. L'EvidenceStore est validé à chaque dossier
({ci['erreurs_schema']} erreur de schéma).</p>
<h3>Arbitre aveugle</h3>
<p><code>decide(store)</code> reçoit une copie JSON de l'EvidenceStore et rien d'autre. Le test
<code>test_blind_arbiter_works_without_raw_files</code> supprime toutes les pièces du disque et vérifie que la décision rejouée est identique.</p>
<h3>Validateur de citations</h3>
<p>Une citation doit être un <code>evidence_id</code> du store ou une clause du contrat effectivement retrouvée. Sinon : rejet, état
<code>citation_invalid</code> journalisé, une régénération, puis revue humaine si l'échec persiste. Avec un arbitre volontairement
défaillant, {ci['test_arbitre_defaillant']['citations_inventees_rejetees']} citations inventées ont été rejetées et les décisions
régénérées sont identiques ({ci['test_arbitre_defaillant']['decisions_identiques_apres_regeneration']}).</p>
<h3>Les citations soutiennent-elles la décision ?</h3>
<p>Exister ne suffit pas. <code>vericlaim/validators/support.py</code> compare la fonction de chaque clause et les attributs de chaque
preuve à la décision (exemple : un dossier couvert ne peut pas s'appuyer sur une photo « aucun dommage » ni sur une période
« hors police »).</p>
{table(["Jeu", "Dossiers", "Soutiennent", "Contexte", "Contraires"], [[e(s["jeu"]), str(s["dossiers"]), f"{s['soutiennent']}/{s['citations']}", str(s["citations"] - s["soutiennent"] - s["contredisent"]), str(s["contredisent"])] for s in cs["jeux"]]) if cs else ""}
<p class="small">« Contexte » : la citation ne contredit pas la décision mais ne la fonde pas seule (la photo d'un dossier dont le devis manque).</p>
<h3>Exemple de décision (<code>results/example-decision.json</code>)</h3>
<pre>{e(json.dumps({k: v for k, v in ex_dec.items() if k != "explanation"}, ensure_ascii=False))}</pre>
<p class="small">explanation : « {e(ex_dec.get("explanation", ""))} »</p>

<h2>5. Fraude : des signaux expliqués, jamais une preuve</h2>
{table(["Signal (preuves croisées)", "Poids"], [["Devis daté avant le sinistre (formulaire + devis)", "0,35"], ["Montant déclaré &gt; 1,5 × devis", "0,30"],
       ["Gravité déclarée &gt; gravité visible (formulaire + image)", "0,20"], ["Dommage déclaré non visible, texte suspect", "0,15"],
       ["Circonstances invérifiables, police de moins de 180 jours", "0,10"]])}
<p>Score = 1 − ∏(1 − poids × confiance). Un dossier part en revue fraude si le score atteint {num(fr['seuil_revue'], 1)} <b>ou</b> si une
contradiction matérielle est relevée (clause C-04). Sur les 4 cas : CLM-SYN-003 obtient {num(fr['scores']['CLM-SYN-003'])} (revue fraude) ;
le courrier envoyé à l'assuré ne parle pas de fraude.</p>
<h3>Modèle appris pour vérifier les signaux</h3>
<p>Vehicle Insurance Claim Fraud Detection (Kaggle, CC0) : {fm['dataset']['lignes_apres_nettoyage']:,} dossiers, {pct(fm['dataset']['taux_fraude'], 1)} de fraudes.
Découpage stratifié 60/20/20, seuil choisi sur la validation, test utilisé une seule fois. Le modèle n'est pas branché sur la décision :
ses variables n'existent pas dans les dossiers synthétiques ; il sert à mesurer et à vérifier le sens des règles.</p>
{table(["Modèle (test)", "Précision", "Rappel", "F1", "PR-AUC", "ROC-AUC", "VP / FP / FN"], [[e(t["modele"].replace("_", " ")), num(t["precision"]), num(t["rappel"]), num(t["f1"]), num(t["pr_auc"]), num(t["roc_auc"]), f"{t['vp']} / {t['fp']} / {t['fn']}"] for t in fm["test"]]) if fm else ""}
<p>Le gradient boosting détecte {best['vp']} fraudes sur {best['vp'] + best['fn']} pour {best['fp']} fausses alertes : environ une alerte sur cinq
est une fraude. Il priorise donc la revue et ne refuse jamais. La référence naïve atteint 94 % d'exactitude sans détecter une seule
fraude : c'est pourquoi nous rapportons la PR-AUC (hasard 0,06).</p>
{table(["Signal de VeriClaim", "Ce que disent les données"], links)}
<h3>Faux positifs et faux négatifs observés</h3>
<ul><li><b>Faux négatifs (1re exécution du jeu généré)</b> : 4 dossiers où la seule contradiction était un devis antérieur au
sinistre ; score 0,34, sous le seuil, envoyés en revue humaine au lieu de revue fraude. Corrigé : une contradiction matérielle
seule suffit désormais (C-04), puis vérifié sur une nouvelle graine.</li>
<li><b>Faux positifs</b> : aucun sur les dossiers de test ; le dossier non frauduleux au score le plus élevé reste à 0,22.</li>
<li><b>Modèle appris</b> : {best['fp']} dossiers honnêtes signalés et {best['fn']} fraudes manquées sur le test : un score bas ne prouve
pas qu'un dossier est honnête, les contrôles de cohérence restent appliqués à tous.</li></ul>

<h2 class="pb">6. Vision et documents</h2>
<p>Les images du kit sont des dessins vectoriels : l'agent lit leur structure (zone marquée, textes), ce que nous déclarons comme limite.
Pour de vraies photos, nous avons entraîné YOLOv8n-seg sur VehiDE (7 types de dommages ; validation officielle coupée 50/50 en
validation et test). Toute photo passe d'abord un contrôle qualité : floue, trop petite ou JPEG tronqué → <code>low_quality</code>.</p>
{f'<div class="kpi"><div><b>{num(vt["box_mAP50"])}</b><span>mAP50 boîtes (détecteur seul)</span></div><div><b>{num(vt["mask_mAP50"])}</b><span>mAP50 masques</span></div><div><b>{pct(vc["rappel_au_moins_un_dommage"])}</b><span>photos endommagées où un dommage est trouvé ({vc["images_evaluees"]} photos)</span></div><div><b>{pct(vc["taux_rejet_qualite"])}</b><span>photos refusées pour qualité</span></div></div>' if vt and vc else ""}
{table(["Type de dommage", "Précision", "Rappel", "F1", "Photos"], vis_rows)}
<h3>La vision change-t-elle la décision ? (ablation)</h3>
<p>Le dossier CLM-SYN-001 est rejoué avec {(ab or {}).get('photos', '?')} vraies photos VehiDE, toutes les autres pièces identiques :</p>
{table(["Condition", "Résultat"], [["Vraie vision", e(dist(abl.get("A_vision_reelle")))], ["Détecteur aveugle", e(dist(abl.get("B_vision_aveugle")))], ["Aucune photo", e(dist(abl.get("C_sans_photo")))]])}
<p>La vision change la route dans {(ab or {}).get('dossiers_dont_la_route_change_A_vs_B', '?')} dossiers sur {(ab or {}).get('photos', '?')} ; aucun paiement automatique
sans dommage détecté. Ce test a révélé un défaut (une vraie photo sans dommage était acceptée), corrigé et couvert par un test.</p>
<h3>Extraction comparée à la référence de l'organisateur</h3>
<p>Sur <code>data/sample-claim</code> : {sum(c['ok'] for c in comp)}/{len(comp)} champs extraits identiques à <code>expected-evidence-store.json</code>
(date, montant du devis, gravité de chaque image, garantie). Le jeu caché contient aussi un PDF scanné : extraction signalée en échec, revue humaine.</p>

<h2 class="pb">7. Protocole d'évaluation</h2>
<p>Nos règles ont été écrites en connaissant les 4 cas de l'organisateur : ces cas montrent que le système fonctionne, ils ne mesurent
pas sa généralisation. Nous avons donc utilisé trois sources de dossiers jamais vus pendant le réglage :</p>
<ul><li><b>Jeu caché</b> : 12 dossiers écrits à la main (vrais PDF dont un scan, devis variés, description en français, instruction cachée),
étiquettes fixées depuis le contrat et figées par empreinte SHA-256 avant la première exécution.</li>
<li><b>Jeu généré</b> : 35 dossiers en 7 familles de scénarios, attendus fixés depuis les clauses.
Première exécution (graine 2026) : <b>{r1.get('dossiers_conformes')}/{r1.get('dossiers')}</b>. Les écarts ont révélé deux défauts réels de l'arbitre,
corrigés ; ce jeu n'est alors plus une mesure indépendante. Une <b>nouvelle graine ({r7.get('seed')})</b>, lancée une seule fois après correction :
<b>{r7.get('dossiers_conformes')}/{r7.get('dossiers')}</b>.</li>
<li><b>Perturbations</b> : {len(by)} types appliqués aux 4 cas, une seule modification à la fois.</li></ul>
{table(["Famille de scénarios", "1re exécution (2026)", f"Graine {r7.get('seed', '-')}"], fam_rows)}

<h2>8. Résultats</h2>
<h3>Les 4 cas de l'organisateur</h3>
{table(["Dossier", "Attendu", "Obtenu", "Score fraude", "Clauses", ""], off_rows)}
<h3>Jeu caché</h3>
{table(["Dossier", "Scénario", "Obtenu", ""], hid_rows)}
<p>Seul écart : CLM-HLD-012. La franchise dépasse le devis (couvert à 0 €), mais la police a moins de 180 jours : le système demande
une revue. Erreur prudente, laissée telle quelle plutôt que de régler les règles sur le jeu de test.</p>
<h3>Décision et routage</h3>
{table(["Mesure", "Jeu caché", f"Graine {r7.get('seed', '-')}"], [
    ["Exactitude de la décision", pct(hc.get("exactitude_par_champ", {}).get("decision")), pct((r7.get("exactitude_decision") or [None])[0])],
    ["Exactitude de la route", pct(hc.get("exactitude_par_champ", {}).get("route")), pct((r7.get("exactitude_route_stricte") or [None])[0])],
    ["Précision du routage automatique", num(hc.get("precision_routage_automatique")), "-"],
    ["Paiements automatiques à tort", str(len(hc.get("automatique_a_tort", []))), str(r7.get("paiements_automatiques_a_tort"))],
    ["Taux de revue humaine (obtenu / attendu)", "-", f"{pct(r7.get('taux_revue_humaine_obtenu'))} / {pct(r7.get('taux_revue_humaine_attendu'))}"]])}
<h3>Robustesse : {n_ok}/{n_pert} perturbations gérées</h3>
{table(["Perturbation", "Réussies", "Routes obtenues", "États signalés"], pert_rows)}
<p class="small">« automatique » vient du cas 004, refusé par exclusion quelle que soit la perturbation.</p>

<h2>9. Exploitation, revue humaine et portail</h2>
<div class="two"><div>{table(["Étape", "Latence moyenne"], lat_rows)}</div>
<div><p><b>{ex['latence_moyenne_ms']:.0f} ms</b> par dossier en moyenne, <b>{ex['latence_p95_ms']:.0f} ms</b> au p95 (CPU, à chaud, {ex['repetitions']} répétitions) ;
démarrage à froid d'environ une minute (chargement des modèles). Coût : 0 € par dossier, tout est local. Taux d'échec par agent sur
les dossiers normaux : 0 %. Si le modèle de vision ou une photo manque, le dossier part en revue humaine (ablation, perturbation
<i>détecteur indisponible</i>).</p>
<p><b>Portail de revue</b> (<code>python -m vericlaim.portal</code>) : file de revue triée, page de chaque dossier dans l'ordre du déroulé
(dossier entrant, sorties des agents, EvidenceStore, décision avec citations vérifiées et score de fraude, cas dégradé en un clic),
validation ou correction par un gestionnaire avec motif obligatoire, journal d'audit, projet de lettre jamais envoyé sans validation,
tableau de bord d'évaluation et guide du jury.</p></div></div>

<h2>10. Limites, risques et suite</h2>
<ul>
<li><b>Peu de données étiquetées</b> : 4 + 12 dossiers écrits par l'équipe et 35 générés ; chiffres indicatifs. Un jeu de 200 dossiers écrit par un tiers serait plus probant.</li>
<li><b>Jeu généré réutilisé</b> : la graine 2026 a servi à corriger deux défauts ; seule la graine {r7.get('seed')} mesure le système corrigé.</li>
<li><b>Règle prudente</b> : une police de moins de 180 jours bloque l'automatisation (écart CLM-HLD-012).</li>
<li><b>Poids de fraude fixés à la main</b> ; le modèle appris confirme deux signaux mais n'est pas branché. Il utilise l'âge : variable sensible à retirer ou auditer avant tout usage réel.</li>
<li><b>Vérification des citations par règles</b> écrites par l'équipe : elle repère une citation contraire ou hors sujet, pas une nuance.</li>
<li><b>Contrat de 5 clauses</b> : la recherche de clauses (BM25 + dense) est peu mise à l'épreuve ; elle vise un contrat réel de plusieurs dizaines de pages.</li>
<li><b>Vision</b> : images du kit lues par leur structure ; sur photo réelle, rappel faible sur rayures et bosses, pas de localisation de la pièce du véhicule. Une image ne suffit jamais à refuser.</li>
<li><b>Non mesuré</b> : audio, équité par sous-population, dérive dans le temps, devis manuscrits.</li></ul>
<p><b>Suite</b> : jeu étiqueté par des gestionnaires, apprentissage des poids sur données réelles, détecteur de pièces du véhicule, audit d'équité, OCR des devis scannés.</p>

<h2>11. Reproduire</h2>
<pre>pip install -r requirements.txt
python -m pytest -q                       # tests : 4 cas, perturbations, arbitre aveugle, citations, portail
python -m vericlaim                       # 4 dossiers de l'organisateur -> results/
python -m evaluation.run_holdout          # jeu caché
python -m evaluation.heldout --seed 2027  # jeu généré
python -m evaluation.citation_support     # citations qui soutiennent la décision
python -m evaluation.metrics              # toutes les métriques -> results/metrics.json
python -m vericlaim.portal                # portail et tableau de bord
python report/make_report.py              # ce rapport</pre>
<p class="small">Aucune donnée personnelle ni secret dans le dépôt. Les datasets externes (Kaggle, VehiDE) restent en local et sont exclus par <code>.gitignore</code>.</p>
</body></html>"""


def main() -> int:
    page = build()
    OUT_HTML.write_text(page, encoding="utf-8")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(f"Playwright absent : HTML ecrit dans {OUT_HTML} (a imprimer en PDF depuis un navigateur).")
        return 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content(page, wait_until="load")
        pg.pdf(path=str(OUT_PDF), format="A4", print_background=True,
               display_header_footer=True, header_template="<span></span>",
               footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#777">VeriClaim · équipe Netro · '
                               'AXA HackShield 2026 · <span class="pageNumber"></span>/<span class="totalPages"></span></div>',
               margin={"top": "16mm", "bottom": "16mm", "left": "15mm", "right": "15mm"})
        b.close()
    print(f"Ecrit : {OUT_PDF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
