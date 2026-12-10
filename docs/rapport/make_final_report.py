"""Rapport final VeriClaim (equipe OBORO) -> docs/rapport/VeriClaim_Rapport_Final_OBORO.pdf

    python docs/rapport/make_final_report.py
Images : docs/rapport/img/ (captures de l'application, d'Orange et graphiques de eval/model_comparison/out/).
"""
from __future__ import annotations

from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

HERE = Path(__file__).resolve().parent
IMG = HERE / "img"
OUT = HERE / "VeriClaim_Rapport_Final_OBORO.pdf"

NAVY, BLUE, GREY = colors.HexColor("#0f2a4a"), colors.HexColor("#2f6db3"), colors.HexColor("#5b6470")
ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=18, leading=22, textColor=NAVY, spaceBefore=4, spaceAfter=8)
H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=13, leading=16, textColor=NAVY, spaceBefore=10, spaceAfter=4)
B = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14.2, spaceAfter=5)
S = ParagraphStyle("s", parent=B, fontSize=8.4, leading=11, textColor=colors.HexColor("#333333"))
CAP = ParagraphStyle("cap", parent=S, textColor=GREY, alignment=TA_CENTER, spaceBefore=2, spaceAfter=10)
P = lambda x, st=B: Paragraph(x, st)  # noqa: E731
code = lambda x: f"<font face='Courier' size=8.6>{x}</font>"  # noqa: E731


def img(name, width_mm=180, caption=None, max_h_mm=235):
    p = IMG / name
    iw, ih = ImageReader(str(p)).getSize()
    w = width_mm * mm
    h = w * ih / iw
    if h > max_h_mm * mm:
        h = max_h_mm * mm
        w = h * iw / ih
    parts = [Image(str(p), width=w, height=h)]
    if caption:
        parts.append(P(caption, CAP))
    return KeepTogether(parts)


def grid(names, cols, total_w_mm=178, caption=None, max_h_mm=70):
    """Plusieurs captures cote a cote (memes largeurs de colonne)."""
    cw = total_w_mm / cols
    cells = []
    for n in names:
        iw, ih = ImageReader(str(IMG / n)).getSize()
        w = (cw - 3) * mm
        h = w * ih / iw
        if h > max_h_mm * mm:
            h = max_h_mm * mm
            w = h * iw / ih
        cells.append(Image(str(IMG / n), width=w, height=h))
    rows = [cells[i:i + cols] + [""] * (cols - len(cells[i:i + cols])) for i in range(0, len(cells), cols)]
    t = Table(rows, colWidths=[cw * mm] * cols)
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    parts = [t]
    if caption:
        parts.append(P(caption, CAP))
    return KeepTogether(parts)


