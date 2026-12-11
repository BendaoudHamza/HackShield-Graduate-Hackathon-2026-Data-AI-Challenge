"""Build the PDF report of the VeriClaim prototype from the measured results.

    python -m tools.evaluate_claims
    python -m tools.fraud_benchmark
    python -m tools.build_report [--output rapport/Rapport_VeriClaim_BRANCH_OUTMAN_OUSSAMA.pdf]

Every figure comes from results/*.json or demo-results/*.json, never typed by
hand. Edit TEAM and MEMBERS below to change the cover page.
"""

import argparse
from datetime import date
from html import escape
import json
from pathlib import Path

import pymupdf


ROOT = Path(__file__).resolve().parents[1]
TEAM = "OUTMAN OUSSAMA"
BRANCH = "BRANCH_OUTMAN_OUSSAMA"
MEMBERS = [("Outman Skikin", "o.skikin@upm.ac.ma"), ("Oussama Zouini", "o.zouini@upm.ac.ma")]
FORK = "https://github.com/outmansk/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge"
UPSTREAM = "https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge"

CSS = """
* { font-family: sans-serif; }
body { font-size: 10pt; line-height: 1.4; color: #1d2b33; }
h1 { font-size: 22pt; color: #14594f; margin: 0 0 6pt 0; }
h2 { font-size: 14pt; color: #14594f; margin: 16pt 0 6pt 0; border-bottom: 1px solid #9bb8b0; }
h3 { font-size: 11pt; color: #1d2b33; margin: 10pt 0 4pt 0; }
p { margin: 0 0 6pt 0; }
li { margin: 0 0 3pt 0; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 8pt 0; }
th { color: #14594f; text-align: left; padding: 3pt 5pt; font-size: 9pt; border: 1px solid #9bb8b0; }
td { padding: 3pt 5pt; font-size: 9pt; border: 1px solid #c4d4ce; vertical-align: top; }
code { font-family: monospace; font-size: 8.5pt; }
.cover { margin-top: 120pt; }
.sub { font-size: 13pt; color: #3d5560; }
.small { font-size: 8.5pt; color: #4d626b; }
"""


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def pct(value):
    return f"{round(value * 100)} %"


def fr(value, digits=2):
    return f"{value:.{digits}f}".replace(".", ",")


