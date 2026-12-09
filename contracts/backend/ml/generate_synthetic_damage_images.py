"""Générateur d'images synthétiques de dommages automobiles.

Rôle : fournir un jeu d'entraînement LOCAL et reproductible pour le
classifieur de dommages lorsque VehiDE n'est pas téléchargé (2,35 Go,
accès Kaggle authentifié requis — voir data/vehide/README.md).

Les images sont déclarées synthétiques partout où elles sont exposées :
aucun chiffre produit sur ce jeu n'est présenté comme provenant de
données réelles. Si VehiDE est présent sous data/vehide/ (image/ +
*_via_annos.json), le script d'entraînement préfère automatiquement
VehiDE et ignore ce générateur.

Types : none | scratch | dent | crack | glass_break | multiple
Gravité : none | light | moderate | severe (aire relative du dommage)
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

OUT_DIR = Path(__file__).resolve().parent / "data" / "synthetic-damage-images"
SIZE = 256

CAR_COLORS = [
    ((90, 90, 96), (60, 60, 66)),       # gris
    ((40, 60, 120), (30, 40, 80)),      # bleu sombre (BGR)
    ((60, 90, 40), (40, 60, 25)),       # vert sombre
    ((20, 20, 40), (10, 10, 25)),       # noir
    ((140, 150, 160), (110, 120, 130)),  # argent
]


@dataclass
class Sample:
    image: np.ndarray
    damage_type: str
    severity: str


def _background(rng: random.Random) -> np.ndarray:
    """Fond : dégradé sol/ciel flou (simule une photo d'extérieur)."""
    top = np.full((SIZE, SIZE, 3), rng.randint(120, 190), dtype=np.uint8)
    bottom_value = rng.randint(40, 70)
    grad = np.linspace(1.0, 0.55, SIZE).reshape(SIZE, 1, 1)
    img = (top * grad).astype(np.uint8)
    ground_y = rng.randint(140, 190)
    img[ground_y:, :, :] = np.clip(
        img[ground_y:, :, :] * 0.45 + bottom_value, 0, 255
    ).astype(np.uint8)
    img = cv2.GaussianBlur(img, (5, 5), 0)
    return img


def _car_body(rng: random.Random) -> tuple[np.ndarray, np.ndarray]:
    """Dessine une silhouette de voiture ; retourne (image, masque caisse)."""
    img = _background(rng)
    body_top, body_left, body_right = rng.randint(60, 90), rng.randint(15, 40), SIZE - rng.randint(15, 40)
    body_bottom = rng.randint(180, 205)
    color_hi, color_lo = rng.choice(CAR_COLORS)
    mask = np.zeros((SIZE, SIZE), dtype=np.uint8)

    roof_left, roof_right = body_left + rng.randint(50, 70), body_right - rng.randint(50, 70)
    roof_top = body_top - rng.randint(25, 45)
    pts = np.array([
        [body_left, body_bottom], [body_left, body_top],
        [roof_left, roof_top], [roof_right, roof_top],
        [body_right, body_top + rng.randint(-8, 8)], [body_right, body_bottom],
    ], np.int32)
    # dégradé de carrosserie
    color_hi_np = np.array(color_hi, dtype=np.float32)
    color_lo_np = np.array(color_lo, dtype=np.float32)
    cv2.fillPoly(img, [pts], color_hi)
    for i, alpha in enumerate(np.linspace(0.35, 0.0, body_bottom - body_top)):
        y = body_top + i
        if 0 <= y < SIZE:
            img[y] = (alpha * color_lo_np + (1 - alpha) * img[y].astype(np.float32)).astype(np.uint8)
    cv2.polylines(img, [pts], True, (30, 30, 30), 1)
    cv2.fillPoly(mask, [pts], 255)

    # fenêtres sombres
    win = np.array([
        [roof_left + 8, body_top + 8], [roof_right - 8, body_top + 8],
        [roof_right - 14, body_top + 30], [roof_left + 14, body_top + 30],
    ], np.int32)
    cv2.fillPoly(img, [win], (40, 35, 30))
    cv2.fillPoly(mask, [win], 0)
    # roues
    for cx in (body_left + 25, body_right - 25):
        cv2.circle(img, (cx, body_bottom), rng.randint(14, 18), (15, 15, 15), -1)
        cv2.circle(mask, (cx, body_bottom), rng.randint(14, 18), 0, -1)
    return img, mask


def _severity_from_area(ratio: float) -> str:
    if ratio < 0.004:
        return "light"
    if ratio < 0.03:
        return "moderate"
    return "severe"


def _add_dent(img: np.ndarray, rng: random.Random, intensity: float) -> float:
    """Bosse : tache sombre douce (SANS cœur brillant, pour ne pas imiter
    la signature ligne claire/ligne sombre des rayures)."""
    cx, cy = rng.randint(30, SIZE - 30), rng.randint(95, 185)
    rx = int(14 + intensity * 34)
    ry = int(rx * rng.uniform(0.6, 0.95))
    angle = rng.randint(0, 180)
    patch = np.zeros(img.shape[:2], dtype=np.uint8)
    cv2.ellipse(patch, (cx, cy), (rx, ry), angle, 0, 360, 255, -1)
    soft = cv2.GaussianBlur(patch, (21, 21), 0).astype(np.float32) / 255.0
    darkened = img.astype(np.float32) * (1.0 - 0.45 * soft[:, :, None])
    img[:] = np.clip(darkened, 0, 255).astype(np.uint8)
    cv2.ellipse(img, (cx, cy), (rx, ry), angle, 0, 360, (45, 45, 50), 1)
    return np.pi * rx * ry / (SIZE * SIZE)


def _add_scratch(img: np.ndarray, rng: random.Random, intensity: float) -> float:
    n = 2 + int(intensity * 6)
    area = 0.0
    for _ in range(n):
        x0, y0 = rng.randint(20, SIZE - 40), rng.randint(90, 200)
        length = rng.randint(15, 25 + int(intensity * 60))
        angle = rng.uniform(-0.4, 0.4)
        x1, y1 = x0 + int(length * np.cos(angle)), y0 + int(length * np.sin(angle))
        cv2.line(img, (x0, y0), (x1, y1), (220, 225, 235), rng.choice([1, 1, 2]))
        cv2.line(img, (x0 + 1, y0), (x1 + 1, y1), (30, 30, 30), 1)
        area += length * 2 / (SIZE * SIZE)
    return area


def _add_crack(img: np.ndarray, rng: random.Random, intensity: float) -> float:
    x, y = rng.randint(40, SIZE - 40), rng.randint(80, 180)
    area = 0.0
    for _ in range(3 + int(intensity * 4)):
        pts = [(x, y)]
        cx, cy = x, y
        for _ in range(rng.randint(4, 8)):
            cx += rng.randint(-18, 18)
            cy += rng.randint(-10, 14)
            pts.append((cx, cy))
        cv2.polylines(img, [np.array(pts)], False, (235, 240, 248), 1)
        area += len(pts) * 12 / (SIZE * SIZE)
    return area


def _add_glass_break(img: np.ndarray, rng: random.Random, intensity: float) -> float:
    cx, cy = rng.randint(90, 200), rng.randint(60, 110)
    r = int(10 + intensity * 22)
    area = 0.0
    for angle in range(0, 360, rng.randint(20, 40)):
        x1 = cx + int(r * np.cos(np.radians(angle)))
        y1 = cy + int(r * np.sin(np.radians(angle)))
        cv2.line(img, (cx, cy), (x1, y1), (240, 245, 252), 1)
        area += r / (SIZE * SIZE)
    cv2.circle(img, (cx, cy), rng.randint(3, 6), (250, 250, 253), -1)
    return r * r * 9 / (SIZE * SIZE)


DAMAGE_FNS = {
    "scratch": _add_scratch,
    "dent": _add_dent,
    "crack": _add_crack,
    "glass_break": _add_glass_break,
}


def generate_sample(rng: random.Random) -> Sample:
    damage_kind = rng.choice(["none", "none", "scratch", "dent", "crack", "glass_break", "multiple"])
    img, car_mask = _car_body(rng)
    if damage_kind == "none":
        return Sample(img, "none", "none")
    if damage_kind == "multiple":
        kinds = rng.sample(list(DAMAGE_FNS.keys()), 2)
    else:
        kinds = [damage_kind]
    total_area = 0.0
    for k in kinds:
        intensity = rng.uniform(0.2, 1.0)
        total_area += DAMAGE_FNS[k](img, rng, intensity)
    return Sample(img, "multiple" if len(kinds) > 1 else kinds[0],
                  _severity_from_area(total_area))


def generate(out_dir: Path = OUT_DIR, n_train: int = 700, n_val: int = 180, seed: int = 42) -> dict:
    """Génère le jeu synthétique train/val ; retourne un résumé."""
    rng = random.Random(seed)
    counts: dict[str, dict[str, int]] = {}
    for split, n in (("train", n_train), ("val", n_val)):
        split_dir = out_dir / split
        split_dir.mkdir(parents=True, exist_ok=True)
        labels = []
        for i in range(n):
            sample = generate_sample(rng)
            fname = f"{split}-{i:05d}-{sample.damage_type}-{sample.severity}.png"
            cv2.imwrite(str(split_dir / fname), sample.image)
            labels.append({
                "file": fname,
                "damage_type": sample.damage_type,
                "severity": sample.severity,
            })
            counts.setdefault(sample.damage_type, {}).setdefault(sample.severity, 0)
            counts[sample.damage_type][sample.severity] += 1
        import json as _json

        (split_dir / "labels.json").write_text(
            _json.dumps(labels, indent=1), encoding="utf-8"
        )
    return {"out_dir": str(out_dir), "n_train": n_train, "n_val": n_val,
            "distribution": counts}


if __name__ == "__main__":
    import json

    summary = generate()
    print(json.dumps(summary, indent=2, ensure_ascii=False))
