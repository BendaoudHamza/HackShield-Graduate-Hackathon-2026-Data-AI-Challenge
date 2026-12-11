"""Agent images (modalite "photos de dommages").

Lit UNE image et ecrit des preuves structurees (Evidence) pour l'EvidenceStore.
Il ne prend aucune decision : il decrit ce qu'il voit, avec une confiance.

Trois chemins :
  1. SVG synthetique du kit (data/sample-claim) : analyse de la structure du dessin
     (zone rouge = dommage, textes/titre = zone du vehicule). Pas de modele.
  2. Photo (jpg/png) : controle qualite, puis detection/segmentation YOLOv8n-seg
     entraine sur VehiDE (models/vehide_yolov8n_seg_best.pt).
  3. Echec : etat explicite, jamais de conclusion inventee
       - invalid_input     : fichier absent ou format non supporte
       - low_quality       : illisible, trop flou, trop sombre/clair, trop petit
       - extraction_failed : modele indisponible ou erreur pendant l'analyse

Seuils issus de l'EDA (notebooks/02_vehide_eda.ipynb, results/vision/eda/eda_summary.json).
"""
from __future__ import annotations

import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from vericlaim.config import ROOT
from vericlaim.schemas import ErrorState, Evidence

# --- Seuils (justifies par l'EDA) --------------------------------------------
SHARPNESS_MIN = 108.0        # variance du Laplacien : 5 % des images VehiDE les plus floues
BRIGHTNESS_RANGE = (20.0, 235.0)
MIN_SIDE_PX = 224
SEVERITY_THRESHOLDS = (0.0043, 0.0314)   # surface relative : leger < 0,43 % <= modere < 3,1 % <= severe
DETECTION_CONF = 0.25
MAX_SVG_BYTES = 2_000_000

DEFAULT_MODEL = ROOT / "models" / "vehide_yolov8n_seg_best.pt"
SUPPORTED_RASTER = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# Classes du modele (ordre = vericlaim/vision/convert_vehide.py)
DAMAGE_LABELS_FR = {
    "rayure": "rayure / peinture abimee", "bosse": "bosse", "dechirure": "dechirure",
    "piece_manquante": "piece manquante", "phare_casse": "phare casse",
    "perforation": "perforation", "vitre_brisee": "vitre brisee",
}
SEVERITY_FR = {"none": "aucun", "minor": "leger", "moderate": "modere", "severe": "severe"}


@dataclass
class ImageAnalysis:
    """Resultat de l'agent : statut, preuves, problemes constates et latence."""
    source_ref: str
    status: str                                   # "ok" ou un ErrorState
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    latency_ms: float = 0.0

    def to_dict(self) -> dict:
        return {"source_ref": self.source_ref, "status": self.status, "issues": self.issues,
                "latency_ms": round(self.latency_ms, 1),
                "evidences": [e.model_dump() for e in self.evidences]}


@dataclass
class Detection:
    label: str            # nom de classe du modele (ex. "bosse")
    confidence: float
    rel_area: float       # surface du masque (ou de la boite) / surface de l'image
    center: tuple[float, float]   # centre relatif (x, y) dans [0, 1]


class DamageDetector(Protocol):
    def detect(self, path: Path) -> list[Detection]: ...


# --- Utilitaires -------------------------------------------------------------
def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "x"


def severity_from_area(rel_area: float) -> str:
    low, high = SEVERITY_THRESHOLDS
    if rel_area <= 0:
        return "none"
    return "minor" if rel_area < low else "moderate" if rel_area < high else "severe"


def position_label(center: tuple[float, float]) -> str:
    """Position dans la PHOTO (pas une piece du vehicule) : gauche/centre/droite, haut/bas."""
    x, y = center
    h = "gauche" if x < 1 / 3 else "droite" if x > 2 / 3 else "centre"
    v = "haut" if y < 1 / 3 else "bas" if y > 2 / 3 else "milieu"
    return f"{v}-{h}"


# --- Chemin 1 : SVG synthetique ------------------------------------------------
def _is_red(color: str | None) -> bool:
    if not color or not color.startswith("#") or len(color) not in (4, 7):
        return False
    c = color[1:]
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return r > 150 and r - max(g, b) > 80


def _path_bbox_area(d: str) -> float:
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", d or "")]
    xs, ys = nums[0::2], nums[1::2]
    if len(xs) < 2 or len(ys) < 2:
        return 0.0
    return (max(xs) - min(xs)) * (max(ys) - min(ys))