def table(rows, widths, head=True, small=True):
    st = S if small else B
    data = [[c if not isinstance(c, str) else P(c, st) for c in r] for r in rows]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if head else 0)
    style = [("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#c9d1db")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if head:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe7f0"))]
    t.setStyle(TableStyle(style))
    return t


def architecture():
    d = Drawing(180 * mm, 98 * mm)
    W = 180 * mm

    def box(x, y, w, h, title, sub="", fill="#eef3f9", stroke=BLUE):
        d.add(Rect(x, y, w, h, rx=5, ry=5, fillColor=colors.HexColor(fill), strokeColor=stroke, strokeWidth=1))
        d.add(String(x + w / 2, y + h - 13, title, fontName="Helvetica-Bold", fontSize=8.2, textAnchor="middle",
                     fillColor=NAVY))
        for i, line in enumerate(sub.split("|") if sub else []):
            d.add(String(x + w / 2, y + h - 25 - 10 * i, line, fontName="Helvetica", fontSize=7, textAnchor="middle",
                         fillColor=colors.HexColor("#333333")))

    def arrow(x1, y1, x2, y2):
        d.add(Line(x1, y1, x2, y2, strokeColor=GREY, strokeWidth=1))
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        p = [x2, y2, x2 - 6 * math.cos(a - .4), y2 - 6 * math.sin(a - .4), x2 - 6 * math.cos(a + .4), y2 - 6 * math.sin(a + .4)]
        d.add(Polygon(p, fillColor=GREY, strokeColor=GREY))

    top = 98 * mm
    box(0, top - 70, 92, 60, "1. Dépôt", "formulaire web|pièces + photos|CAPTCHA, contrôles", "#f6f7f9", GREY)
    box(108, top - 70, 104, 60, "2. Validation", "format, taille, magic bytes|classification devis|(XLM-RoBERTa)")
    arrow(92, top - 40, 108, top - 40)
    # specialists
    sx, sw, sh = 230, 92, 30
    names = [("Formulaire", "routage zero-shot"), ("Police", "période, garanties"), ("Documents", "OCR, constat, devis"),
             ("Photos", "YOLO11m + pièces"), ("Audio", "Whisper / texte")]
    for i, (n, sub) in enumerate(names):
        y = top - 12 - (i + 1) * (sh + 4)
        box(sx, y, sw, sh, n, sub, "#fff6e8", colors.HexColor("#e8a33a"))
        arrow(212, top - 40, sx, y + sh / 2)
    d.add(String(sx + sw / 2, top - 8, "3. Spécialistes en parallèle", fontName="Helvetica-Bold", fontSize=7.5,
                 textAnchor="middle", fillColor=colors.HexColor("#b06d00")))
    ex = 345
    box(ex, top - 120, 110, 70, "4. EvidenceStore", "preuves avec evidence_id|+ constats de cohérence|+ photos réutilisées", "#e9f6ee", colors.HexColor("#1e8e3e"))
    for i in range(5):
        y = top - 12 - (i + 1) * (sh + 4) + sh / 2
        arrow(sx + sw, y, ex, top - 85)
    box(ex + 125, top - 70, 105, 60, "5. Fraude + RAG", "noisy-OR + TabPFN|clauses : BM25+TF-IDF", "#eef3f9")
    box(ex + 125, top - 150, 105, 64, "6. Arbitre aveugle", "ne voit QUE le store|règles R0-R6", "#fdecea", colors.HexColor("#c5221f"))
    arrow(ex + 110, top - 80, ex + 125, top - 45)
    arrow(ex + 177, top - 70, ex + 177, top - 86)
    box(ex + 125, top - 235, 105, 70, "7. Contrôle des citations", "rejet puis 1 régénération|sinon revue humaine", "#eef3f9")
    arrow(ex + 177, top - 150, ex + 177, top - 165)
    box(220, top - 270, 118, 64, "8. Sorties", "décision + lettre|PDF du dossier|base SQLite", "#e9f6ee", colors.HexColor("#1e8e3e"))
    arrow(ex + 125, top - 205, 338, top - 240)
    box(40, top - 270, 140, 64, "9. Revue humaine", "gestionnaire (jeton)|décision ajoutée,|jamais écrasée", "#f6f7f9", GREY)
    arrow(220, top - 238, 180, top - 238)
    d.scale(W / 585, W / 585)
    return d


def deco(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    if doc.page > 1:
        canvas.drawString(15 * mm, 9 * mm, "VeriClaim - équipe OBORO - AXA HackShield 2026 - données synthétiques")
        canvas.drawRightString(195 * mm, 9 * mm, f"{doc.page}")
    canvas.restoreState()


f = []
# ------------------------------------------------------------------ cover
f += [Spacer(1, 45 * mm),
      P("<font size=30 color='#0f2a4a'><b>VeriClaim</b></font>", ParagraphStyle("c", parent=B, leading=36)),
      Spacer(1, 4 * mm),
      P("<font size=14 color='#2f6db3'>Vérifier un dossier de sinistre auto, décider avec des preuves, et laisser "
        "l'humain trancher quand il le faut</font>", ParagraphStyle("c2", parent=B, leading=19)),
      Spacer(1, 14 * mm),
      P("<b>AXA HackShield 2026</b> - Graduate Hackathon, défi Data &amp; IA"),
      P("<b>Équipe OBORO</b> : Amine Aheddar, Hajar"),
      P("Rapport final - 10 décembre 2026"),
      Spacer(1, 30 * mm),
      P("Toutes les données utilisées dans ce projet sont synthétiques. Aucune donnée client, aucune clé d'API "
        "et aucun service cloud : tout tourne sur un PC.", S),
      PageBreak()]

# ------------------------------------------------------------------ sommaire
f += [P("Sommaire", H1)]
toc = ["1. Le problème, et ce que nous avons construit", "2. Démarche et architecture", "3. Choix techniques",
       "4. Organisation du code", "5. Tests et validation", "6. Performances et comparaison des modèles",
       "7. Démonstration en captures d'écran", "8. Limites et améliorations", "9. Conformité au kit du défi",
       "Annexe : lancer le projet"]
f += [P(x) for x in toc]
f += [Spacer(1, 6),
      P("<b>En une phrase.</b> VeriClaim lit toutes les pièces d'un dossier de sinistre auto (formulaire, devis, "
        "constat amiable, contrat, carte grise, photos, déclaration orale), range chaque fait trouvé dans un registre de "
        "preuves, puis un arbitre qui ne voit que ce registre propose une décision. Chaque phrase de cette décision cite "
        "ses preuves, et le dossier part chez un gestionnaire dès qu'une pièce manque, qu'un document contredit un autre "
        "ou qu'un risque de fraude apparaît."),
      PageBreak()]

# ------------------------------------------------------------------ 1
f += [P("1. Le problème, et ce que nous avons construit", H1),
      P("Un gestionnaire de sinistres passe une bonne partie de sa journée à recouper des documents : la date du constat "
        "correspond-elle à celle du formulaire ? Le devis porte-t-il sur la zone qu'on voit sur la photo ? L'immatriculation "
        "est-elle la même partout ? Ces vérifications sont répétitives, mais une erreur coûte cher, dans les deux sens : "
        "payer un dossier frauduleux, ou soupçonner à tort un assuré honnête."),
      P("Le défi demandait un système qui automatise ce recoupement sans devenir une boîte noire. Nous avons pris trois "
        "engagements dès le départ, et toute l'architecture en découle :"),
      P("&bull; <b>Pas de décision sans preuve.</b> Toute affirmation de la décision renvoie à un identifiant de preuve "
        "(" + code("evidence_id") + ") ou à une clause du contrat. Une citation inventée fait rejeter la sortie."),
      P("&bull; <b>L'arbitre ne voit pas les pièces brutes.</b> Il travaille uniquement sur le registre de preuves. "
        "Un test coupe l'accès aux fichiers pendant qu'il décide."),
      P("&bull; <b>Un signal de fraude n'est pas une preuve de fraude.</b> Un score élevé envoie le dossier en revue, "
        "jamais vers un refus automatique. Une pièce manquante n'est jamais comptée comme un indice de fraude."),
      P("Le résultat est une application web locale : on dépose un dossier, on obtient en quelques secondes un rapport "
        "de vérification (score sur 100 et statut), une décision citée, un score de fraude expliqué ligne par ligne, un "
        "projet de lettre et un PDF complet. Chaque dossier est enregistré dans une base locale qu'un gestionnaire peut "
        "rouvrir."),
      PageBreak()]

# ------------------------------------------------------------------ 2
f += [P("2. Démarche et architecture", H1),
      P("Nous sommes partis du dossier lui-même et non d'un modèle. Un dossier, c'est une pile de pièces hétérogènes ; "
        "chacune a son spécialiste, et les spécialistes ne décident rien. Ils déposent des faits datés et sourcés dans un "
        "registre commun, l'<b>EvidenceStore</b>, dont le schéma JSON est celui fourni par le kit. Ensuite seulement, du "
        "code déterministe compare les faits entre eux, calcule le risque, retrouve les clauses du contrat et laisse "
        "l'arbitre conclure."),
      architecture(),
      P("Schéma 1 : le parcours d'un dossier, du dépôt à la revue humaine.", CAP),
      table([["Étape", "Ce qui se passe", "Fichier"],
             ["Validation", "Extension, taille, signature réelle du fichier (un .exe renommé en .jpg est refusé), CAPTCHA, "
              "limite de débit. Le devis est classé par XLM-RoBERTa : un ticket de restaurant n'est pas un devis.",
              code("ingest.py, doc_classifier.py, web/app.py")],
             ["Spécialistes", "Cinq agents en parallèle : formulaire (avec routage zero-shot du type de sinistre), police, "
              "documents (OCR et lecture de la mise en page du constat), photos (dommages, pièces, gravité, coût), audio.",
              code("agents.py, constat_ocr.py, vision.py, audio.py, routing.py")],
             ["Cohérence", "Une quarantaine de contrôles croisés : dates, zones de choc, montants, immatriculations, "
              "marque, franchise, barème CID, photos déjà déposées dans un autre dossier.",
              code("consistency.py, verification.py, duplicates.py")],
             ["Fraude", "Score noisy-OR explicable : chaque contradiction a un poids et cite ses preuves. TabPFN donne un "
              "second avis qui peut ajouter un signal, jamais en retirer.", code("fraud.py, fraud_ml.py")],
             ["Contrat", "Recherche hybride des clauses (BM25 + TF-IDF fusionnés par RRF). Seules les clauses retrouvées "
              "peuvent être citées.", code("contract_rag.py")],
             ["Arbitre", "Règles R0 à R6 dans un ordre fixe : police introuvable, exclusion, hors période, pièce "
              "manquante, fraude, ambiguïté, puis couverture avec franchise.", code("arbiter.py")],
             ["Citations", "Chaque citation doit exister dans le store et soutenir ce qu'elle prétend soutenir. Sinon la "
              "sortie est rejetée, régénérée une fois sans les citations fausses, et part en revue si ça ne suffit pas.",
              code("citations.py")],
             ["Sorties", "Décision au schéma du kit, lettre, PDF du dossier, enregistrement en base SQLite.",
              code("letter.py, report_pdf.py, storage.py")]],
            [24, 112, 46]),
      PageBreak()]

# ------------------------------------------------------------------ 3
f += [P("3. Choix techniques", H1),
      P("Notre règle pour choisir un outil a été simple : il doit tourner sur le PC portable du jury, sans GPU, sans clé "
        "d'API, et son erreur doit être visible. Quand un modèle n'est pas installé, l'application le dit et continue "
        "avec ce qui reste."),
      table([["Besoin", "Notre choix", "Pourquoi", "Ce que nous avons écarté"],
             ["Orchestration", "Code Python déterministe + ThreadPoolExecutor",
              "Le même dossier donne toujours la même décision ; testable ligne par ligne.",
              "Un LLM coordinateur : non reproductible, difficile à auditer."],
             ["Lire le constat amiable", "RapidOCR (ONNX) + lecture de la mise en page (ancres, lignes des cases, encre bleue)",
              "Installé par pip, pas de binaire. Lit date, heure, véhicules, cases cochées, signatures.",
              "Un modèle vision-langage de 8 milliards de paramètres : exige un GPU (gardé en option)."],
             ["Classer le devis", "XLM-RoBERTa CompanyDocs (local)",
              "Multilingue, rapide sur CPU (environ 0,6 s), refuse les documents hors sujet.",
              "Des mots-clés seuls : trop faciles à tromper."],
             ["Dommages sur photo", "YOLO11m fine-tuné CarDD (shanexf) + YOLO11n pièces + règles d'AutoScan",
              "mAP50 de validation 0,92 ; la pièce touchée vient du masque de segmentation.",
              "Détection seule sans pièces : on ne saurait pas où est le choc."],
             ["Score de fraude", "Noisy-OR à poids explicites + TabPFN v2 en second avis",
              "Explicable par construction ; TabPFN est le meilleur modèle appris quand on a peu d'exemples (section 6).",
              "Un modèle appris seul : opaque, et nous n'avons pas d'étiquettes de fraude réelles."],
             ["Retrouver les clauses", "BM25 + TF-IDF caractères, fusion RRF ; dense en option",
              "Cinq clauses courtes : le lexical suffit et reste explicable.",
              "Une base vectorielle : surdimensionnée ici."],
             ["Audio", "faster-whisper local, ou transcription .txt jointe",
              "La déclaration orale est comparée au formulaire (date, côté du choc).", "Une API de transcription cloud."],
             ["Rapport et stockage", "ReportLab (PDF) ; SQLite",
              "Zéro serveur à installer ; la base tient dans un seul fichier.", "PostgreSQL : inutile pour un prototype local."]],
            [27, 45, 58, 52]),
      PageBreak()]

# ------------------------------------------------------------------ 4
f += [P("4. Organisation du code", H1),
      P("Le dépôt sépare nettement le moteur (" + code("vericlaim/") + "), l'interface web (" + code("web/") + "), les "
        "tests et l'évaluation. Le moteur ne dépend pas de l'interface : la ligne de commande et les tests l'appellent "
        "directement."),
      table([["Dossier", "Contenu"],
             [code("vericlaim/"), "Le moteur : 34 modules, environ 7 000 lignes. Un module par responsabilité (ingestion, "
              "agents, OCR, vision, cohérence, fraude, contrat, arbitre, citations, PDF, stockage)."],
             [code("web/"), "API FastAPI (en-têtes de sécurité, CSP stricte, CAPTCHA, jeton reviewer) et interface HTML/JS "
              "sans framework, avec quatre onglets : nouveau sinistre, demo, revue humaine, dossiers enregistrés."],
             [code("contracts/"), "Schémas JSON de l'EvidenceStore (celui du kit, non modifié) et de la décision."],
             [code("tests/"), "13 fichiers, 118 tests pytest : arbitre aveugle, citations, API, perturbations, "
              "vision, documents, base de données, fonctions v4."],
             [code("eval/"), "Évaluation chiffrée (dev + holdout), kit de test, comparaison des modèles de fraude en "
              "Python et dans Orange (" + code("eval/model_comparison/") + ")."],
             [code("data/"), "Données synthétiques du kit, table d'entraînement synthétique de la fraude."],
             [code("docs/"), "Conformité au kit, décisions de conception, sécurité, ce rapport."],
             [code("scripts/"), "Téléchargement des modèles (seule étape en ligne) et lancement du serveur HTTPS."]],
            [32, 150]),
      Spacer(1, 6),
      P("Quelques conventions qui ont tenu tout au long du projet : les identifiants de preuves suivent le motif "
        + code("ev-[a-z0-9-]+") + " imposé par le schéma ; aucun module de l'arbitre n'importe de quoi lire un fichier (un "
        "test le vérifie dans le code source) ; les poids des modèles, la base et les fichiers déposés sont exclus de Git ; "
        "chaque chemin et chaque seuil se règle par variable d'environnement (" + code(".env.example") + ")."),
      PageBreak()]

# ------------------------------------------------------------------ 5
f += [P("5. Tests et validation", H1),
      P("Nous avons validé le système à quatre niveaux, du plus petit au plus proche d'un vrai usage."),
      P("<b>Tests automatiques.</b> La suite pytest passe en entier (118 tests, dont 5 ignorés quand un modèle "
        "optionnel est absent). Elle couvre notamment l'arbitre avec les fichiers supprimés et " + code("open()") +
        " bloqué, les citations inventées, l'upload d'un exécutable déguisé, le CAPTCHA à usage unique, la limite de débit, "
        "la détection d'une photo réutilisée et l'enregistrement complet d'un dossier en base."),
      P("<b>Cas officiels et holdout.</b> Les 4 cas du kit servent au développement ; 12 cas supplémentaires écrits à "
        "part servent de contrôle. Mesures produites par " + code("python eval/run_eval.py") + " avec les modèles réels :"),
      table([["Mesure", "Dev (4 cas)", "Holdout (12 cas)"],
             ["Bonne décision / bonne route", "4/4 - 4/4", "12/12 - 12/12"],
             ["Décisions sans citation valide", "0", "0"],
             ["Citations qui existent dans le store", "24/24", "64/64"],
             ["Preuves qui soutiennent vraiment ce qu'elles citent", "18/18", "45/45"],
             ["Revue fraude : précision / rappel", "1,0 / 1,0", "1,0 / 1,0 (3 fraudes sur 12)"],
             ["Erreurs de schéma", "0", "0"],
             ["Latence moyenne / p95", "67 ms / 95 ms", "153 ms / 380 ms"]],
            [80, 50, 52]),
      Spacer(1, 4),
      P("Un point d'honnêteté : au premier passage, le holdout a donné 11/12. Un devis scanné en PNG était pris pour une "
        "photo. Nous avons corrigé la détection, donc ce cas n'est plus aveugle, et nous le signalons dans le rapport "
        "d'évaluation."),
      P("<b>Dossiers dégradés.</b> Six perturbations sur le cas CLM-SYN-001 : devis supprimé, date déplacée après le "
        "devis, date hors période, PDF corrompu, photo floue, ticket de restaurant à la place du devis. Les six sont "
        "routées comme attendu, chacune avec une explication lisible, et l'état du dossier est conservé en base même en "
        "cas d'échec. Quatre sorties d'arbitre falsifiées (preuve inventée, clause inventée, preuve qui ne soutient pas, "
        "aucune citation) sont toutes rejetées ; deux sont régénérées proprement, les deux autres partent en revue humaine."),
      P("<b>Kit de test réel.</b> Deux dossiers complets avec de vraies images (photo, constat scanné, devis PDF, carte "
        "grise, contrat, déclaration orale). Le dossier correct obtient 98,5/100, statut VÉRIFIÉ, et il est couvert "
        "automatiquement avec la franchise déduite (3 780 EUR). Le dossier truqué obtient 48,5/100, RISQUE ÉLEVÉ, avec un "
        "score de fraude de 0,98 : devis antérieur à l'accident, montant gonflé, zone de choc opposée, immatriculations "
        "différentes, et une déclaration orale qui donne une autre date et parle de l'arrière."),
      PageBreak()]

# ------------------------------------------------------------------ 6
f += [P("6. Performances et comparaison des modèles", H1),
      P("<b>Temps de réponse.</b> Sur CPU, un dossier synthétique est traité en 70 à 400 ms. Un dossier complet avec "
        "photo, constat scanné et devis PDF prend 4 à 8 secondes, surtout à cause de l'OCR et de la vision (environ "
        "0,5 s par photo pour les dommages et les pièces). La génération du PDF ajoute moins d'une demi-seconde. Le coût "
        "par dossier est nul : aucune API payante."),
      P("<b>Vision sur 50 vraies photos.</b> 42 photos sur 50 ont au moins un dommage détecté, et 97 détections sur 119 "
        "sont rattachées à une pièce précise grâce au masque de segmentation. Les 50 copies floutées sont toutes "
        "signalées comme inexploitables. Nous n'avions pas de vérité terrain des dommages sur ces photos : nous ne "
        "prétendons donc pas de précision ni de rappel de détection."),
      P("<b>Classification des documents.</b> Sur 21 documents, aucun document hors sujet n'est accepté (11/11 rejetés) "
        "et aucun devis n'est rejeté à tort ; 3 devis sur 10 sont envoyés en vérification manuelle par prudence."),
      P("Comparaison du modèle de fraude dans Orange Data Mining", H2),
      P("Nous avons voulu savoir si notre score de fraude tenait face aux modèles classiques. Le workflow Orange "
        "ci-dessous charge 600 dossiers d'entraînement et 2 000 nouveaux dossiers jamais vus, branche nos trois "
        "variantes (règles, modèle appris, hybride déployé) sous forme de widgets Python Script à côté de sept learners "
        "Orange, puis compare tout le monde en validation croisée et sur le jeu de test. Toutes les captures de cette "
        "partie viennent de notre propre exécution du fichier " + code("vericlaim_model_comparison.ows") + "."),
      img("orange_canvas.png", 178, "Capture O1 : le workflow Orange complet, tel qu'ouvert sur notre poste."),
      P("<b>Nos modèles dans Orange.</b> Chaque widget Python Script importe le code de VeriClaim "
        "(" + code("orange_learners.py") + ") et le transforme en learner Orange. Ainsi, Orange évalue exactement le "
        "même score que celui que l'application calcule en production, et non une copie réécrite à la main."),
      grid(["o_script_rules.png", "o_script_tabpfn.png", "o_script_hybrid.png"], 3, max_h_mm=48,
           caption="Capture O2 : les trois widgets Python Script : règles (noisy-OR), modèle appris, hybride déployé."),
      P("Un point à dire franchement : le Python embarqué d'Orange sur notre poste n'avait pas la librairie TabPFN. "
        "Le widget a donc basculé automatiquement sur un HistGradientBoosting, et son nom l'indique "
        "(« HistGB, TabPFN absent »). Dans les captures Orange, « ML » et « hybride » désignent donc la version "
        "HistGB. Les chiffres TabPFN plus bas viennent du script Python " + code("compare_models.py") + ", qui l'avait."),
      grid(["o_lr.png", "o_rf.png", "o_gb.png", "o_knn.png", "o_nb.png", "o_svm.png", "o_tree.png"], 4, max_h_mm=52,
           caption="Capture O3 : réglages des sept learners de référence (régression logistique, random forest "
                   "300 arbres, gradient boosting, kNN k = 15, Naive Bayes, SVM, arbre de profondeur 5)."),
      CondPageBreak(150 * mm),
      P("Résultats dans Orange", H2),
      img("o_ts_cv.png", 165, "Capture O4 : Test and Score en validation croisée à 10 plis sur les 600 dossiers. "
          "En bas, la matrice de comparaison indique la probabilité qu'un modèle ait une meilleure AUC qu'un autre.",
          max_h_mm=120),
      P("En validation croisée, l'hybride (règles + HistGB) obtient la meilleure AUC d'Orange, <b>0,878</b>, devant "
        "les règles seules (0,869), Naive Bayes (0,868) et la régression logistique (0,863). La matrice de comparaison "
        "lui donne entre 0,66 et 0,98 de probabilité d'être meilleur que chacun des autres. C'est encourageant, sans "
        "être une victoire nette face aux deux ou trois meilleurs."),
      img("o_ts_test.png", 165, "Capture O5 : Test and Score sur les 2 000 dossiers indépendants (modèles appris sur "
          "les 600).", max_h_mm=120),
      table([["Modèle (exécution Orange)", "AUC validation croisée", "AUC test indépendant"],
             ["<b>Hybride VeriClaim (règles + HistGB)</b>", "<b>0,878</b>", "0,869"],
             ["<b>Règles VeriClaim seules (0 étiquette)</b>", "0,869", "0,863"],
             ["<b>Modèle appris VeriClaim (HistGB)</b>", "0,841", "0,863"],
             ["Naive Bayes", "0,868", "<b>0,878</b>"],
             ["Régression logistique", "0,863", "0,872"],
             ["Gradient boosting", "0,841", "0,869"],
             ["SVM", "0,846", "0,864"],
             ["Arbre de décision", "0,813", "0,860"],
             ["Random forest", "0,825", "0,857"],
             ["kNN", "0,849", "0,851"],
             ["Réseau de neurones (MLP 32-16)*", "0,798", "0,828"]],
            [86, 45, 45]),
      P("Tableau : valeurs relevées dans les deux widgets Test and Score ci-dessus. * Le widget Neural Network a été "
        "ajouté au workflow après ces captures ; ses valeurs viennent de " + code("orange_compare.py") + ".", CAP),
      grid(["o_roc_cv.png", "o_roc_test.png"], 2, max_h_mm=70,
           caption="Capture O6 : courbes ROC d'Orange, cible « fraude », en validation croisée (à gauche) et sur le "
                   "test indépendant (à droite)."),
      grid(["o_conf_cv.png", "o_conf_test.png"], 2, max_h_mm=55,
           caption="Capture O7 : matrices de confusion des règles VeriClaim. Validation croisée : 20 fausses alertes "
                   "sur 445 dossiers légitimes. Test : 54 fausses alertes sur 1 473 légitimes et 286 fraudes trouvées "
                   "sur 527."),
      P("Les règles sont donc prudentes : elles déclenchent rarement à tort (environ 4 % des dossiers sains), mais "
        "laissent passer à peu près une fraude sur deux quand elle ne laisse aucune contradiction visible dans le "
        "dossier. C'est le rôle du second avis appris de rattraper une partie de ces cas."),
      CondPageBreak(150 * mm),
      P("Ce que montrent les données", H2),
      P("Nous avons aussi branché quelques widgets de visualisation sur les mêmes données, pour vérifier que les "
        "signaux de VeriClaim séparent bien fraude et dossiers sains, et pas seulement en moyenne."),
      grid(["o_box_train.png", "o_box_test.png"], 2, max_h_mm=60,
           caption="Capture O8 : Box Plot, décision des règles selon la vraie étiquette. Une fraude sur deux est "
                   "signalée contre environ 4 % des dossiers sains ; l'écart est très significatif "
                   "(χ² = 173 sur l'entraînement, 701 sur le test)."),
      grid(["o_line_train.png", "o_line_test.png"], 2, max_h_mm=60,
           caption="Capture O9 : Line Plot, moyenne de chaque signal pour les fraudes (bleu) et les dossiers sains "
                   "(rouge). Les contradictions de gravité moyenne, d'écart de montant et de zone de choc sont "
                   "nettement plus fréquentes dans les fraudes ; l'indice tiré du récit l'est beaucoup moins."),
      grid(["o_mosaic_train.png", "o_mosaic_test.png"], 2, max_h_mm=65,
           caption="Capture O10 : Mosaic Display, nombre de contradictions graves (axe horizontal) et moyennes "
                   "(axe vertical). Dès qu'un dossier a une contradiction grave, la part de fraude (bleu) devient "
                   "majoritaire."),
      grid(["o_linproj_train.png", "o_linproj_test.png"], 2, max_h_mm=60,
           caption="Capture O11 : Linear Projection sur les trois compteurs de contradictions. Les points sont des "
                   "valeurs entières qui se superposent ; on voit surtout que les combinaisons éloignées du centre "
                   "sont presque toutes des fraudes."),
      P("Comparaison complète en Python", H2),
      P("Le même protocole a été rejoué en Python avec TabPFN réellement installé. Les résultats sont du même ordre."),
      img("roc_synthetic.png", 125, "Figure 1 : courbes ROC sur les 2 000 dossiers jamais vus (nos modèles en traits épais)."),
      KeepTogether([table([["Modèle", "AUC", "Précision", "Rappel", "F1"],
             ["Régression logistique", "0,872", "0,85", "0,62", "0,72"],
             ["<b>TabPFN v2 (VeriClaim)</b>", "<b>0,871</b>", "0,83", "0,61", "0,71"],
             ["Gradient boosting", "0,869", "0,79", "0,63", "0,70"],
             ["<b>Hybride déployé (règles + TabPFN)</b>", "<b>0,868</b>", "0,84", "0,62", "0,71"],
             ["Naive Bayes", "0,865", "0,70", "0,75", "0,72"],
             ["<b>Règles VeriClaim seules</b>", "<b>0,863</b>", "0,84", "0,54", "0,66"],
             ["kNN", "0,851", "0,89", "0,48", "0,63"],
             ["Random forest", "0,843", "0,79", "0,60", "0,68"],
             ["SVM", "0,834", "0,82", "0,60", "0,69"],
             ["Arbre de décision", "0,816", "0,83", "0,50", "0,63"],
             ["Réseau de neurones (MLP 32-16)", "0,818", "0,64", "0,63", "0,64"]],
            [76, 26, 26, 26, 26]),
                    P("Tableau : script " + code("compare_models.py") + ", test indépendant, seuil 0,5 (le seuil de revue fraude du "
        "pipeline). Les petites différences avec Orange viennent des réglages par défaut (Naive Bayes discrétisé, "
        "profondeur de l'arbre) et du remplacement de TabPFN par HistGB dans Orange.", CAP)]),
      P("Lu honnêtement, Orange et Python disent la même chose : <b>tous les bons modèles se valent à 600 exemples</b>. "
        "Les écarts d'AUC (environ 0,01) sont plus petits que la variation d'un pli de validation croisée à l'autre "
        "(environ 0,03). Nous ne présentons donc pas notre modèle comme le plus précis. Son intérêt est ailleurs, et la "
        "figure suivante le montre."),
      P("Nous avons aussi essayé un réseau de neurones (MLP à deux couches cachées de 32 et 16 neurones). Il arrive "
        "dernier : 0,818 sur le test en Python, 0,828 dans Orange, et seulement 0,68 avec 20 dossiers étiquetés. Les "
        "11 variables sont des compteurs et des indicateurs presque additifs, et 600 exemples ne suffisent pas à un "
        "réseau de neurones pour battre une régression logistique. Nous ne l'utilisons donc pas dans l'application."),
      img("learning_curve_synthetic.png", 150, "Figure 2 : AUC selon le nombre de dossiers étiquetés disponibles pour apprendre."),
      P("Un assureur qui lance un produit n'a pas 600 fraudes étiquetées ; il en a quelques dizaines, ou aucune. Avec "
        "<b>zéro étiquette</b>, nos règles atteignent déjà 0,863. Avec <b>20 dossiers étiquetés</b>, TabPFN atteint 0,79 "
        "quand la régression logistique est à 0,71 et le gradient boosting à 0,67. Le modèle hybride combine les deux : "
        "les règles donnent l'explication et la stabilité, le modèle appris rattrape une partie des fraudes que les "
        "règles laissent passer (rappel de 0,54 à 0,62 à précision égale)."),
      P("<b>Limite de cette comparaison.</b> Les étiquettes de fraude sont synthétiques et le générateur a été écrit par "
        "l'équipe : ces chiffres décrivent le comportement sur ce générateur, pas la détection de fraude réelle. Le script "
        + code("compare_models.py --kaggle") + " accepte le jeu public Kaggle <i>Vehicle Insurance Claim Fraud</i> pour "
        "une mesure sur données réelles ; nous n'avons pas pu le télécharger dans notre environnement.", S),
      PageBreak()]

# ------------------------------------------------------------------ 7
f += [P("7. Démonstration en captures d'écran", H1),
      P("Les captures suivantes viennent de l'application lancée en local, avec les deux dossiers du kit de test et un "
        "troisième dossier construit pour montrer la détection de photo réutilisée. Dans notre environnement de "
        "capture, les poids de vision étaient remplacés par un modèle générique : les libellés des détections sur les "
        "photos ne sont donc pas montrés ici."),
      img("c_form.png", 165, "Capture 1 : le formulaire de dépôt. Une photo suffit ; les autres pièces sont optionnelles mais "
          "chaque pièce manquante est signalée."),
      img("c_ok_verif.png", 170, "Capture 2 : dossier correct. Rapport de vérification 98,5/100, statut VÉRIFIÉ, barème CID "
          "proposé, franchise contrôlée, bouton de téléchargement du PDF."),
      img("c_ok_decision.png", 170, "Capture 3 : dossier correct. Couvert, route automatique, 3 780 EUR après franchise ; "
          "les dix citations sont valides."),
      img("c_faux_decision.png", 170, "Capture 4 : dossier truqué. Revue fraude avec un score de 0,98 ; chaque ligne du "
          "score est une contradiction citée, et le second avis TabPFN est affiché à part.", max_h_mm=200),
      img("c_faux_audio.png", 170, "Capture 5 : déclaration orale du dossier truqué, comparée au formulaire (date et côté du "
          "choc différents), et constats de cohérence.", max_h_mm=200),
      img("c_reused.png", 170, "Capture 6 : la même photo déposée pour un autre accident est repérée (empreinte sha256 et "
          "dHash, qui résiste au redimensionnement)."),
      img("c_db.png", 170, "Capture 7 : la base des dossiers et son tableau de bord. Chaque dossier garde ses pièces, sa "
          "décision, son PDF et ses revues.", max_h_mm=220),
      img("c_dbopen.png", 170, "Capture 8 : un dossier rouvert depuis la base, avec ses pièces téléchargeables."),
      img("c_eval.png", 170, "Capture 9 : le résumé de l'évaluation dans l'onglet Démo, avec le rapport d'évaluation en PDF."),
      PageBreak()]

# ------------------------------------------------------------------ 8
f += [P("8. Limites et améliorations", H1),
      P("Ce que le prototype ne sait pas encore faire, ou ne mesure pas encore :", B),
      table([["Limite", "Pourquoi c'est important", "Ce que nous ferions ensuite"],
             ["Étiquettes de fraude synthétiques", "Les chiffres de fraude ne prouvent rien sur des dossiers réels.",
              "Rejouer la comparaison sur un historique AXA anonymisé ; recalibrer les poids du score."],
             ["Pas de vérité terrain des dommages", "Précision et rappel de la détection sur photo non mesurés.",
              "Annoter 200 photos (pièce + type de dommage) et publier la mesure."],
             ["Holdout écrit par l'équipe", "Biais possible : nous connaissions les règles en écrivant les cas.",
              "Faire écrire des cas par une personne extérieure à l'équipe."],
             ["Lecture du constat fragile sur les cases cochées", "Une croix au crayon noir ou mal alignée peut être manquée.",
              "Le barème reste une proposition à confirmer ; option Qwen3-VL sur GPU déjà branchée."],
             ["Contrôle 'même véhicule' par la couleur", "Échoue sur les voitures blanches, grises ou noires.",
              "Lire la plaque sur la photo et la comparer à la carte grise."],
             ["Un seul contrat synthétique, auto uniquement", "Les autres types de sinistre partent tous en revue.",
              "Ajouter les contrats habitation et santé ; le routage zero-shot est déjà en place."],
             ["Prototype local", "Pas d'authentification complète ni de chiffrement de la base.",
              "Comptes gestionnaires, chiffrement au repos, journal d'audit signé."]],
            [42, 62, 78]),
      Spacer(1, 6),
      P("Pistes d'évolution produit : enregistrer la déclaration vocale directement dans le navigateur ; poser des "
        "questions en langage naturel sur un dossier avec des réponses citées ; rechercher les dossiers similaires (même "
        "plaque, même garage, même tiers) pour repérer les fraudes organisées ; brancher un suivi de production des "
        "décisions pour détecter une dérive du taux de revue."),
      PageBreak()]

# ------------------------------------------------------------------ 9
f += [P("9. Conformité au kit du défi", H1),
      P("Le détail exigence par exigence est dans " + code("docs/CONFORMITE.md") + ". En résumé :"),
      table([["Exigence du kit", "Où c'est fait"],
             ["Données synthétiques uniquement, aucun secret", code(".gitignore, .env.example") + " ; aucune donnée réelle"],
             ["Au moins deux modalités", "Formulaire, documents (PDF, scans, texte), photos, audio"],
             ["L'arbitre ne lit que l'EvidenceStore", code("arbiter.py") + " sans E/S ; " + code("tests/test_arbiter_blind.py")],
             ["Toute décision cite des preuves existantes", code("citations.py") + " ; 0 décision sans citation valide"],
             ["Sortie invalide rejetée puis régénérée", code("citations.regenerate") + " ; statut " + code("citation_invalid")],
             ["Pièce manquante, contradiction, sortie invalide", "6 perturbations mesurées, 4 falsifications rejetées"],
             ["Score de fraude explicable, jamais une preuve", code("fraud.py") + " ; route revue fraude, clause C-04"],
             ["Portail de revue humaine", "Onglets Revue humaine et Dossiers enregistrés, jeton reviewer"],
             ["Évaluation chiffrée, latence, coût, limites", code("results/eval/") + ", sections 5, 6 et 8 de ce rapport"],
             ["Orchestration parallèle, routage zero-shot, RAG hybride", code("pipeline.py, routing.py, contract_rag.py")]],
            [70, 112]),
      Spacer(1, 6),
      P("Reste à la charge de l'équipe : la présentation orale de 5 à 8 minutes et le dépôt de la branche sur le dépôt "
        "des organisateurs."),
      P("Annexe : lancer le projet", H2),
      P("Python 3.12 recommandé. Après avoir dézippé, se placer <b>dans le dossier qui contient requirements.txt</b> :"),
      P(code("cd vericlaim") + "<br/>" + code("python -m venv venv") + "<br/>" + code("venv\\Scripts\\activate") + "<br/>" +
        code("pip install -r requirements.txt") + "<br/>" + code("python scripts/download_models.py") + "<br/>" +
        code("python scripts/serve.py") + " puis ouvrir https://localhost:8443"),
      P("Vérifications : " + code("python -m pytest -q") + ", " + code("python eval/run_test_kit.py") + ", " +
        code("python eval/run_eval.py") + ". Le guide complet est dans " + code("LANCER.md") + "."),
      ]

SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                  bottomMargin=15 * mm, title="VeriClaim - rapport final - équipe OBORO",
                  author="Équipe OBORO").build(f, onFirstPage=deco, onLaterPages=deco)
print(OUT)
