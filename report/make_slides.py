"""Genere la presentation de soutenance (16:9) a partir des resultats du depot.

Usage : python report/make_slides.py   -> report/presentation.pdf (+ .html)
Necessite Playwright pour le PDF (voir report/make_report.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_report import ARCH_SVG, RES, e, j, num, pct  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_HTML = ROOT / "report" / "presentation.html"
OUT_PDF = ROOT / "report" / "presentation.pdf"

CSS = """
@page{size:1280px 720px;margin:0}*{box-sizing:border-box}
body{margin:0;font-family:Helvetica,Arial,sans-serif;color:#15213b}
.s{width:1280px;height:720px;padding:54px 70px 40px;position:relative;page-break-after:always;overflow:hidden;background:#fff}
.s h2{font-size:36px;margin:0 0 6px;color:#0b2e6b;letter-spacing:-.5px}.s .k{font-size:19px;color:#5a6680;margin:0 0 26px}
.s .ft{position:absolute;bottom:18px;left:70px;right:70px;display:flex;justify-content:space-between;font-size:12px;color:#8a93a6;border-top:1px solid #e3e7ef;padding-top:8px}
.bar{position:absolute;left:0;top:0;width:12px;height:100%;background:#0b2e6b}
ul{margin:0;padding-left:24px;font-size:21px;line-height:1.5}li{margin-bottom:10px}b{color:#0b2e6b}
.cards{display:grid;gap:18px}.c4{grid-template-columns:repeat(4,1fr)}.c3{grid-template-columns:repeat(3,1fr)}.c2{grid-template-columns:1fr 1fr}
.card{border:1px solid #d6deec;border-radius:14px;padding:18px 20px;background:#f6f8fc}
.card .v{font-size:44px;font-weight:700;color:#0b2e6b;line-height:1.05}.card .l{font-size:16px;color:#3f4b63;margin-top:6px}
.card.g{background:#eaf7ee;border-color:#9fd5ae}.card.g .v{color:#21703a}
.card h3{margin:0 0 8px;font-size:20px;color:#0b2e6b}.card p{margin:0;font-size:17px;line-height:1.45;color:#2b3650}
table{border-collapse:collapse;width:100%;font-size:17px}th{background:#0b2e6b;color:#fff;text-align:left;padding:8px 10px}
td{padding:7px 10px;border-bottom:1px solid #e3e7ef}
.steps{display:flex;gap:10px;align-items:stretch;margin-top:10px}.step{flex:1;border-radius:12px;padding:16px;background:#f6f8fc;border:1px solid #d6deec}
.step .n{font-size:14px;color:#5a6680;text-transform:uppercase;letter-spacing:.06em}.step .v{font-size:38px;font-weight:700;color:#0b2e6b;margin:6px 0}
.step p{margin:0;font-size:15.5px;color:#2b3650;line-height:1.4}.arrow{display:flex;align-items:center;font-size:30px;color:#9aa5bd}
.note{margin-top:18px;font-size:17px;color:#2b3650;background:#fff8e1;border-left:5px solid #d69e2e;padding:12px 16px;border-radius:6px}
.title{background:#0b2e6b;color:#fff}.title h1{font-size:84px;margin:120px 0 10px;letter-spacing:-2px}.title p{font-size:26px;opacity:.92;max-width:980px;line-height:1.35}
.title .who{position:absolute;bottom:60px;left:70px;font-size:19px;opacity:.85}.title .tag{font-size:16px;letter-spacing:.12em;opacity:.75}
.code{font-family:Menlo,Consolas,monospace;font-size:15px;background:#0f1b33;color:#dbe6ff;border-radius:10px;padding:14px 18px;line-height:1.55}
"""


def slide(n, total, title, kicker, body):
    return (f'<section class="s"><div class="bar"></div><h2>{title}</h2><p class="k">{kicker}</p>{body}'
            f'<div class="ft"><span>VeriClaim · équipe Netro · AXA HackShield 2026, défi E2 Data &amp; IA</span><span>{n} / {total}</span></div></section>')


def build() -> str:
    m = j("metrics.json")
    dr, ex, ci, fr = m["decision_routage"], m["exploitation"], m["citations"], m["fraude_regles"]
    pert = m["robustesse_perturbations"]
    hc = j("holdout_report.json") or {}
    r1 = (j("heldout", "premiere-execution", "report.json") or {}).get("resume", {})
    r7 = (j("heldout", "seed-2027", "report.json") or {}).get("resume", {})
    fm = j("fraud", "metrics.json")
    best = next(t for t in fm["test"] if t["modele"] == fm["modele_retenu"])
    cs = j("citation_support.json")
    vc = j("vision", "eval_pipeline.json")
    vt = m.get("vision_test_vehide")
    ab = j("vision", "ablation.json") or {}
    n_ok, n_pert = sum(p["pass"] for p in pert["cas"]), len(pert["cas"])
    n_test = len(hc.get("cas", [])) + r7.get("dossiers", 0)
    wrong = len(hc.get("automatique_a_tort", [])) + r7.get("paiements_automatiques_a_tort", 0)
    T = 11
    s = []
    s.append(f"""<section class="s title"><div class="tag">AXA HACKSHIELD GRADUATE HACKATHON 2026 · DÉFI E2 · DATA &amp; IA</div>
<h1>VeriClaim</h1><p>Instruire un sinistre auto avec des preuves vérifiables, un arbitre aveugle et un humain dans la boucle.</p>
<div class="who">Équipe Netro · Merouane Ayach (vision, orchestration, décision) · Fatima Zahrae Ahannuk (fraude, évaluation, portail)</div></section>""")
    s.append(slide(2, T, "Le problème : décider vite sans payer à tort", "Les erreurs naissent entre les pièces du dossier.", f"""
<div class="cards c3"><div class="card"><h3>Un dossier multimodal</h3><p>Formulaire, photos, devis PDF, police : chaque pièce dit une partie de l'histoire, et elles peuvent se contredire.</p></div>
<div class="card"><h3>Deux erreurs coûteuses</h3><p><b>Payer à tort</b> un dossier frauduleux ou non couvert ; <b>refuser sans raison</b> un dossier légitime.</p></div>
<div class="card g"><h3>Notre règle</h3><p>N'automatiser que les dossiers sûrs, justifier chaque décision par des preuves et des clauses, envoyer tout le reste à un humain avec un motif.</p></div></div>
<div class="note"><b>Résultat :</b> {wrong} paiement automatique à tort sur {n_test} dossiers de test jamais vus.</div>"""))
    s.append(slide(3, T, "Architecture : des spécialistes, un arbitre aveugle", "Graphe fixe écrit en code · aucun LLM · tout en local", f"""
<div style="margin:-10px 0 0;text-align:center">{ARCH_SVG.replace('width="100%"', 'width="960"')}</div>
<div class="cards c3" style="margin-top:6px"><div class="card"><p><b>Parallèle</b> : formulaire, images, documents, puis contrat, fraude et cohérence.</p></div>
<div class="card"><p><b>5 états d'erreur</b> explicites : invalid_input, low_quality, extraction_failed, citation_invalid, needs_human_review.</p></div>
<div class="card"><p><b>Reproductible</b> : mêmes entrées, même décision ; coût 0 € par dossier.</p></div></div>"""))
    s.append(slide(4, T, "Traçabilité : aucune décision sans preuve", "Chaque fait est une preuve ev-* typée ; l'arbitre ne voit que l'EvidenceStore.", f"""
<div class="cards c2" style="grid-template-columns:1.25fr 1fr"><div><ul>
<li><b>Arbitre aveugle</b> : on supprime les pièces du disque, la décision rejouée est identique (test automatique).</li>
<li><b>Validateur</b> : une citation doit exister dans l'EvidenceStore ou le contrat ; sinon rejet, régénération, puis revue humaine.</li>
<li><b>Au-delà de l'existence</b> : chaque citation est vérifiée contre la décision (un dossier couvert ne peut pas citer une photo « aucun dommage »).</li></ul></div>
<div class="cards" style="grid-template-columns:1fr 1fr"><div class="card g"><div class="v">{pct(dr['taux_decisions_sans_citation_valide'])}</div><div class="l">décisions sans citation valide</div></div>
<div class="card"><div class="v">{ci['test_arbitre_defaillant']['citations_inventees_rejetees']}/4</div><div class="l">citations inventées rejetées</div></div>
<div class="card g"><div class="v">{pct(cs['taux'], 1)}</div><div class="l">citations qui soutiennent la décision ({cs['soutiennent']}/{cs['citations']})</div></div>
<div class="card"><div class="v">{cs['contredisent']}</div><div class="l">citation contraire à la décision</div></div></div></div>"""))
    s.append(slide(5, T, "Fraude : des signaux expliqués, jamais une preuve", "Score = 1 − ∏(1 − poids × confiance) · revue fraude dès 0,5 ou contradiction matérielle (C-04)", f"""
<div class="cards c2"><div><table><tr><th>Signal (preuves croisées)</th><th>Poids</th></tr>
<tr><td>Devis daté avant le sinistre</td><td>0,35</td></tr><tr><td>Montant déclaré &gt; 1,5 × devis</td><td>0,30</td></tr>
<tr><td>Gravité déclarée &gt; gravité visible</td><td>0,20</td></tr><tr><td>Dommage non visible, texte suspect</td><td>0,15</td></tr>
<tr><td>Circonstances invérifiables, police récente</td><td>0,10</td></tr></table>
<div class="note">CLM-SYN-003 : score {num(fr['scores']['CLM-SYN-003'])} → revue fraude. Le courrier à l'assuré ne parle pas de fraude.</div></div>
<div><div class="cards" style="grid-template-columns:1fr 1fr"><div class="card"><div class="v">{num(best['roc_auc'])}</div><div class="l">ROC-AUC, modèle appris (Kaggle, {fm['dataset']['lignes_apres_nettoyage']:,} dossiers)</div></div>
<div class="card"><div class="v">{num(best['pr_auc'])}</div><div class="l">PR-AUC (hasard 0,06)</div></div></div>
<ul style="font-size:18px;margin-top:16px"><li>{best['vp']} fraudes détectées sur {best['vp'] + best['fn']}, {best['fp']} fausses alertes : il <b>priorise</b>, il ne refuse jamais.</li>
<li>Les données <b>confirment</b> « police récente » et « circonstances invérifiables », et <b>contredisent</b> l'historique de sinistres : signal écarté.</li></ul></div></div>"""))
    s.append(slide(6, T, "Vision : la photo change vraiment la décision", "YOLOv8n-seg entraîné sur VehiDE · contrôle qualité avant toute analyse", f"""
<div class="cards c4"><div class="card"><div class="v">{num(vt['mask_mAP50'])}</div><div class="l">mAP50 masques (test VehiDE)</div></div>
<div class="card"><div class="v">{pct(vc['rappel_au_moins_un_dommage'])}</div><div class="l">photos endommagées où un dommage est trouvé ({vc['images_evaluees']} photos)</div></div>
<div class="card"><div class="v">{pct(vc['taux_rejet_qualite'])}</div><div class="l">photos refusées : floues, trop petites, tronquées</div></div>
<div class="card"><div class="v">{vc['latence_cpu_ms']['moyenne']:.0f} ms</div><div class="l">par photo sur CPU</div></div></div>
<h3 style="font-size:22px;color:#0b2e6b;margin:26px 0 10px">Ablation : même dossier, {ab.get('photos', 30)} vraies photos</h3>
<table><tr><th>Condition</th><th>Résultat</th></tr><tr><td>Vraie vision</td><td><b>{ab.get('dossiers_dont_la_route_change_A_vs_B', 4)}</b> dossiers payés automatiquement, les autres en revue humaine</td></tr>
<tr><td>Détecteur aveugle</td><td>{ab.get('photos', 30)} / {ab.get('photos', 30)} en revue humaine</td></tr><tr><td>Aucune photo</td><td>{ab.get('photos', 30)} / {ab.get('photos', 30)} en revue humaine</td></tr></table>
<div class="note">Aucun paiement automatique sans dommage détecté. Une image ne suffit jamais à refuser.</div>"""))
    s.append(slide(7, T, "Une évaluation honnête", "Nos règles connaissaient les 4 cas : nous avons mesuré sur des dossiers jamais vus.", f"""
<div class="steps"><div class="step"><div class="n">4 cas organisateur</div><div class="v">{dr['cas_conformes']}</div><p>Démontre que la chaîne fonctionne ; ne mesure pas la généralisation.</p></div><div class="arrow">→</div>
<div class="step"><div class="n">Jeu caché (12)</div><div class="v">{hc.get('cas_conformes')}</div><p>Étiquettes figées (SHA-256) avant exécution. Seul écart : prudent.</p></div><div class="arrow">→</div>
<div class="step"><div class="n">Jeu généré, 1er passage</div><div class="v">{r1.get('dossiers_conformes')}/{r1.get('dossiers')}</div><p>A révélé 2 défauts réels de l'arbitre, corrigés.</p></div><div class="arrow">→</div>
<div class="step" style="background:#eaf7ee;border-color:#9fd5ae"><div class="n">Nouvelle graine, 1 fois</div><div class="v" style="color:#21703a">{r7.get('dossiers_conformes')}/{r7.get('dossiers')}</div><p>Mesure indépendante du système corrigé.</p></div></div>
<div class="cards c3" style="margin-top:22px"><div class="card"><div class="v">{n_ok}/{n_pert}</div><div class="l">perturbations gérées : pièce supprimée, date, fichier illisible, photo floue, modèle absent…</div></div>
<div class="card"><div class="v">CLM-HLD-012</div><div class="l">police de 88 jours → revue au lieu de « couvert à 0 € » : erreur prudente, laissée telle quelle</div></div>
<div class="card g"><div class="v">{wrong}</div><div class="l">paiement automatique à tort sur {n_test} dossiers jamais vus</div></div></div>"""))
    s.append(slide(8, T, "Résultats mesurés", "Tous les chiffres sont régénérables depuis le dépôt (results/).", f"""
<div class="cards c4"><div class="card g"><div class="v">{dr['cas_conformes']}</div><div class="l">cas de l'organisateur</div></div>
<div class="card"><div class="v">{hc.get('cas_conformes')}</div><div class="l">jeu caché</div></div>
<div class="card"><div class="v">{r7.get('dossiers_conformes')}/{r7.get('dossiers')}</div><div class="l">jeu généré, graine {r7.get('seed')}</div></div>
<div class="card"><div class="v">{n_ok}/{n_pert}</div><div class="l">perturbations</div></div>
<div class="card g"><div class="v">{pct(dr['taux_decisions_sans_citation_valide'])}</div><div class="l">décision sans citation valide</div></div>
<div class="card"><div class="v">{num(best['roc_auc'])}</div><div class="l">ROC-AUC fraude (test séparé)</div></div>
<div class="card"><div class="v">{ex['latence_moyenne_ms']:.0f} ms</div><div class="l">latence moyenne (p95 {ex['latence_p95_ms']:.0f} ms)</div></div>
<div class="card g"><div class="v">0 €</div><div class="l">coût par dossier, local CPU</div></div></div>"""))
    s.append(slide(9, T, "Démonstration (3 minutes)", "python -m vericlaim.portal → http://127.0.0.1:8000", """
<div class="cards c2" style="grid-template-columns:1.3fr 1fr"><ul>
<li><b>CLM-SYN-001, dossier normal</b> : pièces, sorties des agents, EvidenceStore, <b>couvert 1 850 − 300 = 1 550 €</b>, clauses C-01 et C-05.</li>
<li><b>CLM-SYN-003, dossier suspect</b> : devis daté avant le sinistre, montant gonflé, score 0,69 → <b>revue fraude</b>, C-04.</li>
<li><b>Cas dégradé en un clic</b> : 001 sans son devis → <b>revue humaine</b>, C-03, motif affiché.</li>
<li><b>Le gestionnaire</b> valide ou corrige, avec motif obligatoire ; tableau de bord d'évaluation.</li></ul>
<div class="code">1. File de revue<br>2. Dossier : 1 entrant · 2 agents<br>&nbsp;&nbsp;&nbsp;3 EvidenceStore · 4 décision<br>&nbsp;&nbsp;&nbsp;5 cas dégradé · 6 revue humaine<br>3. Tableau de bord<br>4. Guide du jury (code à examiner)</div></div>"""))
    s.append(slide(10, T, "Limites connues et suite", "Ce que nous savons ne pas savoir.", """
<div class="cards c2"><div><ul style="font-size:19px">
<li><b>Peu de données étiquetées</b> (4 + 12 + 35) : chiffres indicatifs.</li>
<li><b>Poids de fraude fixés à la main</b> ; le modèle appris utilise l'âge, variable sensible à auditer.</li>
<li><b>Contrat de 5 clauses</b> : RAG peu mis à l'épreuve ici.</li>
<li><b>Vision</b> : rappel faible sur rayures et bosses ; pas de localisation de la pièce du véhicule.</li>
<li><b>Non mesuré</b> : vrais dossiers, devis manuscrits, équité par sous-population, dérive.</li></ul></div>
<div><div class="card g" style="margin-bottom:16px"><h3>Suite</h3><p>200 dossiers étiquetés par des gestionnaires · poids appris sur données réelles · détecteur de pièces du véhicule · audit d'équité · OCR des devis scannés.</p></div>
<div class="card"><h3>Données et licences</h3><p>Dépôt : données synthétiques uniquement. Fraude : Kaggle <i>Vehicle Insurance Claim Fraud Detection</i> (CC0). Vision : VehiDE (Apache 2.0). Restent en local.</p></div></div></div>"""))
    s.append(f"""<section class="s title"><div class="tag">VERICLAIM · ÉQUIPE NETRO</div><h1 style="margin-top:150px">Merci</h1>
<p>Questions ? Le guide du jury (/jury) liste le code à examiner : schéma de l'EvidenceStore, validateur de citations,
orchestrateur, score de fraude, tests.</p>
<div class="who">github.com/ayachmerouane/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge · branche BRANCH_Netro</div></section>""")
    return f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>VeriClaim</title><style>{CSS}</style></head><body>{"".join(s)}</body></html>'


def main() -> int:
    page = build()
    OUT_HTML.write_text(page, encoding="utf-8")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(f"Playwright absent : HTML ecrit dans {OUT_HTML}")
        return 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 720})
        pg.set_content(page, wait_until="load")
        pg.pdf(path=str(OUT_PDF), width="1280px", height="720px", print_background=True,
               margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
        b.close()
    print(f"Ecrit : {OUT_PDF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
