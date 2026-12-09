"""Modele de vision entraine sur VehiDE (dommages automobiles).

Approche adaptee a une machine sans GPU :
- un reseau pre-entraine sur ImageNet (MobileNetV3-Large, torchvision) sert d'extracteur
  de caracteristiques (fige, 960 dimensions) ;
- deux classifieurs lineaires (regression logistique) entraines sur les annotations VehiDE :
  (a) zone endommagee / non endommagee, (b) type de dommage (7 classes) ;
- sur une photo, une grille de 14 zones (image entiere, 2x2, 3x3) est analysee ; le score photo
  agrege les zones (regle "aggregation" du fichier .json) et est compare au seuil choisi sur le
  split de reglage (v2 : seuil fixe pour <= 15 % de fausses alertes sur tune).

Les tetes de classification sont stockees en .npz (poids numeriques, pas de pickle).
Une photo seule ne permet pas de savoir de quel cote du vehicule se trouve le dommage :
`zones` reste vide : seule une vue declaree par l'assure (prise de vue guidee) permet le
controle "zone devis / zone image" ; sinon le dossier part en revue humaine.

Dependance optionnelle : torch + torchvision (requirements-vision.txt).
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .vision import DamagePrediction

CLASSES_VI = ["tray_son", "mop_lom", "rach", "mat_bo_phan", "be_den", "thung", "vo_kinh"]
CLASS_EN = {"tray_son": "scratch", "mop_lom": "dent", "rach": "tear", "mat_bo_phan": "missing_part",
            "be_den": "broken_lamp", "thung": "puncture", "vo_kinh": "broken_glass"}
SEVERE_LABELS = {"missing_part", "broken_glass", "puncture"}
MODERATE_LABELS = {"dent", "tear", "broken_lamp"}
MAX_SIDE = 800       # les photos sont reduites a 800 px de cote max avant decoupe
INPUT = 224          # taille d'entree du reseau
MODEL_NAME = "vehide-mobilenetv3-linear"


# --------------------------------------------------------------------------- backbone

class Backbone:
    """MobileNetV3-Large pre-entraine (ImageNet), sans la tete de classification."""

    def __init__(self, threads: int | None = None):
        import torch
        from torchvision.models import MobileNet_V3_Large_Weights, mobilenet_v3_large

        if threads:
            torch.set_num_threads(threads)
        self.torch = torch
        weights = MobileNet_V3_Large_Weights.IMAGENET1K_V2
        net = mobilenet_v3_large(weights=weights)
        net.classifier = torch.nn.Identity()
        self.net = net.eval()
        self.mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        self.std = np.array([0.229, 0.224, 0.225], dtype=np.float32)

    def embed(self, crops: list[Image.Image], batch: int = 64) -> np.ndarray:
        out = []
        for i in range(0, len(crops), batch):
            arr = np.stack([(np.asarray(c.convert("RGB").resize((INPUT, INPUT), Image.BILINEAR),
                                        dtype=np.float32) / 255.0 - self.mean) / self.std
                            for c in crops[i:i + batch]]).transpose(0, 3, 1, 2)
            with self.torch.inference_mode():
                out.append(self.net(self.torch.from_numpy(arr)).numpy())
        return np.concatenate(out) if out else np.zeros((0, 960), dtype=np.float32)


# --------------------------------------------------------------------------- decoupes

def load_resized(path: str | Path) -> tuple[Image.Image, float]:
    img = Image.open(path).convert("RGB")
    scale = min(1.0, MAX_SIDE / max(img.size))
    if scale < 1.0:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.BILINEAR)
    return img, scale


def grid_boxes(w: int, h: int) -> list[tuple[int, int, int, int]]:
    boxes = [(0, 0, w, h)]
    for n in (2, 3):
        bw, bh = w / n, h / n
        boxes += [(round(i * bw), round(j * bh), round((i + 1) * bw), round((j + 1) * bh))
                  for j in range(n) for i in range(n)]
    return boxes


def damage_mask(regions: list[dict], size: tuple[int, int], scale: float) -> Image.Image:
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for r in regions:
        pts = [(x * scale, y * scale) for x, y in zip(r["all_x"], r["all_y"])]
        if len(pts) >= 3:
            d.polygon(pts, fill=255)
    return mask


def training_crops(img: Image.Image, scale: float, regions: list[dict], rng: random.Random,
                   neg_per_image: int = 3, margin: float = 0.1, min_side: int = 24):
    """Decoupes positives (boite de chaque region annotee) et negatives (zones sans dommage)."""
    w, h = img.size
    pos, labels, sizes = [], [], []
    for r in regions:
        if r.get("class") not in CLASSES_VI or len(r["all_x"]) < 3:
            continue
        x0, x1 = min(r["all_x"]) * scale, max(r["all_x"]) * scale
        y0, y1 = min(r["all_y"]) * scale, max(r["all_y"]) * scale
        mx, my = (x1 - x0) * margin, (y1 - y0) * margin
        box = (max(0, int(x0 - mx)), max(0, int(y0 - my)), min(w, int(x1 + mx)), min(h, int(y1 + my)))
        if box[2] - box[0] < min_side or box[3] - box[1] < min_side:
            continue
        pos.append(img.crop(box))
        labels.append(CLASSES_VI.index(r["class"]))
        sizes.append((box[2] - box[0], box[3] - box[1]))
    neg = []
    if sizes:
        mask = np.asarray(damage_mask(regions, (w, h), scale)) > 0
        for _ in range(neg_per_image):
            for _try in range(25):
                bw, bh = rng.choice(sizes)
                bw, bh = max(min_side * 2, min(w, bw)), max(min_side * 2, min(h, bh))
                if bw >= w or bh >= h:
                    break
                x, y = rng.randint(0, w - bw), rng.randint(0, h - bh)
                if mask[y:y + bh, x:x + bw].mean() < 0.02:  # moins de 2 % de pixels endommages
                    neg.append(img.crop((x, y, x + bw, y + bh)))
                    break
    return pos, labels, neg


# --------------------------------------------------------------------------- agregation photo

def _overlap_parents() -> dict[int, list[int]]:
    """Pour chaque case 3x3 (index 5..13), les quarts 2x2 (index 1..4) qui la recouvrent."""
    par = {}
    for j in range(3):
        for i in range(3):
            qs = []
            for qj in range(2):
                for qi in range(2):
                    ox = min((i + 1) / 3, (qi + 1) / 2) - max(i / 3, qi / 2)
                    oy = min((j + 1) / 3, (qj + 1) / 2) - max(j / 3, qj / 2)
                    if ox > 0 and oy > 0:
                        qs.append(1 + qj * 2 + qi)
            par[5 + j * 3 + i] = qs
    return par


_PARENTS = _overlap_parents()


def agg_overlap(S: np.ndarray) -> np.ndarray:
    """Score photo = meilleur accord entre deux zones qui se recoupent (min des deux scores)."""
    S = np.atleast_2d(S)
    best = np.minimum(S[:, 1:5].max(axis=1), S[:, 0])
    for c, qs in _PARENTS.items():
        best = np.maximum(best, np.minimum(S[:, c], S[:, qs].max(axis=1)))
    return best


AGGREGATIONS = {
    "max": lambda S: np.atleast_2d(S).max(axis=1),                       # v1 : une seule zone suffit
    "second": lambda S: np.sort(np.atleast_2d(S), axis=1)[:, -2],        # au moins deux zones
    "overlap": agg_overlap,                                               # deux zones qui se recoupent
}


# --------------------------------------------------------------------------- tetes lineaires

def softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


@dataclass
class LinearHead:
    mean: np.ndarray
    scale: np.ndarray
    coef: np.ndarray      # (k, d) ; k = 1 pour binaire
    intercept: np.ndarray

    def logits(self, x: np.ndarray) -> np.ndarray:
        return ((x - self.mean) / self.scale) @ self.coef.T + self.intercept

    def proba_binary(self, x: np.ndarray) -> np.ndarray:
        return 1 / (1 + np.exp(-self.logits(x)[:, 0]))

    def proba_multi(self, x: np.ndarray) -> np.ndarray:
        return softmax(self.logits(x))

    @classmethod
    def from_sklearn(cls, scaler, clf) -> "LinearHead":
        return cls(scaler.mean_.astype(np.float32), scaler.scale_.astype(np.float32),
                   clf.coef_.astype(np.float32), clf.intercept_.astype(np.float32))


def save_heads(path: str | Path, damage: LinearHead, dtype: LinearHead, meta: dict) -> None:
    path = Path(path)
    np.savez_compressed(path.with_suffix(".npz"),
                        d_mean=damage.mean, d_scale=damage.scale, d_coef=damage.coef, d_int=damage.intercept,
                        t_mean=dtype.mean, t_scale=dtype.scale, t_coef=dtype.coef, t_int=dtype.intercept)
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------- modele complet

class VehideDamageModel:
    name = MODEL_NAME

    def __init__(self, path: str | Path, backbone: Backbone | None = None):
        path = Path(path)
        z = np.load(path.with_suffix(".npz"))
        self.damage = LinearHead(z["d_mean"], z["d_scale"], z["d_coef"], z["d_int"])
        self.dtype = LinearHead(z["t_mean"], z["t_scale"], z["t_coef"], z["t_int"])
        self.meta = json.loads(path.with_suffix(".json").read_text("utf-8"))
        self.threshold = float(self.meta["image_threshold"])
        self.aggregation = self.meta.get("aggregation", "max")  # v1 : "max"
        self.backbone = backbone or Backbone()

    def analyse(self, img: Image.Image) -> dict:
        boxes = grid_boxes(*img.size)
        feats = self.backbone.embed([img.crop(b) for b in boxes])
        p_dmg = self.damage.proba_binary(feats)
        p_type = self.dtype.proba_multi(feats)
        hit = p_dmg >= self.threshold
        score = float(AGGREGATIONS[self.aggregation](p_dmg)[0])
        damaged = score >= self.threshold
        labels: list[str] = []
        if damaged and hit.any():
            agg = (p_type[hit] * p_dmg[hit, None]).sum(axis=0)
            agg /= agg.sum()
            labels = [CLASS_EN[CLASSES_VI[i]] for i in np.argsort(agg)[::-1] if agg[i] >= 0.2][:3]
        return {"score": score, "damaged": bool(damaged), "labels": labels,
                "fraction": float(hit[1:].mean()), "p_type_full": p_type[0]}

    def predict(self, image_path: str) -> DamagePrediction:
        img, _ = load_resized(image_path)
        a = self.analyse(img)
        if not a["damaged"]:
            severity = "none"
        elif set(a["labels"]) & SEVERE_LABELS or a["fraction"] > 0.5:
            severity = "severe"
        elif set(a["labels"]) & MODERATE_LABELS:
            severity = "moderate"
        else:
            severity = "minor"
        # confiance = eloignement du seuil, dans [0.5, 1]
        conf = 0.5 + 0.5 * abs(a["score"] - self.threshold) / max(self.threshold, 1 - self.threshold)
        return DamagePrediction(damaged=a["damaged"], severity=severity, zones=[], labels=a["labels"],
                                confidence=round(min(1.0, conf), 3), model_name=MODEL_NAME)


def load_model(path: str | Path) -> VehideDamageModel:
    return VehideDamageModel(path)
