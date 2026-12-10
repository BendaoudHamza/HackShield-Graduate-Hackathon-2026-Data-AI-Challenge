"""Generate the evaluation fixtures (all synthetic, fictitious names and amounts).

  eval/fixtures/docs/      labelled documents for the document classifier (txt, digital PDF,
                           scanned PNG, scanned PDF)
  eval/holdout/            a HOLD-OUT claim split, separate from data/synthetic-dataset (dev split).
                           Labels were written from the contract text before running the system.
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
DOCS = HERE / "fixtures" / "docs"
HOLD = HERE / "holdout"
OFFICIAL_QUOTE = (HERE.parent / "data" / "sample-claim" / "repair-estimate.txt").read_text("utf-8")

TEXTS = {
    # ---- automotive repair quotes (truth: auto_quote)
    "q_official": ("auto_quote", OFFICIAL_QUOTE),
    "q_garage_fr": ("auto_quote", """GARAGE AUTO ATLAS - DEVIS DE REPARATION N° D-4471
Vehicule : modele fictif VC-22   Immatriculation : FICTIF-00-AA   Kilometrage : 85 000
Remplacement pare-chocs avant ............ 640,00 EUR
Peinture aile avant droite ................ 310,00 EUR
Main d'oeuvre carrosserie 6 h ............. 420,00 EUR
Montant total TTC : 1 370,00 EUR
Date du devis : 2026-10-05"""),
    "q_bodyshop_en": ("auto_quote", """NORTHSIDE BODY SHOP - REPAIR ESTIMATE #RE-2093
Vehicle: fictitious model ZX-3, mileage 41,200
Rear bumper replacement 520.00 EUR
Tailgate dent repair 180.00 EUR
Paint and labour 6.5h 455.00 EUR
Total 1155.00 EUR
Estimate valid 30 days"""),
    "q_parebrise_fr": ("auto_quote", """CARROSSERIE DU PORT - DEVIS
Objet : remplacement pare-brise et retroviseur gauche
Vehicule : citadine fictive, immatriculation FICTIF-11-BB
Pare-brise feuillete 380,00 EUR - Retroviseur gauche 145,00 EUR - Main d'oeuvre 2 h 140,00 EUR
Total TTC : 665,00 EUR"""),
    "q_portiere_fr": ("auto_quote", """DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION
Reference : DEV-208
Vehicule : modele fictif VC-07
Zone : portiere arriere droite et bas de caisse droit
Debosselage portiere 290 EUR, peinture 260 EUR, main d'oeuvre 3 h 210 EUR
Montant total TTC : 760 EUR
Date du devis : 2026-09-14"""),
    # ---- not automotive repair quotes (truth: other)
    "x_restaurant": ("other", """RESTAURANT LE JARDIN
12 rue des Lilas
Table 4   Serveur : Karim
2x Tajine poulet      140.00
1x Jus d'orange        25.00
2x The a la menthe     30.00
TOTAL TTC 195.00 MAD
Paiement CB - Merci de votre visite"""),
    "x_bank": ("other", """RELEVE DE COMPTE - BANQUE EXEMPLE
Periode du 01/11/2026 au 30/11/2026   IBAN : FR76 FICTIF
Solde initial 12 450,00
05/11 Virement recu 3 000,00
08/11 Prelevement loyer -4 500,00
Solde final 10 950,00"""),
    "x_cv": ("other", """CURRICULUM VITAE - Candidat Fictif
Experience professionnelle : Data analyst (2023-2025)
Formation : Master Data Science
Competences : Python, SQL, Power BI
Langues : francais, anglais   LinkedIn : linkedin.com/in/fictif"""),
    "x_academic": ("other", """UNIVERSITE FICTIVE - RELEVE DE NOTES
Etudiant : Fictif   Semestre 3 - Master
Module Apprentissage automatique 15/20
Module Bases de donnees 14/20
Moyenne du semestre 14,5/20"""),
    "x_supermarket": ("other", """SUPERMARCHE CENTRAL - TICKET DE CAISSE
