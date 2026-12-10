"""Synthetic but realistic documents for the document-AI pipeline (all names/plates fictitious).

  python eval/build_docai_fixtures.py path/to/constat_vierge.png

  -> eval/fixtures/docai/constat_synth_ma.png   Moroccan constat filled with fictitious data
     eval/fixtures/docai/devis_synth_front.png  coherent estimate (front damage), dated after the accident
     eval/fixtures/docai/devis_synth_rear.png   inconsistent estimate (rear parts), dated BEFORE the accident
     eval/fixtures/docai/labels.json            ground truth used by eval/run_docai_eval.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "fixtures" / "docai"


def font(size, bold=False, italic=False):
    name = "DejaVuSans" + ("-Bold" if bold else "") + ("Oblique" if italic and not bold else "") + ".ttf"
    if italic and not bold:
        name = "DejaVuSans-Oblique.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default()


CONSTAT = {
    "date_accident": "2026-08-02", "heure": "17h30", "lieu": "Avenue Hassan II, Rabat",
    "A": {"marque": "Toyota Corolla", "immat": "12345-A-6", "nom": "FICTIF", "prenom": "Karim",
          "assureur": "ASSUREUR FICTIF SA", "police": "POL-SYN-AUTO-001", "conducteur": "FICTIF Karim",
          "permis": "P-000111", "degats": "pare-choc avant, calandre, phare avant gauche", "cases": [2]},
    "B": {"marque": "Dacia Logan", "immat": "67890-B-1", "nom": "EXEMPLE", "prenom": "Sara",
          "assureur": "AUTRE ASSUREUR", "police": "POL-XYZ-9", "conducteur": "EXEMPLE Sara", "permis": "P-000222",
          "degats": "portiere avant droite", "cases": [21]},
}


def constat(template: Path) -> Path:
    im = Image.open(template).convert("RGB")
    S = 2
    im = im.resize((im.width * S, im.height * S), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    ink = (20, 40, 150)
    f, fs = font(19, italic=True), font(16, italic=True)

    def w(x, y, t, ft=f):
        d.text((x * S, y * S - 9), t, font=ft, fill=ink)

    w(150, 121, "02/08/2026")
    w(345, 121, "17h30")
    w(115, 137, CONSTAT["lieu"])
    for side, x0 in (("A", 95), ("B", 470)):
        v = CONSTAT[side]
        w(x0, 263, v["marque"], fs)
        w(x0 + 15, 278, v["immat"], fs)
        w(x0 - 10, 327, v["nom"], fs)
        w(x0 - 10, 341, v["prenom"], fs)
        w(x0, 392, v["assureur"], fs)
        w(x0, 421, v["police"], fs)
        w(x0 - 10, 494, v["conducteur"], fs)
        w(x0 + 10, 548, v["permis"], fs)
        w(25 if side == "A" else 450, 702, v["degats"], fs)
    rows = {1: 268, 2: 289, 5: 336, 8: 382, 11: 437, 14: 481, 21: 608, 23: 637}
    for side, x in (("A", 203), ("B", 446)):
        for c in CONSTAT[side]["cases"]:
            y = rows[c]
            d.line([((x - 5) * S, (y - 5) * S), ((x + 5) * S, (y + 5) * S)], fill=ink, width=5)
            d.line([((x - 5) * S, (y + 5) * S), ((x + 5) * S, (y - 5) * S)], fill=ink, width=5)
        w(x - 3, 662, str(len(CONSTAT[side]["cases"])))
    for x in (170, 400):  # signatures
        d.line([(x * S, 870 * S), ((x + 25) * S, 858 * S), ((x + 45) * S, 872 * S), ((x + 70) * S, 860 * S)],
               fill=ink, width=4)
    p = OUT / "constat_synth_ma.png"
    im.save(p)
    return p


def devis(name: str, lines: list[tuple[str, int, int]], date: str, tva: bool = True) -> tuple[Path, dict]:
    W, H = 1240, 1500
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.text((W // 2, 70), "GARAGE ATLAS FICTIF", font=font(56, bold=True), fill="black", anchor="mm")
    d.text((W // 2, 130), "Carrosserie - Peinture - Mecanique  |  Tel 05 00 00 00 00", font=font(24), fill="black",
           anchor="mm")
    d.text((80, 200), f"DEVIS N° DEV-{name.upper()}-2026", font=font(28, bold=True), fill="black")
    d.text((80, 245), f"Date du devis : {date[8:10]}/{date[5:7]}/{date[:4]}", font=font(26), fill="black")
    d.text((80, 285), "Client : ASSUREUR FICTIF SA - sinistre auto", font=font(26), fill="black")
    d.text((80, 325), "Vehicule : Toyota Corolla   Immatriculation : 12345-A-6", font=font(26), fill="black")
    y = 400
    cols = [80, 640, 760, 960, 1160]
    for x0, x1 in zip(cols, cols[1:]):
        d.rectangle([x0, y, x1, y + 50], outline="black", width=2)
    for t, x in zip(("Designation", "Qte", "P.U.", "Montant"), cols):
        d.text((x + 12, y + 12), t, font=font(24, bold=True), fill="black")
    total = 0
    for des, q, pu in lines:
        y += 50
        for x0, x1 in zip(cols, cols[1:]):
            d.rectangle([x0, y, x1, y + 50], outline="black", width=1)
        m = q * pu
        total += m
        for t, x in zip((des, str(q), f"{pu:,.2f}".replace(",", " "), f"{m:,.2f}".replace(",", " ")), cols):
            d.text((x + 12, y + 12), t, font=font(23), fill="black")
    t = round(total * 0.2, 2) if tva else 0
    y += 90
    for lab, val in (("Total HT", total), ("TVA 20 %", t), ("Total TTC", total + t)):
        d.text((640, y), lab, font=font(27, bold=True), fill="black")
        d.text((1150, y), f"{val:,.2f} MAD".replace(",", " "), font=font(27, bold=True), fill="black", anchor="ra")
        y += 50
    d.text((80, y + 60), "Signature et cachet du garage", font=font(24), fill="black")
    p = OUT / f"devis_synth_{name}.png"
    im.save(p)
    truth = {"date_devis": date, "immatriculation": "12345-A-6", "total_ht": total, "tva": t, "total_ttc": total + t,
             "devise": "MAD", "lines": [{"designation": a, "montant": b * c} for a, b, c in lines]}
    return p, truth


def main(template: str):
    OUT.mkdir(parents=True, exist_ok=True)
    cp = constat(Path(template))
    _, tf = devis("front", [("Pare-choc avant", 1, 1800), ("Calandre", 1, 600), ("Phare avant gauche", 1, 900),
                            ("Peinture pare-choc", 1, 700), ("Main d'oeuvre", 1, 800)], "2026-08-05")
    _, tr = devis("rear", [("Pare-chocs arriere", 1, 1900), ("Feu arriere droit", 1, 650), ("Hayon", 1, 2400),
                           ("Main d'oeuvre", 1, 900)], "2026-07-28")
    labels = {
        "constat_synth_ma.png": {"date_accident": CONSTAT["date_accident"], "immatriculation_A": "12345-A-6",
                                 "immatriculation_B": "67890-B-1", "marque_A": "Toyota Corolla",
                                 "numero_police_A": "POL-SYN-AUTO-001", "cases_A": [2], "cases_B": [21],
                                 "signature_A": "presente", "signature_B": "presente",
                                 "degats_apparents_A": CONSTAT["A"]["degats"]},
        "devis_synth_front.png": tf, "devis_synth_rear.png": tr,
    }
    (OUT / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False), "utf-8")
    print("written to", OUT, cp.name)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "constat_vierge.png")
