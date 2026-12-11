"""Create ready-to-upload synthetic estimates and photos for the interface.

    python -m tools.make_test_files [--output fichiers-de-test]

Every file is synthetic: drawn or written by this script, no real person,
vehicle or document. See fichiers-de-test/LISEZ-MOI.md for what to upload and
the expected result.
"""

import argparse
import random
import shutil
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "sample-claim"


def estimate_text(zone, amount, day, reference="DEV-TEST-01"):
    lines = [
        "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION",
        f"Reference: {reference}",
        "Garage: Atelier fictif VeriClaim",
        "Vehicule: modele fictif VC-01",
    ]
    if zone:
        lines.append(f"Zone: {zone}")
    if amount:
        lines.append(f"Montant total TTC: {amount} EUR")
    if day:
        lines.append(f"Date du devis: {day}")
    return "\n".join(lines) + "\n"


def write_text_pdf(path, text):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((60, 80), text, fontsize=13, fontname="helv")
    document.save(path)
    document.close()


def write_scanned_pdf(path, text):
    image = Image.new("RGB", (1500, 900), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=44)
    for index, line in enumerate(text.strip().splitlines()):
        draw.text((80, 70 + index * 95), line, font=font, fill="#1b2a33")
    image = image.rotate(0.4, fillcolor="white").filter(ImageFilter.GaussianBlur(0.6))
    image.save(path, resolution=180)


def car_photo(size=(1024, 768), darkness=1.0, seed=7):
    rng = random.Random(seed)
    width, height = size
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        shade = int(200 - 90 * y / height)
        draw.line([(0, y), (width, y)], fill=(shade - 30, shade - 10, shade + 20))
    draw.rectangle([0, int(height * 0.72), width, height], fill=(78, 80, 84))
    body = [int(width * 0.12), int(height * 0.42), int(width * 0.88), int(height * 0.74)]
    draw.rounded_rectangle(body, radius=40, fill=(168, 32, 40))
    draw.polygon([(int(width * 0.28), int(height * 0.43)), (int(width * 0.38), int(height * 0.28)),
                  (int(width * 0.66), int(height * 0.28)), (int(width * 0.76), int(height * 0.43))], fill=(150, 28, 36))
    draw.polygon([(int(width * 0.33), int(height * 0.42)), (int(width * 0.40), int(height * 0.31)),
                  (int(width * 0.64), int(height * 0.31)), (int(width * 0.71), int(height * 0.42))], fill=(150, 190, 210))
    for cx in (0.27, 0.73):
        x, y, r = int(width * cx), int(height * 0.74), int(height * 0.09)
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(25, 25, 28))
        draw.ellipse([x - r // 2, y - r // 2, x + r // 2, y + r // 2], fill=(170, 170, 175))
    # A scratched, dented area on the front door.
    for _ in range(40):
        x0 = rng.randint(int(width * 0.40), int(width * 0.52))
        y0 = rng.randint(int(height * 0.48), int(height * 0.64))
        draw.line([(x0, y0), (x0 + rng.randint(10, 60), y0 + rng.randint(-8, 8))], fill=(220, 210, 205), width=2)
    noise = Image.effect_noise(size, 18).convert("RGB")
    image = Image.blend(image, noise, 0.08)
    if darkness < 1:
        image = image.point(lambda value: int(value * darkness))
    return image


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    side = "portiere avant gauche"
    files = {
        "devis-ok.txt": estimate_text(side, "1850", "18/11/2026"),
        "devis-centimes.txt": estimate_text(side, "2 340,50", "19/11/2026", "DEV-TEST-02"),
        "devis-incomplet.txt": estimate_text(side, None, None, "DEV-TEST-03"),
        "devis-avant-accident.txt": estimate_text(side, "1850", "01/11/2026", "DEV-TEST-04"),
        "devis-autre-zone.txt": estimate_text("pare-chocs arriere et hayon", "1850", "18/11/2026", "DEV-TEST-05"),
    }
    for name, text in files.items():
        (output / name).write_text(text, encoding="utf-8")
    write_text_pdf(output / "devis-ok.pdf", estimate_text(side, "1850", "18/11/2026", "DEV-TEST-06"))
    write_scanned_pdf(output / "devis-scanne.pdf", estimate_text(side, "1850", "18/11/2026", "DEV-TEST-07"))

    car_photo().save(output / "photo-voiture.jpg", quality=90)
    car_photo(darkness=0.12).save(output / "photo-sombre.jpg", quality=90)
    car_photo((220, 165)).save(output / "photo-trop-petite.jpg", quality=90)
    Image.new("RGB", (1024, 768), (128, 128, 128)).save(output / "photo-sans-detail.jpg", quality=90)
    (output / "photo-cassee.jpg").write_bytes(b"ceci n'est pas une image")

    for name in ("damage-left-side.svg", "damage-front-bumper.svg"):
        shutil.copyfile(SAMPLES / name, output / name)
    return sorted(p.name for p in output.iterdir())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=ROOT / "fichiers-de-test")
    args = parser.parse_args(argv)
    for name in build(args.output):
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