Lait 1L x2 2,40   Pain 1,10   Pommes 1kg 2,90
Carte fidelite : 120 points
Articles : 4   TOTAL 6,40 EUR
Caisse 03 - Merci et a bientot"""),
    "x_web_quote": ("other", """DEVIS N° 2026-118 - AGENCE WEBCRAFT
Creation site vitrine 5 pages 8 000 MAD
Hebergement 1 an 1 200 MAD
Total HT 9 200 MAD - TVA 20 % - Total TTC 11 040 MAD
Validite 30 jours"""),
    "x_electronics": ("other", """FACTURE - MAGASIN HIGH-TECH EN LIGNE
Commande en ligne n° 55821
Casque audio sans fil 1 x 89,90 EUR
Cable USB-C 2 x 9,90 EUR
Livraison gratuite   Total TTC 109,70 EUR"""),
}


def render_png(text: str, path: Path, noise: bool = True) -> None:
    W = 1240
    lines = [ln for para in text.splitlines() for ln in (textwrap.wrap(para, 62) or [""])]
    img = Image.new("RGB", (W, 120 + 46 * len(lines)), (252, 251, 247))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    for i, ln in enumerate(lines):
        d.text((60, 60 + 46 * i), ln, fill=(25, 25, 30), font=font)
    img = img.rotate(0.8, expand=True, fillcolor=(252, 251, 247))  # slight scan skew
    img.save(path)


def write_pdf(text: str, path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 560, 800), text, fontsize=11, fontname="helv")
    doc.save(path)


def write_scanned_pdf(png: Path, path: Path) -> None:
    doc = fitz.open()
    img = fitz.open(png)
    rect = img[0].rect
    page = doc.new_page(width=rect.width * 0.5, height=rect.height * 0.5)
    page.insert_image(page.rect, filename=str(png))
    doc.save(path)


def build_docs() -> list[dict]:
    DOCS.mkdir(parents=True, exist_ok=True)
    labels = []
    for name, (truth, text) in TEXTS.items():
        (DOCS / f"{name}.txt").write_text(text, "utf-8")
        labels.append({"file": f"{name}.txt", "truth": truth, "format": "txt"})
    for name in ("q_official", "q_garage_fr", "x_restaurant", "x_web_quote"):
        write_pdf(TEXTS[name][1], DOCS / f"{name}.pdf")
        labels.append({"file": f"{name}.pdf", "truth": TEXTS[name][0], "format": "pdf-digital"})
    for name in ("q_official", "q_bodyshop_en", "x_restaurant", "x_bank"):
        render_png(TEXTS[name][1], DOCS / f"{name}_scan.png")
        labels.append({"file": f"{name}_scan.png", "truth": TEXTS[name][0], "format": "png-scan"})
    write_scanned_pdf(DOCS / "q_official_scan.png", DOCS / "q_official_scan.pdf")
    labels.append({"file": "q_official_scan.pdf", "truth": "auto_quote", "format": "pdf-scanned"})
    (DOCS / "labels.json").write_text(json.dumps(labels, indent=2), "utf-8")
    return labels


# ------------------------------------------------------------------- holdout claims
def svg_car(view: str, damaged: bool, zone_label: str, red_frac: float = 0.1) -> str:
    title = (f"Vue {view} synthetique avec dommage" if damaged else f"Vue {view} synthetique sans dommage notable")
    desc = (f"Vehicule avec une zone rouge sur {zone_label}." if damaged else "Carrosserie intacte.")
    w = int(860 * red_frac ** 0.5)
    red = (f'<path d="M465 280 L{465 + w} 280 L{465 + w} {280 + int(215 * red_frac ** 0.5)} L465 '
           f'{280 + int(215 * red_frac ** 0.5)} Z" fill="#dc4b4b" fill-opacity=".72"/>') if damaged else ""
    txt = f"Zone a analyser : {zone_label}" if damaged else "aucun dommage notable"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700">
  <title>{title}</title><desc>{desc}</desc>
  <rect width="1200" height="700" fill="#eef2f5"/>
  <path d="M170 460 L260 300 Q290 250 370 245 L790 245 Q875 250 935 325 L1030 460 Z" fill="#f7f8f9" stroke="#243746" stroke-width="12"/>
  {red}
  <text x="55" y="80" font-size="34">DONNEE SYNTHETIQUE - VUE {view.upper()}</text>
  <text x="55" y="125" font-size="24">{txt}</text>
</svg>"""


