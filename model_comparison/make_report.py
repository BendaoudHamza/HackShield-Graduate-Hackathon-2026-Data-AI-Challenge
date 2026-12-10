"""Builds out/VeriClaim_comparaison_modeles.pdf from the csv / png files of compare_models.py and orange_compare.py."""
import csv
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parent / "out"
ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, textColor=colors.HexColor("#0f2a4a"))
H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12.5, spaceBefore=8, textColor=colors.HexColor("#0f2a4a"))
B = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.2, leading=12.5)
S = ParagraphStyle("s", parent=B, fontSize=7.8, leading=10)


def tab(path, keep=None, bold=("VeriClaim", "TabPFN")):
    rows = list(csv.reader(open(path, encoding="utf-8")))
    if keep:
        idx = [rows[0].index(k) for k in keep]
        rows = [[r[i] for i in idx] for r in rows]
    data = [[Paragraph(f"<b>{c}</b>" if (j == 0 and any(b in c for b in bold)) else c, S) for j, c in enumerate(r)]
            for r in rows]
    w = [62 * mm] + [(182 - 62) * mm / (len(rows[0]) - 1)] * (len(rows[0]) - 1)
    t = Table(data, colWidths=w, repeatRows=1)
    st = [("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#c9d1db")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe7f0"))]
    for i, r in enumerate(rows[1:], 1):
        if any(b in r[0] for b in bold):
            st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff4e0")))
    t.setStyle(TableStyle(st))
    return t


def img(name, w=180):
    from reportlab.lib.utils import ImageReader
    p = OUT / name
    iw, ih = ImageReader(str(p)).getSize()
    return Image(str(p), width=w * mm, height=w * mm * ih / iw)


P = lambda x, st=B: Paragraph(x, st)  # noqa: E731
f = [P("VeriClaim - comparaison du modele de fraude avec d'autres modeles", H1),
     P("Python (scikit-learn) et Orange Data Mining, memes donnees, memes modeles. Donnees 100 % synthetiques.", S),
     P("En bref", H2),
     P("<b>1. A 600 dossiers etiquetes, tous les bons modeles se valent.</b> Sur 2 000 dossiers jamais vus, l'AUC va de 0.863 "
       "(nos regles) a 0.872 (regression logistique) ; TabPFN 0.871, hybride deploye 0.868. Ces ecarts (< 0.01) sont "
       "plus petits que la variation entre plis de validation croisee (+-0.03) : aucun modele n'est significativement meilleur. "
       "Dans Orange, Naive Bayes (discretise) obtient le meilleur AUC test (0.878) et le meilleur rappel."),
     P("<b>2. La ou notre approche gagne : quand il y a peu ou pas d'etiquettes.</b> Les regles noisy-OR n'ont besoin d'aucun "
       "dossier etiquete et atteignent deja 0.863. TabPFN est le meilleur modele appris avec 20 a 80 dossiers etiquetes "
       "(0.789 a 20 contre 0.707 pour la regression logistique, 0.665 pour le gradient boosting). C'est la situation reelle "
       "d'un assureur au demarrage d'un nouveau produit, et celle du hackathon (aucune etiquette de fraude AXA)."),
     P("<b>3. Ce que l'AUC ne mesure pas :</b> chaque point de notre score est un constat cite (evidence_id) ; le modele appris "
       "ne peut qu'ajouter un signal, jamais en retirer ; un score eleve declenche une revue humaine, pas un refus (clause C-04). "
       "Une regression logistique ou un random forest ne donnent pas cette justification par dossier."),
     P("<b>4. Ou d'autres modeles font mieux :</b> au seuil 0.5, nos regles seules ont le rappel le plus faible des bons modeles "
       "(0.54 contre 0.62 a 0.75) : elles sont prudentes (precision 0.84). L'hybride deploye remonte le rappel a 0.62. "
       "Naive Bayes trouve plus de fraudes (rappel 0.75) mais avec plus de fausses alertes (precision 0.70) ; kNN est le plus precis (0.89) "
       "mais rate la moitie des fraudes."),
     P("Protocole", H2),
     P("Entrainement : table livree avec VeriClaim (600 dossiers, 26 % de fraude, 11 indicateurs issus des constats de coherence, "
       "<font face='Courier'>data/fraud-training/</font>). Test : 2 000 nouveaux dossiers tires du meme generateur avec une autre "
       "graine (jamais vus). En plus : validation croisee stratifiee 10 x 5 plis (Python) et 10 plis (Orange). Seuil 0.5 = seuil "
       "de revue fraude du pipeline. Les regles sont celles de <font face='Courier'>vericlaim/fraud.py</font>, recalculees depuis les indicateurs."),
     P("Resultats - test independant (Python, n = 2 000)", H2), tab(OUT / "metrics_synthetic_holdout.csv"),
     Spacer(1, 4), P("Validation croisee 10 x 5 plis sur la table d'entrainement (moyenne, ecart-type)", H2),
     tab(OUT / "metrics_synthetic_cv10x5.csv", keep=["model", "AUC mean", "AUC std", "F1 mean", "Precision mean", "Recall mean"]),
     PageBreak(), P("Courbes ROC", H2), img("roc_synthetic.png", 150),
     P("Les trois courbes epaisses sont nos modeles ; les pointilles sont les modeles de reference.", S),
     P("Courbe d'apprentissage : AUC selon le nombre de dossiers etiquetes", H2), img("learning_curve_synthetic.png", 160),
     tab(OUT / "learning_curve_synthetic.csv"),
     PageBreak(), P("Precision / rappel et comparaison des metriques", H2), img("pr_synthetic.png", 130), img("bars_synthetic.png", 180),
     PageBreak(), P("Matrices de confusion (seuil 0.5)", H2), img("confusion_synthetic.png", 180),
     PageBreak(), P("Meme comparaison dans Orange Data Mining", H2),
     P("Workflow <font face='Courier'>eval/model_comparison/vericlaim_model_comparison.ows</font> : File (train / test) -> "
       "3 widgets Python Script (nos modeles) + 7 learners Orange -> Test and Score (CV 10 plis, et test independant) -> "
       "ROC Analysis + Confusion Matrix. Chiffres calcules par <font face='Courier'>Orange.evaluation</font> :"),
     tab(OUT / "orange_metrics.csv"), Spacer(1, 5), img("orange_roc.png", 170),
     P("Capture du widget ROC Analysis d'Orange (cible : fraud, test independant).", S), img("orange_test_and_score.png", 170),
     P("Capture du widget Test and Score (moyenne sur les classes ; choisir la cible 'fraud' dans la liste pour les chiffres du tableau).", S),
     P("Limites (a dire au jury)", H2),
     P("- Les etiquettes sont synthetiques et le generateur a ete ecrit par l'equipe : ces chiffres decrivent le comportement sur ce "
       "generateur, pas la detection de fraude reelle. Le jeu public Kaggle <i>Vehicle Insurance Claim Fraud Detection</i> "
       "(fraud_oracle.csv) n'a pas pu etre telecharge ici ; le script l'accepte : "
       "<font face='Courier'>python eval/model_comparison/compare_models.py --kaggle fraud_oracle.csv</font> (ses colonnes sont "
       "differentes : nos regles ne s'y appliquent pas, seul TabPFN est compare aux modeles de reference).<br/>"
       "- 600 dossiers : les ecarts d'AUC < 0.03 ne sont pas significatifs.<br/>"
       "- Dans Orange, si le paquet tabpfn n'est pas installe dans le Python d'Orange, le widget utilise un gradient boosting "
       "(son nom l'indique).", B)]
SimpleDocTemplate(str(OUT / "VeriClaim_comparaison_modeles.pdf"), pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm,
                  topMargin=13 * mm, bottomMargin=13 * mm, title="VeriClaim - comparaison des modeles").build(f)
print(OUT / "VeriClaim_comparaison_modeles.pdf")