def analyze_svg(path: Path, ref: str) -> ImageAnalysis:
    if path.stat().st_size > MAX_SVG_BYTES:
        return ImageAnalysis(ref, ErrorState.LOW_QUALITY.value, issues=["SVG trop volumineux"])
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
    except ET.ParseError as e:
        return ImageAnalysis(ref, ErrorState.LOW_QUALITY.value, issues=[f"SVG illisible : {e}"])

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    texts = [(el.text or "").strip() for el in root.iter() if local(el.tag) in ("title", "desc", "text")]
    corpus = " ".join(t for t in texts if t).lower()
    try:
        width = float(root.get("width", "0")) or 1.0
        height = float(root.get("height", "0")) or 1.0
    except ValueError:
        width = height = 1.0
    red_area = sum(_path_bbox_area(el.get("d", "")) if local(el.tag) == "path" else
                   float(el.get("width", 0)) * float(el.get("height", 0))
                   for el in root.iter() if local(el.tag) in ("path", "rect") and _is_red(el.get("fill")))
    rel_area = red_area / (width * height)

    zone = None
    for candidate in ("portiere avant gauche", "pare-chocs avant", "arriere", "avant"):
        if candidate in corpus:
            zone = candidate
            break
    no_damage = "aucun dommage" in corpus or "sans dommage" in corpus
    stem = slug(path.stem)

    if rel_area > 0 and not no_damage:
        sev = severity_from_area(rel_area)
        ev = Evidence(
            evidence_id=f"ev-image-{stem}-damage",
            source_type="image", source_ref=f"{ref}#{slug(zone or 'zone')}",
            claim=f"L'image montre un dommage {SEVERITY_FR[sev]} sur la zone : {zone or 'non precisee'}.",
            confidence=0.9,
            attributes={"damage_detected": True, "zone": zone, "severity": sev,
                        "rel_area": round(rel_area, 4), "method": "svg-structure"},
        )
    else:
        ev = Evidence(
            evidence_id=f"ev-image-{stem}-clear",
            source_type="image", source_ref=f"{ref}#{slug(zone or 'vue')}",
            claim=f"L'image ne montre pas de dommage notable (zone : {zone or 'non precisee'}).",
            confidence=0.86,
            attributes={"damage_detected": False, "zone": zone, "severity": "none", "method": "svg-structure"},
        )
    return ImageAnalysis(ref, "ok", [ev])


# --- Chemin 2 : photo ---------------------------------------------------------
def jpeg_truncated(path: Path) -> bool:
    """Un JPEG complet se termine par le marqueur EOI (FF D9), eventuellement suivi d'octets de bourrage.
    Les fichiers tronques de VehiDE ("Corrupt JPEG data: premature end") ne l'ont pas."""
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - 1024))
        tail = fh.read().rstrip(b"\x00\r\n ")
    return not tail.endswith(b"\xff\xd9")


def check_quality(path: Path) -> tuple[dict, list[str]]:
    """Controle qualite : lisibilite, taille, nettete, luminosite."""
    import cv2
    import numpy as np
    from PIL import Image

    issues = []
    if path.suffix.lower() in (".jpg", ".jpeg") and jpeg_truncated(path):
        issues.append("fichier JPEG tronque ou corrompu (marqueur de fin absent)")
    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        w, h = im.size
        gray = np.asarray(im.convert("L").resize((512, max(1, int(512 * h / w)))))
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    if min(w, h) < MIN_SIDE_PX:
        issues.append(f"image trop petite ({w}x{h} px)")
    if sharpness < SHARPNESS_MIN:
        issues.append(f"image trop floue (nettete {sharpness:.0f} < {SHARPNESS_MIN:.0f})")
    if not BRIGHTNESS_RANGE[0] <= brightness <= BRIGHTNESS_RANGE[1]:
        issues.append(f"exposition anormale (luminosite moyenne {brightness:.0f})")
    return {"width": w, "height": h, "sharpness": round(sharpness, 1), "brightness": round(brightness, 1)}, issues


class YoloDamageDetector:
    """Detecteur YOLOv8n-seg entraine sur VehiDE (charge une seule fois)."""

    def __init__(self, weights: Path = DEFAULT_MODEL, conf: float = DETECTION_CONF, imgsz: int = 640):
        if not Path(weights).exists():
            raise FileNotFoundError(f"modele introuvable : {weights}")
        from ultralytics import YOLO
        self.model = YOLO(str(weights))
        self.conf, self.imgsz = conf, imgsz

    def detect(self, path: Path) -> list[Detection]:
        r = self.model.predict(str(path), conf=self.conf, imgsz=self.imgsz, device="cpu", verbose=False)[0]
        h, w = r.orig_shape
        out = []
        for i, box in enumerate(r.boxes):
            x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
            if r.masks is not None:
                area = float(r.masks.data[i].sum()) / (r.masks.data.shape[1] * r.masks.data.shape[2])
            else:
                area = (x2 - x1) * (y2 - y1) / (w * h)
            out.append(Detection(label=r.names[int(box.cls)], confidence=float(box.conf),
                                 rel_area=area, center=((x1 + x2) / 2 / w, (y1 + y2) / 2 / h)))
        return out