def quote(ref, zone, amount, d):
    return (f"DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\nReference: {ref}\nVehicule: modele fictif VC-{ref[-2:]}\n"
            f"Zone: {zone}\nMontant total TTC: {amount} EUR\nDate du devis: {d}\n")


def build_holdout() -> list[dict]:
    files = HOLD / "files"
    files.mkdir(parents=True, exist_ok=True)
    policies = [
        {"policy_id": "POL-HO-A", "product": "auto-premium", "effective_from": "2026-01-01", "effective_to": "2026-12-31",
         "coverage": ["collision_damage", "theft", "glass"], "deductible_eur": 200},
        {"policy_id": "POL-HO-B", "product": "auto-standard", "effective_from": "2026-03-01", "effective_to": "2027-02-28",
         "coverage": ["collision_damage"], "deductible_eur": 450},
        {"policy_id": "POL-HO-C", "product": "auto-basic", "effective_from": "2026-01-01", "effective_to": "2026-12-31",
         "coverage": ["third_party_liability"], "deductible_eur": 0},
    ]
    w = lambda n, s: (files / n).write_text(s, "utf-8") or n
    svgs = {
        "rear_dmg.svg": svg_car("arriere", True, "pare-chocs arriere droit"),
        "right_dmg.svg": svg_car("cote droit", True, "portiere arriere droite", 0.06),
        "front_ok.svg": svg_car("avant", False, ""),
        "front_dmg.svg": svg_car("avant", True, "pare-chocs avant gauche", 0.3),
        "left_ok.svg": svg_car("cote gauche", False, ""),
    }
    for n, s in svgs.items():
        w(n, s)
    w("q_rear.txt", quote("DEV-H01", "pare-chocs arriere droit", 1240, "2026-10-03"))
    w("q_right.txt", quote("DEV-H02", "portiere arriere droite", 960, "2026-08-21"))
    w("q_front.txt", quote("DEV-H03", "pare-chocs avant gauche et phare avant gauche", 2150, "2026-11-02"))
    w("q_front_before.txt", quote("DEV-H04", "pare-chocs avant gauche", 2100, "2026-07-01"))
    w("q_rear_small.txt", quote("DEV-H05", "pare-chocs arriere droit", 800, "2026-10-12"))
    w("q_engine.txt", quote("DEV-H06", "moteur", 2700, "2026-10-20"))
    (files / "receipt.txt").write_text(TEXTS["x_restaurant"][1], "utf-8")
    write_pdf(quote("DEV-H07", "portiere arriere droite", 930, "2026-09-02"), files / "q_right.pdf")
    render_png(quote("DEV-H08", "pare-chocs arriere droit", 1190, "2026-10-04"), files / "q_rear_scan.png")

    def C(cid, pol, d, typ, desc, amt, atts, route, decision, fraud):
        return {"claim": {"claim_id": cid, "policy_id": pol, "incident": {"date": d, "type": typ, "description": desc},
                          "estimated_amount_eur": amt, "attachments": [f"files/{a}" for a in atts]},
                "expected": {"route": route, "decision": decision, "fraud_review": fraud}}

    cases = [
        C("HO-01", "POL-HO-A", "2026-10-01", "collision", "Rear impact at a red light.", 1240,
          ["rear_dmg.svg", "q_rear.txt"], "automatic", "covered", False),
        C("HO-02", "POL-HO-B", "2026-08-20", "collision", "Scraped the right side on a pillar.", 960,
          ["right_dmg.svg", "q_right.pdf"], "automatic", "covered", False),
        C("HO-03", "POL-HO-A", "2026-10-02", "collision", "Rear collision in traffic.", 1190,
          ["rear_dmg.svg", "q_rear_scan.png"], "automatic", "covered", False),
        C("HO-04", "POL-HO-A", "2026-11-01", "collision", "Front impact against a barrier.", 2150,
          ["front_dmg.svg"], "human_review", "undetermined", False),
        C("HO-05", "POL-HO-B", "2026-10-30", "collision", "Front left impact.", 2100,
          ["front_dmg.svg", "q_front_before.txt"], "fraud_review", "undetermined", True),
        C("HO-06", "POL-HO-A", "2026-10-10", "collision", "Rear bumper hit while parked.", 4800,
          ["rear_dmg.svg", "q_rear_small.txt"], "fraud_review", "undetermined", True),
        C("HO-07", "POL-HO-C", "2026-10-18", "mechanical_failure", "Engine stopped on the highway.", 2700,
          ["q_engine.txt"], "automatic", "not_covered", False),
        C("HO-08", "POL-HO-B", "2026-02-10", "collision", "Rear impact at low speed.", 1240,
          ["rear_dmg.svg", "q_rear.txt"], "automatic", "not_covered", False),
        C("HO-09", "POL-HO-A", "2026-10-01", "collision", "Rear impact in a car park.", 1240,
          ["rear_dmg.svg", "receipt.txt"], "human_review", "undetermined", False),
        C("HO-10", "POL-HO-A", "2026-11-01", "collision", "Front impact on the left side.", 2150,
          ["front_ok.svg", "left_ok.svg", "q_front.txt"], "human_review", "undetermined", False),
        C("HO-11", "POL-HO-A", "2026-10-02", "collision", "Major damage after an alleged overnight collision.", 7900,
          ["rear_dmg.svg", "q_rear.txt"], "fraud_review", "undetermined", True),
        C("HO-12", "POL-HO-A", "2026-11-01", "collision", "Front impact on the left side.", 2150,
          ["front_dmg.svg", "q_front.txt"], "automatic", "covered", False),
    ]
    (HOLD / "policies.json").write_text(json.dumps(policies, indent=2), "utf-8")
    (HOLD / "cases.json").write_text(json.dumps(cases, indent=2), "utf-8")
    return cases


