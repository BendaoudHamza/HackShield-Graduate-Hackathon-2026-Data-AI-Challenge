"""Agent image : produit une preuve de dommage a partir d'une piece jointe image.

Deux modes :
- SVG (illustrations synthetiques du kit) : lecture des metadonnees textuelles
  (<title>, <desc>, <text>) pour en deduire la zone et la presence d'un dommage ;
- photo (.jpg, .png, .webp) : detection des dommages avec un modele YOLO
  entraine sur les classes VehiDE.

Si l'image est inexploitable, l'agent leve LowQuality.
"""

import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

from vericlaim.models import Evidence


class LowQuality(Exception):
    """L'image ne permet pas une analyse fiable."""


# Chemin du modele de detection, configurable par variable d'environnement.
# Le chemin par defaut part de la racine du projet : il fonctionne quel que soit
# le dossier depuis lequel on lance le code.
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = ROOT / "models" / "damage_yolo.pt"
MODEL_ENV_VAR = "VERICLAIM_DAMAGE_MODEL"

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MIN_IMAGE_SIZE = 224

# Zones reconnues, de la plus precise a la plus generale
ZONES = [
    "portiere avant gauche",
    "portiere avant droite",
    "portiere arriere gauche",
    "portiere arriere droite",
    "aile avant gauche",
    "aile avant droite",
    "pare-chocs avant",
    "pare-chocs arriere",
    "capot",
    "coffre",
    "arriere",
    "avant",
]
UNKNOWN_ZONE = "inconnue"

# Expressions indiquant l'absence de dommage
NO_DAMAGE_WORDS = ("intact", "aucun dommage", "sans dommage")

# Traduction des classes VehiDE
VEHIDE_LABELS = {
    "mat_bo_phan": "piece manquante",
    "rach": "dechirure",
    "mop_lom": "bosse",
    "tray_son": "rayure",
    "thung": "perforation",
    "vo_kinh": "vitre brisee",
    "be_den": "phare casse",
}

SVG_NS = "{http://www.w3.org/2000/svg}"


def _slug(texte: str) -> str:
    """Transforme un nom de fichier en identifiant compatible (a-z, 0-9, tirets)."""
    texte = _normalize(texte)
    return re.sub(r"[^a-z0-9]+", "-", texte).strip("-") or "image"


def _normalize(texte: str) -> str:
    """Minuscules et suppression des accents."""
    texte = unicodedata.normalize("NFKD", texte.lower())
    return "".join(c for c in texte if not unicodedata.combining(c))


def _detect_zone(texte: str) -> str:
    """Retourne la premiere zone reconnue dans le texte, ou 'inconnue'."""
    # Les tirets sont traites comme des espaces ("pare-chocs" = "pare chocs")
    texte = texte.replace("-", " ")
    for zone in ZONES:
        motif = r"\b" + re.escape(zone.replace("-", " ")) + r"\b"
        if re.search(motif, texte):
            return zone
    return UNKNOWN_ZONE


def _build_claim(damage: bool, zone: str, detail: str) -> str:
    """Phrase en francais decrivant le constat."""
    if damage:
        return f"L'image montre un dommage ({detail}) sur la zone : {zone}."
    return f"L'image ne montre pas de dommage notable sur la zone : {zone}."


def _analyze_svg(path: Path) -> tuple[dict, float]:
    """Analyse une illustration SVG a partir de ses metadonnees textuelles."""
    try:
        racine = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as erreur:
        raise LowQuality(f"SVG illisible : {path.name} ({erreur})") from erreur

    morceaux = []
    for balise in ("title", "desc", "text"):
        for element in racine.iter(SVG_NS + balise):
            morceaux.append("".join(element.itertext()))
        # SVG sans espace de noms
        for element in racine.iter(balise):
            morceaux.append("".join(element.itertext()))
    texte = _normalize(" ".join(morceaux))

    zone = _detect_zone(texte)
    sans_dommage = any(mot in texte for mot in NO_DAMAGE_WORDS)
    attributes = {
        "zone": zone,
        "damage_detected": not sans_dommage,
        "severity": "none" if sans_dommage else "moderate",
        "method": "svg-metadata-fallback",
    }
    confiance = 0.4 if zone == UNKNOWN_ZONE else 0.6
    return attributes, confiance


def _severity(ratio: float) -> str:
    """Gravite selon la part de l'image couverte par les dommages."""
    if ratio <= 0:
        return "none"
    if ratio < 0.05:
        return "minor"
    if ratio < 0.2:
        return "moderate"
    return "severe"


def _analyze_photo(path: Path) -> tuple[dict, float]:
    """Analyse une photo avec le modele YOLO VehiDE."""
    model_path = Path(os.environ.get(MODEL_ENV_VAR, DEFAULT_MODEL_PATH))
    if not model_path.is_file():
        raise LowQuality("modele image absent")

    # Imports locaux : dependances lourdes, utiles seulement pour les photos
    from PIL import Image
    from ultralytics import YOLO

    try:
        with Image.open(path) as image:
            largeur, hauteur = image.size
    except Exception as erreur:
        raise LowQuality(f"image illisible : {path.name} ({erreur})") from erreur
    if largeur < MIN_IMAGE_SIZE or hauteur < MIN_IMAGE_SIZE:
        raise LowQuality(f"image trop petite : {largeur}x{hauteur} px")

    resultat = YOLO(str(model_path))(str(path), verbose=False)[0]

    detections = []
    surface_boites = 0.0
    for boite in resultat.boxes:
        x1, y1, x2, y2 = (float(v) for v in boite.xyxy[0].tolist())
        classe = resultat.names[int(boite.cls[0])]
        detections.append({
            "label": VEHIDE_LABELS.get(classe, classe),
            "class": classe,
            "confidence": round(float(boite.conf[0]), 3),
            "box": [round(x1), round(y1), round(x2), round(y2)],
        })
        surface_boites += max(0.0, x2 - x1) * max(0.0, y2 - y1)

    ratio = surface_boites / float(largeur * hauteur)
    attributes = {
        # Le modele detecte des types de dommages, pas des zones du vehicule
        "zone": UNKNOWN_ZONE,
        "damage_detected": bool(detections),
        "severity": _severity(ratio),
        "detections": detections,
        "method": "yolo-vehide",
    }
    if detections:
        confiance = max(d["confidence"] for d in detections)
    else:
        confiance = 0.6
    return attributes, confiance


def run(path: Path) -> list[Evidence]:
    """Retourne une preuve image ; leve LowQuality si l'image est inexploitable."""
    path = Path(path)
    extension = path.suffix.lower()

    if extension == ".svg":
        attributes, confiance = _analyze_svg(path)
        detail = attributes["severity"]
    elif extension in PHOTO_EXTENSIONS:
        attributes, confiance = _analyze_photo(path)
        types = sorted({d["label"] for d in attributes["detections"]})
        detail = ", ".join(types + [f"gravite {attributes['severity']}"])
    else:
        raise LowQuality(f"format d'image non pris en charge : {path.name}")

    return [Evidence(
        evidence_id=f"ev-img-{_slug(path.stem)}",
        source_type="image",
        source_ref=f"{path.name}#{attributes['method']}",
        claim=_build_claim(attributes["damage_detected"], attributes["zone"], detail),
        confidence=confiance,
        attributes=attributes,
    )]