_DEFAULT_DETECTOR: DamageDetector | None = None


def get_default_detector() -> DamageDetector:
    global _DEFAULT_DETECTOR
    if _DEFAULT_DETECTOR is None:
        _DEFAULT_DETECTOR = YoloDamageDetector()
    return _DEFAULT_DETECTOR


def analyze_photo(path: Path, ref: str, detector: DamageDetector | None) -> ImageAnalysis:
    stem = slug(path.stem)
    try:
        quality, issues = check_quality(path)
    except Exception as e:
        return ImageAnalysis(ref, ErrorState.LOW_QUALITY.value, issues=[f"image illisible ({type(e).__name__})"])

    quality_ev = Evidence(
        evidence_id=f"ev-image-{stem}-quality", source_type="image", source_ref=ref,
        claim=("La photo est exploitable." if not issues else "La photo est inexploitable : " + "; ".join(issues) + "."),
        confidence=0.95, attributes={**quality, "usable": not issues},
    )
    if issues:
        # On n'analyse pas une photo inexploitable : pas de conclusion inventee.
        return ImageAnalysis(ref, ErrorState.LOW_QUALITY.value, [quality_ev], issues)

    try:
        det = detector or get_default_detector()
        detections = det.detect(path)
    except Exception as e:
        return ImageAnalysis(ref, ErrorState.EXTRACTION_FAILED.value, [quality_ev],
                             [f"detecteur indisponible ou en erreur : {e}"])

    evidences = [quality_ev]
    for i, d in enumerate(sorted(detections, key=lambda d: -d.confidence), start=1):
        sev = severity_from_area(d.rel_area)
        label_fr = DAMAGE_LABELS_FR.get(d.label, d.label)
        pos = position_label(d.center)
        evidences.append(Evidence(
            evidence_id=f"ev-image-{stem}-d{i}-{slug(d.label)}", source_type="image",
            source_ref=f"{ref}#det-{i}",
            claim=f"Dommage detecte : {label_fr}, gravite {SEVERITY_FR[sev]}, position {pos} de la photo.",
            confidence=round(d.confidence, 3),
            attributes={"damage_detected": True, "damage_type": d.label, "severity": sev,
                        "rel_area": round(d.rel_area, 5), "position": pos, "method": "yolov8n-seg-vehide"},
        ))
    if not detections:
        evidences.append(Evidence(
            evidence_id=f"ev-image-{stem}-no-damage", source_type="image", source_ref=ref,
            claim=f"Aucun dommage detecte au-dessus du seuil de confiance {getattr(det, 'conf', DETECTION_CONF)}.",
            confidence=0.6,  # l'absence de detection est une preuve faible
            attributes={"damage_detected": False, "severity": "none", "method": "yolov8n-seg-vehide"},
        ))
    return ImageAnalysis(ref, "ok", evidences)


# --- Point d'entree -------------------------------------------------------------
def analyze_image(path: str | Path, source_ref: str | None = None,
                  detector: DamageDetector | None = None) -> ImageAnalysis:
    """Analyse une image et renvoie statut + preuves. Ne leve jamais d'exception."""
    t0 = time.perf_counter()
    path = Path(path)
    ref = source_ref or path.name
    if not path.exists():
        res = ImageAnalysis(ref, ErrorState.INVALID_INPUT.value, issues=[f"fichier absent : {path.name}"])
    elif path.suffix.lower() == ".svg":
        res = analyze_svg(path, ref)
    elif path.suffix.lower() in SUPPORTED_RASTER:
        res = analyze_photo(path, ref, detector)
    else:
        res = ImageAnalysis(ref, ErrorState.INVALID_INPUT.value, issues=[f"format non supporte : {path.suffix}"])
    res.latency_ms = (time.perf_counter() - t0) * 1000
    return res


if __name__ == "__main__":
    # Usage : python -m vericlaim.agents.image_agent chemin/image1.jpg [image2.svg ...]
    for p in sys.argv[1:]:
        print(json.dumps(analyze_image(p).to_dict(), indent=2, ensure_ascii=False))
