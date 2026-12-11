"""Extraction de caractéristiques images de dommages — partagée entre
l'entraînement (backend/ml) et l'inférence (pipeline).

Deux voies complémentaires, honnêtement distinguées :
  1. Détection de marqueurs synthétiques (zones rouges) pour les
     illustrations SVG du dossier de démonstration ;
  2. Classifieur entraîné (features CV + HOG) pour les photographies.

La fonction `extract_features` est identique au moment de l'entraînement
et au moment de la prédiction (aucune dérive de schéma possible).
"""
from __future__ import annotations

from typing import Any

import numpy as np


def load_image(path: str) -> np.ndarray:
    """Charge une image (PNG/JPG/rendu SVG) en BGR uint8."""
    import cv2

    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        try:
            from PIL import Image

            pil = Image.open(path).convert("RGB")
            img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
        except Exception as exc:  # pragma: no cover
            raise ValueError(f"Image illisible : {path}") from exc
    return img


def red_marker_mask(img: np.ndarray) -> np.ndarray:
    """Masque des zones rouges saturées (marqueurs de dommage synthétiques)."""
    import cv2

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    lower1 = np.array([0, 90, 80])
    upper1 = np.array([12, 255, 255])
    lower2 = np.array([170, 90, 80])
    upper2 = np.array([179, 255, 255])
    m1 = cv2.inRange(hsv, lower1, upper1)
    m2 = cv2.inRange(hsv, lower2, upper2)
    return cv2.morphologyEx(m1 | m2, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))


def looks_like_diagram(img: np.ndarray) -> bool:
    """True si l'image ressemble à une illustration vectorielle (fond uniforme)."""
    import cv2

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hist = np.bincount(gray.flatten() // 8, minlength=32)
    dominant = hist.max() / max(1, gray.size)
    return dominant > 0.45


def red_marker_analysis(img: np.ndarray) -> dict[str, Any]:
    """Analyse des marqueurs rouges : ratio, bbox principale, pixel count."""
    import cv2

    mask = red_marker_mask(img)
    total = int(mask.size)
    marked = int((mask > 0).sum())
    result: dict[str, Any] = {
        "red_ratio": marked / total,
        "has_marker": marked > 0,
        "bbox": None,
        "zone_label": None,
    }
    if marked > 0:
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            biggest = max(contours, key=cv2.contourArea)
            x, y, w, h = cv2.boundingRect(biggest)
            H, W = img.shape[:2]
            result["bbox"] = [x, y, w, h]
            result["zone_label"] = spatial_zone_label(x + w / 2, y + h / 2, W, H)
            result["marker_pixels"] = marked
    return result


def spatial_zone_label(cx: float, cy: float, W: float, H: float) -> str:
    """Nom de zone approximatif selon la position du dommage dans l'image."""
    horizontal = "gauche" if cx < W / 3 else ("droite" if cx > 2 * W / 3 else "centre")
    vertical = "avant" if cy > 2 * H / 3 else ("arriere" if cy < H / 3 else "milieu")
    if vertical == "milieu":
        return f"flanc {horizontal}"
    return f"{vertical} {horizontal}"


def extract_features(img: np.ndarray) -> np.ndarray:
    """Vecteur de caractéristiques CV pour le classifieur entraîné.

    Dimensions fixes (ordre figé — voir FEATURE_NAMES) : stats couleur,
    densité de contours, ratio rouge, blobs sombres, HOG b-échelle
    (cellules 16 px et 8 px, tronqué) pour capturer à la fois la forme
    globale du dommage et ses micro-textures (rayures, fissures).
    """
    import cv2
    from skimage.feature import hog

    img = cv2.resize(img, (256, 256))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    red = red_marker_mask(img)
    red_ratio = float((red > 0).mean())

    edges = cv2.Canny(gray, 80, 180)
    edge_density = float((edges > 0).mean())

    dark_ratio = float((gray < 60).mean())
    bright_ratio = float((gray > 230).mean())

    sat = hsv[:, :, 1] / 255.0
    sat_mean = float(sat.mean())

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    areas = sorted((cv2.contourArea(c) for c in contours), reverse=True)[:6]
    areas_norm = [a / (256 * 256) for a in areas] + [0.0] * (6 - len(areas))

    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())  # netteté

    # HOG b-échelle : grosses cellules (forme) + fines cellules (texture)
    h16 = hog(gray, orientations=8, pixels_per_cell=(16, 16),
              cells_per_block=(2, 2), block_norm="L2-Hys", feature_vector=True)
    h8 = hog(gray, orientations=6, pixels_per_cell=(8, 8),
             cells_per_block=(2, 2), block_norm="L2-Hys", feature_vector=True)
    h16 = h16[:256]
    h8 = h8[:256]

    return np.concatenate([
        np.array([
            red_ratio, edge_density, dark_ratio, bright_ratio, sat_mean, lap_var,
            *areas_norm,
        ], dtype=np.float32),
        h16.astype(np.float32),
        h8.astype(np.float32),
    ])


FEATURE_NAMES = (
    ["red_ratio", "edge_density", "dark_ratio", "bright_ratio", "sat_mean", "sharpness",
     "c0_area", "c1_area", "c2_area", "c3_area", "c4_area", "c5_area"]
    + [f"hog16_{i}" for i in range(256)]
    + [f"hog8_{i}" for i in range(256)]
)

FEATURE_DIM = len(FEATURE_NAMES)