EXTRACTION_LABELS = [  # truth for the cross-check fields read from repair quotes
    {"file": "data/sample-claim/repair-estimate.txt", "amount_eur": 1850, "estimate_date": "2026-11-18", "zone": "aile avant gauche et portiere avant gauche"},
    {"file": "eval/fixtures/docs/q_garage_fr.txt", "amount_eur": 1370, "estimate_date": "2026-10-05", "zone": None},
    {"file": "eval/fixtures/docs/q_bodyshop_en.txt", "amount_eur": 1155, "estimate_date": None, "zone": None},
    {"file": "eval/fixtures/docs/q_portiere_fr.txt", "amount_eur": 760, "estimate_date": "2026-09-14", "zone": "portiere arriere droite et bas de caisse droit"},
    {"file": "eval/fixtures/docs/q_official.pdf", "amount_eur": 1850, "estimate_date": "2026-11-18", "zone": "aile avant gauche et portiere avant gauche"},
    {"file": "eval/fixtures/docs/q_official_scan.png", "amount_eur": 1850, "estimate_date": "2026-11-18", "zone": "aile avant gauche et portiere avant gauche"},
    {"file": "eval/fixtures/docs/q_official_scan.pdf", "amount_eur": 1850, "estimate_date": "2026-11-18", "zone": "aile avant gauche et portiere avant gauche"},
    {"file": "eval/holdout/files/q_rear.txt", "amount_eur": 1240, "estimate_date": "2026-10-03", "zone": "pare-chocs arriere droit"},
    {"file": "eval/holdout/files/q_right.pdf", "amount_eur": 930, "estimate_date": "2026-09-02", "zone": "portiere arriere droite"},
    {"file": "eval/holdout/files/q_rear_scan.png", "amount_eur": 1190, "estimate_date": "2026-10-04", "zone": "pare-chocs arriere droit"},
    {"file": "eval/holdout/files/q_front.txt", "amount_eur": 2150, "estimate_date": "2026-11-02", "zone": "pare-chocs avant gauche et phare avant gauche"},
]


if __name__ == "__main__":
    (HERE / "fixtures" / "extraction_labels.json").write_text(json.dumps(EXTRACTION_LABELS, indent=2), "utf-8")
    print(len(build_docs()), "documents")
    print(len(build_holdout()), "holdout cases")
