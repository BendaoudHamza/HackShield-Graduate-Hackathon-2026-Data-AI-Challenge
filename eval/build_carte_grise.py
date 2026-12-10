"""Specimen Moroccan-style registration card (carte grise) for tests. Fictitious data, SPECIMEN stamp,
no official emblem: it must never pass for a real document.

  python eval/build_carte_grise.py   -> test_kit/*/carte_grise.png
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parent.parent


def f(size, bold=False):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size,
                                  layout_engine=ImageFont.Layout.RAQM if features.check("raqm") else None)
    except OSError:
        return ImageFont.load_default()


def card(path: Path, plate: str, marque: str, modele: str):
    W, H = 1300, 820
    im = Image.new("RGB", (W, H), (236, 242, 240))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([8, 8, W - 8, H - 8], 40, outline=(150, 170, 165), width=4, fill=(232, 240, 237))
    for i in range(0, W, 26):  # light security-like guilloche lines
        d.arc([i - 300, 300, i + 300, 1100], 200, 340, fill=(205, 222, 218), width=1)
    d.text((50, 40), "ROYAUME DU MAROC", font=f(40, True), fill=(30, 50, 60))
    d.text((50, 92), "CERTIFICAT D'IMMATRICULATION", font=f(30), fill=(30, 50, 60))
    if features.check("raqm"):
        d.text((W - 50, 40), "المملكة المغربية", font=f(40, True), fill=(30, 50, 60), anchor="ra", direction="rtl")
        d.text((W - 50, 95), "شهادة التسجيل", font=f(34), fill=(30, 50, 60), anchor="ra", direction="rtl")
    rows = [("Numero d'immatriculation", plate), ("Immatriculation anterieure", "-"),
            ("Premiere mise en circulation", "15/03/2019"), ("M.C. au Maroc", "15/03/2019"),
            ("Usage", "Personnel"), ("Proprietaire", "FICTIF Karim"), ("Adresse", "1 Rue Exemple, Rabat"),
            ("Marque", marque), ("Type / Modele", modele), ("Fin de validite", "14/03/2029")]
    y = 175
    for lab, val in rows:
        d.text((60, y), lab, font=f(28), fill=(40, 60, 70))
        d.text((560, y), val, font=f(30, True), fill=(15, 20, 30))
        y += 56
    st = Image.new("RGBA", (1500, 140), (0, 0, 0, 0))
    ImageDraw.Draw(st).text((10, 10), "SPECIMEN - DONNEES FICTIVES", font=f(70, True), fill=(200, 30, 30, 120))
    st = st.rotate(18, expand=True)
    im.paste(st, (40, 200), st)
    im.save(path)


if __name__ == "__main__":
    card(ROOT / "test_kit" / "1_dossier_correct" / "carte_grise.png", "12345-A-6", "TOYOTA", "COROLLA")
    card(ROOT / "test_kit" / "2_dossier_faux" / "carte_grise.png", "55555-C-9", "DACIA", "LOGAN")
    print("ok")
