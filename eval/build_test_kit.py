"""Test kit for the web form: one coherent claim and one claim full of planted inconsistencies.

  python eval/build_test_kit.py   ->  test_kit/1_dossier_correct/ , test_kit/2_dossier_faux/ , test_kit/LISEZMOI.md

All names, plates and amounts are fictitious. The constat image comes from eval/fixtures/docai/.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "test_kit"
CONSTAT = ROOT / "eval" / "fixtures" / "docai" / "constat_synth_ma.png"


def devis_pdf(path: Path, ref: str, date: str, plate: str, lines: list[tuple[str, int, float]],
              total_ht: float | None = None, tva_rate: float = 0.20, zone: str = "") -> dict:
    s = sum(q * pu for _, q, pu in lines)
    ht = s if total_ht is None else total_ht
    tva = round(ht * tva_rate, 2)
    ttc = round(ht + tva, 2)
    txt = [
        "GARAGE ATLAS FICTIF - Carrosserie Peinture Mecanique",
        "Zone industrielle, Rabat - Tel 05 00 00 00 00",
        "",
        f"DEVIS DE REPARATION N° {ref}",
        f"Date du devis : {date}",
        "Client : ASSUREUR FICTIF SA - sinistre automobile",
        f"Vehicule : Toyota Corolla   Immatriculation : {plate}",
        f"Zone : {zone}" if zone else "",
        "",
        "Designation | Qte | P.U. (EUR) | Montant (EUR)",
    ]
    txt += [f"{d} | {q} | {pu:.2f} | {q * pu:.2f}" for d, q, pu in lines]
    txt += ["", f"Total HT : {ht:.2f}", f"TVA 20 % : {tva:.2f}", f"Montant total TTC : {ttc:.2f} EUR", "",
            "Signature et cachet du garage"]
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60
    for i, t in enumerate(txt):
        page.insert_text((50, y), t, fontsize=14 if i == 3 else 11, fontname="hebo" if i in (0, 3) else "helv")
        y += 20
    doc.save(path)
    return {"sum_lines": s, "total_ht": ht, "tva": tva, "total_ttc": ttc}


CONTRAT = """CONDITIONS PARTICULIERES - CONTRAT D'ASSURANCE AUTOMOBILE (FICTIF)
Assureur : ASSUREUR FICTIF SA
Police n° : POL-SYN-AUTO-001
Souscripteur : FICTIF Karim - Vehicule Toyota Corolla, immatriculation 12345-A-6
Periode de validite : du 2026-01-01 au 2026-12-31
Garanties : dommages collision, vol, bris de glace
Franchise : 300 EUR par sinistre collision
Exclusions : usure normale, panne mecanique sans collision, conduite sans permis valide
"""

CARTE_GRISE = """CERTIFICAT D'IMMATRICULATION (CARTE GRISE) - DOCUMENT FICTIF
Immatriculation : {plate}
Marque : {marque}
Modele : {modele}
Proprietaire : FICTIF Karim
Date de premiere mise en circulation : 2019-03-15
"""


def main():
    if KIT.exists():
        shutil.rmtree(KIT)
    ok, bad = KIT / "1_dossier_correct", KIT / "2_dossier_faux"
    ok.mkdir(parents=True)
    bad.mkdir(parents=True)
    for d in (ok, bad):
        shutil.copy(CONSTAT, d / "constat.png")
        (d / "contrat.txt").write_text(CONTRAT, "utf-8")
    a = devis_pdf(ok / "devis.pdf", "DEV-OK-2026", "05/08/2026", "12345-A-6",
                  [("Pare-choc avant", 1, 1200), ("Calandre", 1, 450), ("Phare avant gauche", 1, 700),
                   ("Peinture pare-choc avant", 1, 350), ("Main d'oeuvre", 1, 700)],
                  zone="pare-choc avant, calandre, phare avant gauche")
    (ok / "carte_grise.txt").write_text(CARTE_GRISE.format(plate="12345-A-6", marque="TOYOTA", modele="COROLLA"), "utf-8")
    b = devis_pdf(bad / "devis.pdf", "DEV-X-2026", "28/07/2026", "98765-B-2",
                  [("Pare-chocs arriere", 1, 1900), ("Feu arriere droit", 1, 650), ("Hayon", 1, 1400),
                   ("Main d'oeuvre", 1, 600)], total_ht=4950, zone="pare-chocs arriere, feu arriere droit, hayon")
    (bad / "carte_grise.txt").write_text(CARTE_GRISE.format(plate="55555-C-9", marque="DACIA", modele="LOGAN"), "utf-8")
    print("correct:", a, "\nfaux:", b)


if __name__ == "__main__":
    main()