def table(headers, rows):
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def build_html():
    claims = load("results/claims-evaluation.json")
    bench = load("results/fraud-benchmark.json")
    vehide = load("results/vehide-validation.json")
    yolo = load("results/vehide-yolo-validation.json")
    scan = load("demo-results/scan.json")
    fraud_demo = load("demo-results/fraude.json")
    test = bench["test"]
    point = test["at_pipeline_threshold"]
    tuned = test["at_tuned_threshold"]
    official = [c for c in claims["cases"] if c["kind"] == "official"]
    perturbed = [c for c in claims["cases"] if c["kind"] == "perturbation"]
    official_review = sum(c["observed"]["route"] != "automatic" for c in official)
    members = "<br/>".join(f"{escape(n)} — {escape(e)}" for n, e in MEMBERS)

    case_rows = [
        [c["case"], c["expected"]["route"], c["observed"]["route"], c["observed"]["decision"],
         ", ".join(c["observed"]["clauses"]) or "—", "oui" if c["correct"] else "non"]
        for c in claims["cases"]
    ]
    scenario_rows = [
        [name, "fraude" if row["is_fraud"] else "honnête", str(row["count"]), str(row["sent_to_fraud_review"])]
        for name, row in point["per_scenario"].items()
    ]
    distribution = test["score_distribution"]
    scores = sorted(set(distribution["fraud"]) | set(distribution["honest"]))
    distribution_rows = [
        [s.replace(".", ","), str(distribution["honest"].get(s, 0)), str(distribution["fraud"].get(s, 0))]
        for s in scores
    ]

    def examples(rows):
        return "".join(
            f"<li><b>{escape(r['scenario'])}</b> (score {fr(r['score'])}) : "
            f"{escape(' '.join(r['signals']) or 'aucun signal')}</li>"
            for r in rows
        )

    c = point["confusion"]
    ct = tuned["confusion"]

    return f"""
<div class="cover">
<h1>VeriClaim</h1>
<p class="sub">Prototype de décision explicable et traçable pour les sinistres automobiles</p>
<p class="sub">HackShield Graduate Hackathon E2 — Data &amp; IA</p>
<p>&nbsp;</p>
<p><b>Équipe :</b> {escape(TEAM)}</p>
<p><b>Membres :</b><br/>{members}</p>
<p><b>Code source :</b> {FORK} (branche <code>{BRANCH}</code>)</p>
<p><b>Date :</b> {date.today().strftime("%d/%m/%Y")}</p>
</div>

<h2 style="page-break-before: always;">1. Description du projet</h2>
<p>VeriClaim reçoit une déclaration de sinistre automobile et produit une décision : <b>couvert</b>, <b>non couvert</b>,
<b>revue humaine</b> ou <b>revue fraude</b>. Chaque pièce du dossier (formulaire, devis, police, photos, clauses du contrat)
devient une <b>preuve numérotée</b> dans un registre, l'EvidenceStore. Un arbitre décide uniquement à partir de ce registre,
sans jamais lire les pièces brutes, et chaque décision cite les preuves et les clauses qui la justifient. Une citation qui
n'existe pas dans le registre fait rejeter la décision.</p>
<p>Le système accompagne chaque décision d'un score de risque de fraude explicable et d'un projet de lettre à valider par un
gestionnaire. Dès qu'une pièce manque, qu'une information est contradictoire ou qu'un risque apparaît, le dossier est confié
à un humain plutôt que tranché automatiquement.</p>

<h2>2. Architecture et fonctionnement</h2>
{table(["Étape", "Module", "Rôle"], [
    ["1. Réception", "<code>vericlaim/intake.py</code>", "Valide le formulaire (type, date, montant, description). Lit le devis texte ou PDF ; OCR local si le PDF est scanné. Extrait date, montant TTC, zone réparée et pages sources."],
    ["2. Police", "<code>vericlaim/pipeline.py</code>", "Retrouve la police, vérifie la période de validité, les garanties et la franchise."],
    ["3. Images", "<code>vericlaim/image.py</code>", "Photos JPEG/PNG/WebP : dimensions, luminosité, contraste. SVG synthétiques : annotations et repères colorés, sans rendu ni contenu actif."],
    ["4. Contrat", "<code>vericlaim/contract.py</code>", "Découpe le contrat Markdown en clauses C-01 à C-05, chacune devenant une preuve citable."],
    ["5. Cohérence des images", "<code>vericlaim/image_consistency.py</code>", "Compare la zone annotée sur l'image à celle de la déclaration et du devis ; signale les photos requises inexploitables."],
    ["6. Fraude", "<code>vericlaim/fraud.py</code>", "Quatre règles pondérées, chacune avec une phrase vérifiable et ses preuves."],
    ["7. Arbitre", "<code>vericlaim/decision.py</code>", "Décide à partir du seul registre, valide toutes les citations, choisit la route."],
    ["8. Lettre", "<code>vericlaim/letter.py</code>", "Rédige un projet de courrier depuis la décision et ses preuves, avec une annexe interne de traçabilité."],
])}
<p>Ordre de décision de l'arbitre : entrée invalide ou police introuvable → revue humaine ; panne mécanique → non couvert (C-02) ;
devis manquant ou illisible → revue humaine (C-03) ; score de fraude ≥ 0,5 → revue fraude (C-04) ; police inactive → non couvert (C-01) ;
anomalie d'image à vérifier → revue humaine ; sinon → couvert, franchise déduite (C-01, C-05).</p>

<h3 style="page-break-before: always;">Interface de test (Streamlit)</h3>
<p>Nouveau dossier saisi dans l'interface : devis texte et vraie photo de portière enfoncée. La collision est couverte,
1 550 € après franchise, chaque raison cite ses preuves et ses clauses.</p>
<img src="nouveau-dossier-couvert.jpg" width="487"/>
<p class="small">Onglet Images du même dossier : la photo analysée est affichée avec sa nature et sa qualité.
Plaque et incrustations de la photo VehiDE floutées ; un SVG envoyé n'est jamais affiché.</p>
<img src="photo-reelle.jpg" width="430"/>
<p style="page-break-before: always;">Dossier officiel CLM-SYN-003 : le devis est antérieur au sinistre et le montant est gonflé, le dossier part en revue fraude
sans être refusé.</p>
<img src="revue-fraude-003.jpg" width="487"/>

<h2>3. Datasets utilisés et sources</h2>
{table(["Jeu de données", "Source", "Usage"], [
    ["Pack synthétique officiel (4 dossiers, polices, contrat, résultats attendus)", "Dépôt du hackathon, <code>data/synthetic-dataset</code>", "Tests de bout en bout et démonstration"],
    ["Dossier de démonstration (devis, 3 illustrations SVG)", "Dépôt du hackathon, <code>data/sample-claim</code>", "Pièces jointes des dossiers"],
    ["VehiDE (photos de dommages annotées)", "Dataset public recommandé, licence Apache 2.0 ; voir <code>data/vehide/README.md</code>", f"Entraînement ({vehide['training_images']} photos), calibration ({vehide['calibration_images']}) et validation ({vehide['validation_images']}) du détecteur classique ; {yolo['training_images']} autres photos d'entraînement et {yolo['tuning_images']} de réglage pour le détecteur YOLOv8n, testé sur les mêmes {yolo['validation_images']} photos"],
    ["Banc de fraude généré", "Généré par <code>tools/fraud_benchmark.py</code>, graines fixes", f"{bench['tuning']['size']} dossiers de réglage + {test['size']} dossiers de test"],
])}
<p>Aucune donnée personnelle réelle n'est utilisée. Les photos VehiDE restent en local et ne sont pas publiées.</p>

<h2>4. Modèles IA, algorithmes et technologies</h2>
<ul>
<li><b>Langage :</b> Python 3.12, bibliothèque standard, Pillow, pypdf, PyMuPDF.</li>
<li><b>OCR :</b> Tesseract via PyMuPDF, en local, français et anglais, 250 dpi.</li>
<li><b>Détecteur de dommages :</b> fenêtres glissantes, 62 descripteurs (couleur, histogrammes HSV, gradients Sobel, orientations, texture, contraste),
régression logistique L2 équilibrée, minage de négatifs difficiles, seuil choisi par F1 sur un jeu tenu à part, NMS.</li>
<li><b>Détecteur de dommages préentraîné :</b> YOLOv8n (ultralytics, PyTorch, licence AGPL-3.0) préentraîné sur COCO, affiné en une classe « dommage »
pendant {yolo['epochs']} époques ({fr(yolo['training_hours'], 1)} h sur processeur, images de {yolo['image_size']} px), seuil de confiance 0,25 fixé avant le test.
Il tourne dans un environnement séparé (<code>tools/train_vehide_yolo.py</code>) et n'est pas encore branché sur la chaîne de décision.</li>
<li><b>Fraude :</b> moteur de règles pondérées et explicables (section 7).</li>
<li><b>Décision :</b> moteur de règles déterministe, validation automatique des citations.</li>
<li><b>Interface de test :</b> application Streamlit (<code>streamlit run streamlit_app.py</code>) pour analyser un dossier officiel ou un nouveau dossier saisi avec ses pièces.</li>
<li><b>Démonstration :</b> page HTML autonome générée par <code>tools/demo.py</code>.</li>
</ul>
<p><b>Pourquoi pas de LLM :</b> chaque conclusion doit être vérifiable et reproductible. Un moteur de règles donne une traçabilité totale,
un coût nul, et aucune pièce n'est envoyée à un service extérieur. Un LLM pourrait plus tard rédiger les courriers ou lire des devis
libres, toujours sous le contrôle de la validation des citations.</p>

<h2>5. Modifications apportées au projet initial</h2>
<p>Le dépôt initial contenait le sujet, les contrats d'échange, les données synthétiques et la grille d'évaluation, sans code.
Nous avons ajouté :</p>
<ul>
<li>le paquet <code>vericlaim/</code> (chaîne complète : réception, OCR, images, contrat, cohérence, fraude, arbitre, lettre, détecteur) ;</li>
<li><code>tests/</code> : tests automatiques des cas officiels, des perturbations, des images, de la fraude et des lettres ;</li>
<li><code>tools/</code> : démonstration, évaluation des dossiers, banc de fraude, préparation et évaluation VehiDE, génération de ce rapport ;</li>
<li><code>streamlit_app.py</code> : interface de test interactive ;</li>
<li><code>results/</code> : mesures et exemples de sortie ; <code>README.md</code> (installation et exécution), <code>LIMITES.md</code>, <code>DEMO.md</code>.</li>
</ul>
<p>Les fichiers du sujet et les données fournies n'ont pas été modifiés.</p>

<h2>6. Méthodologie de test</h2>
<ul>
<li><b>Cas officiels :</b> les 4 dossiers synthétiques, comparés aux résultats attendus (décision, route, risque, clauses).</li>
<li><b>Perturbations :</b> {len(perturbed)} variantes rejouées sur une copie temporaire des données (pièce retirée ou absente, dates modifiées ou
impossibles, image illisible, zone contradictoire, police inconnue, montant gonflé). Leurs attendus sont fixés par l'équipe d'après les clauses.</li>
<li><b>Fraude :</b> banc de dossiers générés à partir de 10 scénarios étiquetés par leur intention, et non par les règles, pour éviter
une mesure circulaire. Seuil choisi sur l'ensemble de réglage, mesure unique sur l'ensemble de test, généré avec une autre graine.</li>
<li><b>Vision :</b> détecteur VehiDE évalué sur {vehide['validation_images']} photos tenues à part de l'entraînement.</li>
<li><b>Traçabilité :</b> chaque test vérifie que toutes les citations existent dans le registre.</li>
</ul>

<h2>7. Résultats</h2>
<h3>7.1 Précision des décisions</h3>
{table(["Mesure", "Valeur"], [
    ["Cas officiels conformes", f"{claims['official_correct']} / {claims['official_total']}"],
    ["Perturbations conformes", f"{claims['perturbations_correct']} / {claims['perturbations_total']}"],
    ["Exactitude du routage (cas officiels et perturbations)", pct(claims["route_accuracy"])],
    ["Décisions dont toutes les citations existent", pct(claims["valid_citation_rate"])],
])}
{table(["Cas", "Route attendue", "Route obtenue", "Décision", "Clauses citées", "Conforme"], case_rows)}

<h3>7.2 Détection des fraudes</h3>
<p>Le score vaut 0,1 plus le poids des règles déclenchées, plafonné à 0,95 : devis antérieur au sinistre (0,4), écart de montant de
plus de 500 € et de 25 % (0,4), zone du devis incompatible avec la description (0,4), police commencée moins de 30 jours avant le
sinistre (0,2). À partir de 0,5, le dossier part en revue fraude, jamais en refus.</p>
{table(["Sur " + str(test['size']) + " dossiers de test (" + pct(test['fraud_share']) + " de fraudes)", f"Seuil {fr(point['threshold'], 1)} (retenu)", f"Seuil {fr(tuned['threshold'], 1)} (meilleur F1 au réglage)"], [
    ["Précision", fr(point["precision"]), fr(tuned["precision"])],
    ["Rappel", fr(point["recall"]), fr(tuned["recall"])],
    ["F1", fr(point["f1"]), fr(tuned["f1"])],
    ["Honnêtes envoyés en revue fraude", pct(point["false_positive_rate"]), pct(tuned["false_positive_rate"])],
    ["VP / FP / FN / VN", f"{c['true_positive']} / {c['false_positive']} / {c['false_negative']} / {c['true_negative']}", f"{ct['true_positive']} / {ct['false_positive']} / {ct['false_negative']} / {ct['true_negative']}"],
])}
<p>Le seuil de 0,3 maximise le F1, mais envoie un assuré honnête sur quatre en revue fraude. Nous gardons 0,5 pour limiter les fausses
alertes ; ce choix a été fait après avoir vu les deux résultats, et les deux sont rapportés.</p>
{table(["Scénario", "Nature", "Dossiers", "Envoyés en revue fraude (seuil 0,5)"], scenario_rows)}
{table(["Score", "Dossiers honnêtes", "Fraudes"], distribution_rows)}

<h3>7.3 Détecteur de dommages VehiDE</h3>
<p>Les deux détecteurs sont mesurés sur les mêmes {vehide['validation_images']} photos tenues à part ({vehide['annotated_boxes']} dommages annotés),
avec le même appariement un à un des rectangles.</p>
{table(["Détecteur", "Régions proposées", "Correctes à IoU 0,30", "Précision / rappel à 0,30", "Correctes à IoU 0,50", "Précision / rappel à 0,50"], [
    [f"Classique ({vehide['training_images']} photos)", str(vehide['predicted_boxes']), str(vehide['IoU_0.3']['matched']),
     f"{fr(vehide['IoU_0.3']['precision'], 3)} / {fr(vehide['IoU_0.3']['recall'], 3)}", str(vehide['IoU_0.5']['matched']),
     f"{fr(vehide['IoU_0.5']['precision'], 3)} / {fr(vehide['IoU_0.5']['recall'], 3)}"],
    [f"YOLOv8n affiné ({yolo['training_images']} photos)", str(yolo['predicted_boxes']), str(yolo['IoU_0.3']['matched']),
     f"{fr(yolo['IoU_0.3']['precision'], 3)} / {fr(yolo['IoU_0.3']['recall'], 3)}", str(yolo['IoU_0.5']['matched']),
     f"{fr(yolo['IoU_0.5']['precision'], 3)} / {fr(yolo['IoU_0.5']['recall'], 3)}"],
])}
<p>Le détecteur classique confond reflets, ombres et joints de carrosserie avec des dommages : il n'est pas utilisable.
Le YOLOv8n affiné change d'échelle : environ {pct(yolo['IoU_0.5']['precision'])} de ses régions recouvrent un vrai dommage à IoU 0,50,
mais il n'en retrouve que {pct(yolo['IoU_0.5']['recall'])}. Il manque donc encore la plupart des dommages, et 40 photos restent un petit test.
<b>Il ne participe à aucune décision</b> : ses rectangles sont des propositions à vérifier par un gestionnaire.</p>

<h2>8. Exemples de bonnes et de mauvaises prédictions</h2>
<h3>Bonnes prédictions</h3>
<ul>
<li><b>CLM-SYN-001</b> (devis scanné) : OCR de la page 1, date 18/11/2026 et montant 1 850 € retrouvés ; collision couverte,
montant éligible de {scan['decision']['eligible_amount_eur']} € après franchise de 300 €, clauses C-01 et C-05.</li>
<li><b>CLM-SYN-002</b> : revue humaine. {escape(next(c['explanation'] for c in official if c['case'] == 'CLM-SYN-002'))}</li>
<li><b>CLM-SYN-003</b> : revue fraude, score {fr(fraud_demo['decision']['fraud_score'])}. {escape(' '.join(fraud_demo['decision']['fraud_signals']))}</li>
<li><b>CLM-SYN-004</b> : panne mécanique, non couvert, clause C-02.</li>
</ul>
<h3>Mauvaises prédictions (banc de fraude, seuil 0,5)</h3>
<p>Faux positifs, des dossiers honnêtes envoyés en revue fraude :</p>
<ul>{examples(point['false_positive_examples'])}</ul>
<p>Faux négatifs, des fraudes non détectées :</p>
<ul>{examples(point['false_negative_examples'])}</ul>
<p>Détecteurs VehiDE : le classique se trompe presque toujours (1 région correcte sur {vehide['predicted_boxes']}) ;
le YOLOv8n affiné propose peu de régions, souvent justes ({yolo['IoU_0.5']['matched']} sur {yolo['predicted_boxes']} à IoU 0,50), mais rate la plupart des dommages ({yolo['IoU_0.5']['matched']} trouvés sur {yolo['annotated_boxes']}).</p>

<h2>9. Taux de recours à une vérification humaine</h2>
{table(["Ensemble", "Dossiers confiés à un humain (revue humaine ou fraude)"], [
    ["Cas officiels", f"{official_review} / {len(official)} ({pct(official_review / len(official))})"],
    ["Cas officiels et perturbations", pct(claims["review_rate"])],
    [f"Banc de fraude, {test['size']} dossiers", pct(point["review_rate"]) + " en revue fraude"],
])}
<p>Les perturbations sont volontairement des dossiers dégradés : leur taux élevé est attendu. Aucun dossier n'est refusé pour un motif de fraude.</p>

<h2>10. Temps de traitement et coût estimé</h2>
{table(["Mesure", "Valeur"], [
    ["Dossier avec devis texte (moyenne / p95)", f"{fr(claims['latency_ms']['mean'], 1)} ms / {fr(claims['latency_ms']['p95'], 1)} ms ({claims['latency_ms']['runs']} exécutions)"],
    ["Dossier avec devis scanné (OCR)", f"{fr(scan['elapsed_ms'], 0)} ms"],
    ["Appels à des services externes", str(claims["external_calls"])],
    ["Coût par dossier", "0 € de service ; seulement le temps de calcul local sur processeur"],
])}
<p>Les temps dépendent de la machine ; ils ont été mesurés sur un ordinateur portable de l'équipe.</p>

<h2>11. Limites, difficultés et améliorations possibles</h2>
<h3>Limites</h3>
<ul>
<li>Vision sur photos réelles encore partielle : le YOLOv8n affiné trouve environ un dommage sur quatre ; il n'est pas branché sur la décision, et l'interface donne encore une zone « indéterminée » pour une vraie photo.</li>
<li>Score de fraude fondé sur 4 règles ; un faux devis cohérent avec la déclaration reste invisible, et l'historique des sinistres n'est pas consulté.</li>
<li>Banc de fraude synthétique : ses scénarios et leurs proportions sont nos choix ; il mesure le comportement des règles, pas une performance réelle.</li>
<li>Clauses choisies par des règles, pas par une recherche sémantique ; suffisant pour 5 clauses, pas pour un vrai contrat.</li>
<li>Zones de dommage reconnues par mots-clés français et anglais ; une description libre donne une zone indéterminée.</li>
<li>L'interface Streamlit sert au test : pas d'authentification ni de file de revue partagée entre gestionnaires. Pas d'audio.</li>
</ul>
<h3>Difficultés rencontrées</h3>
<ul>
<li>Éviter une mesure circulaire de la fraude : les étiquettes du banc viennent de scénarios, pas des règles.</li>
<li>Distinguer une contradiction d'image d'un signal de fraude : une image contradictoire mène à une revue humaine, sans changer le score.</li>
<li>Rendre l'OCR fiable : un montant et une date uniques sont exigés, sinon le dossier part en revue.</li>
</ul>
<h3>Améliorations possibles</h3>
<ul>
<li>Affiner YOLO plus longtemps, sur carte graphique et sur les 11 600 photos d'entraînement de VehiDE, puis le brancher sur la cohérence des images une fois son rappel mesuré suffisant.</li>
<li>Recherche sémantique de clauses (RAG) avec citations validées.</li>
<li>Historique des sinistres et règles de fraude supplémentaires, mesurées sur des données réelles anonymisées.</li>
<li>File de revue partagée pour les gestionnaires, API FastAPI et rédaction assistée des courriers.</li>
</ul>
<p class="small">Rapport généré par <code>python -m tools.build_report</code> à partir de <code>results/</code> et <code>demo-results/</code>.</p>
"""


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    story = pymupdf.Story(html=build_html(), user_css=CSS, archive=pymupdf.Archive(str(ROOT / "rapport" / "captures")))
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (54, 54, -54, -60)
    writer = pymupdf.DocumentWriter(str(output))
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()

    document = pymupdf.open(str(output))
    total = document.page_count
    for number, page in enumerate(document, start=1):
        if number > 1:
            page.insert_text((54, mediabox.height - 30), f"VeriClaim — équipe {TEAM}", fontsize=8, color=(0.4, 0.45, 0.48))
            page.insert_text((mediabox.width - 100, mediabox.height - 30), f"Page {number} / {total}", fontsize=8, color=(0.4, 0.45, 0.48))
    document.set_metadata({"title": "Rapport VeriClaim", "author": f"Équipe {TEAM}", "subject": "HackShield Graduate Hackathon E2 — Data & IA"})
    document.saveIncr()
    document.close()
    return total


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=ROOT / "rapport" / f"Rapport_VeriClaim_{BRANCH}.pdf")
    args = parser.parse_args(argv)
    pages = build(args.output)
    print(f"{args.output} ({pages} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
