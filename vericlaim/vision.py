"""Vehicle damage analysis for up to 5 views (front, rear, left, right, top).

Models (local weights, no API). Every damage model present is run; overlapping detections of
two models are "confirmed":
  * damage  : models/damage/yolo11m-cardd-ft.pt - YOLO11m fine-tuned on CarDD (HF shanexf/car-damage-yolo11m-ft)
              models/damage/yolo11m-cardd.pt    - YOLO11m CarDD (ReverendBayes, MIT)
              models/damage/best.pt             - YOLOv8s-seg, 7 classes (team-trained on VehiDE-style data)
              models/rfdetr/checkpoint_damage.pth - RF-DETR Seg Medium (AutoScan AI, optional)
  * parts   : models/carparts/yolo11n-carparts-seg.pt - YOLO11n-seg, 23 car parts
              (Ultralytics carparts-seg dataset, AGPL-3.0)
              models/rfdetr/checkpoint_parts.pth - RF-DETR Seg Nano, 19 parts (AutoScan AI, optional)
  * plausibility filter + severity % thresholds: damage_rules.py (ported from AutoScan AI)

Location = car part whose mask overlaps the damage mask the most.
Severity = class weight x coverage of the damaged part (heuristic, NOT calibrated on
repair costs - see docs/DECISIONS.md).

SVG files from data/sample-claim are synthetic schematics, not photos: they are read with
a schematic parser (title/desc/text + red zone geometry) and flagged as such.
"""
from __future__ import annotations

import re
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from . import damage_rules
from .config import BLUR_MIN_VAR, DAMAGE_CONF, DAMAGE_MODEL, DAMAGE_MODEL_2, DAMAGE_MODEL_3, PARTS_CONF, PARTS_MODEL

VIEWS = ("front", "rear", "left", "right", "top")
VIEW_FR = {"front": "avant", "rear": "arriere", "left": "cote gauche", "right": "cote droit", "top": "dessus"}

DAMAGE_FR = {
    "bosse": "bosse (dent)", "dechirure": "dechirure (tear)", "phare_casse": "phare casse",
    "piece_manquante": "piece manquante", "rayure_peinture": "rayure de peinture",
    "trou": "trou (hole)", "vitre_brisee": "vitre brisee",
}
# Both damage models are mapped to one vocabulary.
NORMALIZE = {"bosse": "dent", "dechirure": "tear", "phare_casse": "broken_lamp", "piece_manquante": "missing_part",
             "rayure_peinture": "scratch", "trou": "hole", "vitre_brisee": "shattered_glass",
             "dent": "dent", "scratch": "scratch", "crack": "crack", "shattered_glass": "shattered_glass",
             "broken_lamp": "broken_lamp", "flat_tire": "flat_tire"}
LABEL_FR = {"dent": "bosse", "scratch": "rayure", "crack": "fissure", "tear": "dechirure", "hole": "trou",
            "missing_part": "piece manquante", "broken_lamp": "phare / feu casse", "shattered_glass": "vitre brisee",
            "flat_tire": "pneu creve"}
_SEV_ALIAS = {"dent": "bosse", "scratch": "rayure_peinture", "crack": "dechirure", "tear": "dechirure"}
# heavier classes need replacement rather than repair
CLASS_WEIGHT = {"rayure_peinture": 0.3, "bosse": 0.6, "dechirure": 0.8, "trou": 1.0,
                "piece_manquante": 1.0, "phare_casse": 0.9, "vitre_brisee": 0.9}

PART_FR = {
    "back_bumper": "pare-chocs arriere", "back_door": "porte arriere", "back_glass": "lunette arriere",
    "back_left_door": "porte arriere gauche", "back_left_light": "feu arriere gauche",
    "back_light": "feu arriere", "back_right_door": "porte arriere droite",
    "back_right_light": "feu arriere droit", "front_bumper": "pare-chocs avant",
    "front_door": "porte avant", "front_glass": "pare-brise", "front_left_door": "porte avant gauche",
    "front_left_light": "phare avant gauche", "front_light": "phare avant",
    "front_right_door": "porte avant droite", "front_right_light": "phare avant droit",
    "hood": "capot", "left_mirror": "retroviseur gauche", "object": "objet", "right_mirror": "retroviseur droit",
    "tailgate": "hayon", "trunk": "coffre", "wheel": "roue",
    "fender": "aile", "grille": "calandre", "roof": "toit", "running_board": "bas de caisse",
    "side_mirror": "retroviseur", "front_door_glass": "vitre porte avant", "back_door_glass": "vitre porte arriere",
    "quarter_panel": "aile arriere", "rear_door": "porte arriere",
}
BODY_PARTS = {"back_bumper", "back_door", "back_left_door", "back_right_door", "front_bumper",
              "front_door", "front_left_door", "front_right_door", "hood", "tailgate", "trunk"}
SEVERITY_ORDER = ["none", "minor", "moderate", "severe"]
PART_FAMILY = {
    "front": {"front_bumper", "hood", "front_glass", "front_light", "front_left_light", "front_right_light"},
    "rear": {"back_bumper", "trunk", "tailgate", "back_glass", "back_light", "back_left_light", "back_right_light"},
    "left": {"front_left_door", "back_left_door", "left_mirror", "front_left_light", "back_left_light"},
    "right": {"front_right_door", "back_right_door", "right_mirror", "front_right_light", "back_right_light"},
}
OPPOSITE = {"front": "rear", "rear": "front", "left": "right", "right": "left"}


# A front photo shows the bumper, hood and headlights; if the "front" slot mostly shows rear
# parts, the customer uploaded the wrong view (or a photo of another accident). The 1.5x
# margin and the 2 % minimum area avoid flagging a 3/4 photo where both families are visible.
def view_coherence(view: str, part_areas: dict[str, float]) -> dict[str, Any] | None:
    """Does the photo put in slot `view` actually show that side? Uses car-part mask areas
    (fractions of the image). Returns a mismatch description or None."""
    if view not in OPPOSITE or not part_areas:
        return None
    own = sum(a for p, a in part_areas.items() if p in PART_FAMILY[view])
    opp = sum(a for p, a in part_areas.items() if p in PART_FAMILY[OPPOSITE[view]])
    if opp > 0.02 and opp > 1.5 * own:
        return {"slot": view, "looks_like": OPPOSITE[view], "own_area": round(own, 3), "opposite_area": round(opp, 3)}
    return None


class VisionUnavailable(RuntimeError):
    pass


# ------------------------------------------------------------------ quality
def image_quality(img_bgr: np.ndarray) -> dict[str, Any]:
    import cv2

    # Sharpness = variance of the Laplacian (edges). It depends on resolution, so every photo is
    # first brought to 800 px on its long side; otherwise a 12 MP phone photo would always look
    # sharper than the same scene at 1080p.
    h, w = img_bgr.shape[:2]
    scale = 800 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(img_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else img_bgr
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    bright = float(gray.mean())
    issues = []
    if min(h, w) < 224:
        issues.append(f"resolution trop faible ({w}x{h})")
    if blur < BLUR_MIN_VAR:
        issues.append(f"image floue (nettete {blur:.0f} < {BLUR_MIN_VAR:.0f})")
    if bright < 35:
        issues.append("image trop sombre")
    if bright > 235:
        issues.append("image surexposee")
    return {"width": w, "height": h, "sharpness": round(blur, 1), "brightness": round(bright, 1),
            "usable": not issues, "issues": issues}


# ------------------------------------------------------------------ helpers
def severity_for(cls: str, coverage: float) -> str:
    # Fallback severity when AutoScan's per-part rules do not apply. `coverage` = share of the
    # damaged part covered by the damage mask. A scratch is cosmetic unless it covers a large
    # part of the panel; a hole or a broken lamp means replacement as soon as it is visible.
    cls = _SEV_ALIAS.get(cls, cls)
    if cls == "rayure_peinture":
        return "moderate" if coverage > 0.30 else "minor"
    if cls == "bosse":
        return "minor" if coverage < 0.10 else ("moderate" if coverage < 0.30 else "severe")
    if cls == "dechirure":
        return "moderate" if coverage < 0.25 else "severe"
    # trou, piece_manquante, phare_casse, vitre_brisee
    return "severe" if coverage > 0.15 else "moderate"


def max_severity(levels: list[str]) -> str:
    return max(levels, key=SEVERITY_ORDER.index) if levels else "none"


def _poly_mask(polys, shape) -> np.ndarray:
    import cv2

    m = np.zeros(shape[:2], dtype=np.uint8)
    for p in polys:
        if len(p) >= 3:
            cv2.fillPoly(m, [np.asarray(p, dtype=np.int32)], 1)
    return m.astype(bool)


def fallback_location(view: str, cx: float, cy: float) -> str:
    """Position heuristic used only when no car-part mask overlaps the damage.
    Convention: on a LEFT-side photo the car's front is on the image left; RIGHT-side, image right."""
    if view == "top":
        return "toit"
    if view not in ("front", "rear", "left", "right"):
        return "zone non determinee (vue inconnue)"
    if view in ("front", "rear"):
        side = "avant" if view == "front" else "arriere"
        if cy > 0.62:
            return f"pare-chocs {side}"
        if cy > 0.40:
            return "phares / calandre" if view == "front" else "feux / hayon"
        return "capot / pare-brise" if view == "front" else "lunette / coffre"
    third = cx if view == "left" else 1 - cx
    longi = "avant" if third < 0.34 else ("arriere" if third > 0.66 else "milieu")
    cote = "gauche" if view == "left" else "droit"
    if cy > 0.75:
        return f"bas de caisse {cote}"
    return {"avant": f"aile avant {cote}", "milieu": f"portieres {cote}s", "arriere": f"aile arriere {cote}"}[longi]


# ------------------------------------------------------------------ analyzer
@dataclass
class ViewResult:
    view: str
    file: str
    method: str
    quality: dict[str, Any]
    detections: list[dict[str, Any]] = field(default_factory=list)
    parts_seen: list[str] = field(default_factory=list)
    body_color_lab: list[float] | None = None
    severity: str = "none"
    damaged_area_pct: float = 0.0
    part_areas: dict[str, float] = field(default_factory=dict)
    view_mismatch: dict[str, Any] | None = None
    error: str | None = None
    annotated_path: str | None = None
    rejected_detections: list[dict[str, Any]] = field(default_factory=list)
    health_score: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class DamageAnalyzer:
    def __init__(self, damage_model: Path = DAMAGE_MODEL, parts_model: Path = PARTS_MODEL,
                 damage_model_2: Path | None = DAMAGE_MODEL_2, damage_model_3: Path | None = DAMAGE_MODEL_3,
                 use_rfdetr: bool = True):
        self.damage_path, self.parts_path = Path(damage_model), Path(parts_model)
        self.damage2_path = Path(damage_model_2) if damage_model_2 else None
        self.damage3_path = Path(damage_model_3) if damage_model_3 else None
        self.use_rfdetr = use_rfdetr
        self._parts_models: list[tuple[str, Any]] = []
        self._damage = self._parts = None
        self._damage_models: list[tuple[str, Any]] = []
        self._lock = threading.Lock()

    def load(self):
        if self._damage is not None:
            return
        with self._lock:
            if self._damage is not None:
                return
            try:
                from ultralytics import YOLO
            except ImportError as exc:
                raise VisionUnavailable("ultralytics manquant : pip install ultralytics") from exc
            paths = [p for p in (self.damage3_path, self.damage2_path, self.damage_path) if p is not None and p.exists()]
            models = [(_model_tag(p), YOLO(str(p))) for p in paths]
            parts = [("yolo11n-carparts-seg", YOLO(str(self.parts_path)))] if self.parts_path.exists() else []
            if self.use_rfdetr:
                from . import rfdetr_models
                rd, rp = rfdetr_models.load("damage"), rfdetr_models.load("parts")
                if rd is not None:
                    models.append(("rfdetr-seg-damage", rd))
                if rp is not None:
                    parts.append(("rfdetr-seg-parts", rp))
            if not models:
                raise VisionUnavailable(f"Aucun modele de dommages trouve dans {self.damage_path.parent} "
                                        "(python scripts/download_models.py)")
            self._damage_models = models
            self._parts_models = parts
            self._parts = parts[0][1] if parts else None
            self._damage = self._damage_models[0][1]

    def available(self) -> dict[str, Any]:
        try:
            self.load()
        except VisionUnavailable as exc:
            return {"available": False, "error": str(exc)}
        return {"available": True, "damage_models": {t: dict(m.names) for t, m in self._damage_models},
                "parts_model": bool(self._parts), "parts_models": [t for t, _ in self._parts_models]}

    # ---- raster photo
    def analyze_photo(self, path: Path, view: str, annotate_dir: Path | None = None) -> ViewResult:
        import cv2

        img = cv2.imread(str(path))
        if img is None:
            return ViewResult(view, path.name, "unreadable", {"usable": False, "issues": ["fichier image illisible"]},
                              error="image illisible")
        q = image_quality(img)
        self.load()
        h, w = img.shape[:2]
        parts = []
        for _, pmodel in self._parts_models:
            rp = pmodel.predict(img, conf=PARTS_CONF, verbose=False)[0]
            if rp.masks is not None:
                for poly, c, sc in zip(rp.masks.xy, rp.boxes.cls.tolist(), rp.boxes.conf.tolist()):
                    if poly is not None and len(poly) >= 3:
                        parts.append((pmodel.names[int(c)], float(sc), _poly_mask([poly], img.shape)))
        car_mask = np.zeros((h, w), bool)
        for _, _, m in parts:
            car_mask |= m
        car_area = int(car_mask.sum()) or h * w
        part_areas: dict[str, float] = {}
        for pname, _, pm in parts:
            part_areas[pname] = part_areas.get(pname, 0.0) + float(pm.sum()) / (h * w)
        if view in ("unknown", "auto", "", None):
            view = infer_view_from_parts(part_areas)

        # raw detections from every damage model
        raw = []
        for tag, model in self._damage_models:
            r = model.predict(img, conf=DAMAGE_CONF, verbose=False)[0]
            polys = r.masks.xy if r.masks is not None else [None] * len(r.boxes)
            for poly, box, c, sc in zip(polys, r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist()):
                x1, y1, x2, y2 = box
                if poly is not None and len(poly) >= 3:
                    dm = _poly_mask([poly], img.shape)
                else:  # detection-only model: box restricted to the car body when known
                    dm = np.zeros((h, w), bool)
                    dm[int(y1):int(y2), int(x1):int(x2)] = True
                    # Clip a box to the car body only if the box is mostly on the car: otherwise
                    # a box on the edge would shrink to a few pixels and lose its location.
                    if car_mask.any() and (dm & car_mask).sum() > 0.2 * dm.sum():
                        dm &= car_mask
                raw.append({"model": tag, "cls": NORMALIZE.get(model.names[int(c)], model.names[int(c)]),
                            "conf": float(sc), "box": box, "mask": dm, "seg": poly is not None})
        merged = _merge(raw)

        dets, rejected, dmg_union = [], [], np.zeros((h, w), bool)
        named_parts = [p for p in parts if p[0] != "object"]
        for m in merged:
            dm, box, cls = m["mask"], m["box"], m["cls"]
            # Plausibility first (e.g. "broken glass" that touches no window, "flat tyre" not on a
            # wheel): those are classic false positives of damage detectors on reflections.
            ok, why = damage_rules.plausible(cls, dm, named_parts)
            if not ok:
                rejected.append({"damage_class": cls, "confidence": round(m["conf"], 3), "models": m["models"],
                                 "bbox": [round(v, 1) for v in box], "reason": why})
                continue
            x1, y1, x2, y2 = box
            area = int(dm.sum())
            dmg_union |= dm
            best, best_ov = None, 0.0
            for pname, _, pm in parts:
                if pname in ("wheel", "object") and cls != "flat_tire":
                    continue
                ov = float((dm & pm).sum()) / max(area, 1)
                if ov > best_ov:
                    best, best_ov = (pname, pm), ov
            # Location = the part that contains the biggest share of the damage mask. Below 20 %
            # the damage is mostly outside any known part (shadow, background car): we fall back to
            # a position on the image instead of naming a wrong part.
            if best and best_ov >= 0.20:
                part, loc = best[0], PART_FR.get(best[0], best[0])
                coverage = area / max(int(best[1].sum()), 1)
                loc_method = "parts-mask-overlap"
            else:
                part = None
                loc = fallback_location(view, (x1 + x2) / 2 / w, (y1 + y2) / 2 / h)
                coverage = area / car_area
                loc_method = "view-position-heuristic"
            coverage = min(coverage, 1.0)
            sev = damage_rules.severity(cls, coverage) if part else None
            dets.append({
                "damage_class": cls, "damage_label": LABEL_FR.get(cls, cls), "confidence": round(m["conf"], 3),
                "models": m["models"], "agreement": len(m["models"]) > 1,
                "evidence_level": "confirmee (2 modeles)" if len(m["models"]) > 1 else "possible (1 modele)",
                "bbox": [round(v, 1) for v in box], "mask_area_px": area, "part": part, "location": loc,
                "location_method": loc_method, "part_overlap": round(best_ov, 3),
                "coverage": round(coverage, 4), "severity": sev[0] if sev else severity_for(cls, coverage),
                "severity_detail": sev[1] if sev else None,
                "severity_method": "autoscan-%-of-part" if sev else "class-weight-x-coverage",
            })

        color = None
        body = np.zeros((h, w), bool)
        for pname, _, pm in parts:
            if pname in BODY_PARTS:
                body |= pm
        body &= ~dmg_union
        if body.sum() < 0.02 * h * w:  # no parts found -> central crop
            body = np.zeros((h, w), bool)
            body[h // 4: 3 * h // 4, w // 4: 3 * w // 4] = True
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        color = [round(float(v), 1) for v in np.median(lab[body], axis=0)]

        part_areas = {k: round(v, 4) for k, v in part_areas.items()}
        res = ViewResult(
            view=view, file=path.name,
            method="+".join(t for t, _ in self._damage_models) + "+" + "+".join(t for t, _ in self._parts_models)
            + "(parts)+plausibility", quality=q,
            part_areas=part_areas, view_mismatch=view_coherence(view, part_areas),
            detections=sorted(dets, key=lambda d: -d["confidence"]),
            parts_seen=sorted({p[0] for p in parts}), body_color_lab=color,
            severity=max_severity([d["severity"] for d in dets]),
            damaged_area_pct=round(100 * float(dmg_union.sum()) / car_area, 2),
            rejected_detections=rejected, health_score=damage_rules.health_score(dets),
        )
        if annotate_dir is not None:
            annotate_dir.mkdir(parents=True, exist_ok=True)
            out = annotate_dir / f"{view}_{path.stem}_annotated.jpg"
            cv2.imwrite(str(out), draw(img, res.detections))
            res.annotated_path = str(out)
        return res

    # ---- synthetic SVG schematic
    @staticmethod
    def analyze_svg(path: Path, view: str | None = None) -> ViewResult:
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as exc:
            return ViewResult(view or "unknown", path.name, "unreadable",
                              {"usable": False, "issues": [f"SVG illisible : {exc}"]}, error="svg illisible")
        ns = {"s": "http://www.w3.org/2000/svg"}
        texts = [el.text or "" for tag in ("title", "desc", "text") for el in root.iter(f"{{{ns['s']}}}{tag}")]
        blob = " ".join(texts).lower()
        view = view or infer_view(path.name + " " + blob)
        no_damage = bool(re.search(r"(aucun dommage|sans dommage|intact)", blob))
        zone = None
        m = re.search(r"zone a analyser\s*:\s*([^\n<]+)", blob)
        if m:
            zone = m.group(1).strip()
        elif "portiere avant gauche" in blob:
            zone = "portiere avant gauche"

        def bbox(d):
            nums = [float(x) for x in re.findall(r"-?\d+\.?\d*", d)]
            xs, ys = nums[0::2], nums[1::2]
            return (min(xs), min(ys), max(xs), max(ys)) if xs and ys else None

        red, body = None, None
        for el in root.iter(f"{{{ns['s']}}}path"):
            fill = (el.get("fill") or "").lower()
            b = bbox(el.get("d", ""))
            if not b:
                continue
            if fill in ("#dc4b4b", "#ff0000", "red"):
                red = b
            elif el.get("stroke-width") == "12" and body is None:
                body = b
        dets = []
        if not no_damage and red and body:
            cov = ((red[2] - red[0]) * (red[3] - red[1])) / ((body[2] - body[0]) * (body[3] - body[1]))
            sev = "minor" if cov < 0.05 else ("moderate" if cov < 0.20 else "severe")
            dets.append({"damage_class": "zone_marquee", "damage_label": "zone de dommage marquee",
                         "confidence": 0.9, "part": None, "location": zone or VIEW_FR.get(view, view),
                         "location_method": "svg-annotation", "coverage": round(cov, 4), "severity": sev})
        return ViewResult(
            view=view, file=path.name, method="svg-schematic-parser (synthetic, not a photo)",
            quality={"usable": True, "issues": [], "note": "schema vectoriel synthetique"},
            detections=dets, severity=max_severity([d["severity"] for d in dets]),
            damaged_area_pct=round(100 * dets[0]["coverage"], 2) if dets else 0.0,
        )

    def analyze(self, path: str | Path, view: str | None = None, annotate_dir: Path | None = None) -> ViewResult:
        p = Path(path)
        if p.suffix.lower() == ".svg":
            return self.analyze_svg(p, view)
        view = view or infer_view(p.name)
        try:
            return self.analyze_photo(p, view, annotate_dir)
        except VisionUnavailable as exc:
            return ViewResult(view, p.name, "unavailable", {"usable": False, "issues": [str(exc)]}, error=str(exc))


def _model_tag(p: Path) -> str:
    n = p.stem.lower()
    if "yolo11m" in n:
        return "yolo11m-cardd-ft" if ("ft" in n or "damage_best" in n) else "yolo11m-cardd"
    return "yolov8s-seg-vehide" if n == "best" else n


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _merge(raw: list[dict], thr: float = 0.30) -> list[dict]:
    """Group detections of different models that overlap (IoU >= thr). A group seen by 2 models
    is 'confirmed'. The segmentation mask is preferred; the label of the most confident model is kept."""
    # IoU 0.30 rather than the usual 0.5: two models rarely draw the same box around a dent
    # (one boxes the dent, the other the whole scratched area), but they point at the same place.
    # Greedy grouping from the most confident detection, so it becomes the group's label.
    groups: list[dict] = []
    for d in sorted(raw, key=lambda x: -x["conf"]):
        for g in groups:
            if d["model"] not in g["models"] and _iou(d["box"], g["box"]) >= thr:
                g["models"].append(d["model"])
                if d["seg"] and not g["seg"]:
                    g["mask"], g["seg"] = d["mask"], True
                g["conf"] = max(g["conf"], d["conf"])
                break
        else:
            groups.append({"models": [d["model"]], "cls": d["cls"], "conf": d["conf"], "box": d["box"],
                           "mask": d["mask"], "seg": d["seg"]})
    return groups


def infer_view_from_parts(part_areas: dict[str, float]) -> str:
    """Single photo without a declared angle: pick the side whose parts occupy the most area."""
    fam = {v: sum(a for p, a in part_areas.items() if p in PART_FAMILY[v]) for v in PART_FAMILY}
    best = max(fam, key=fam.get) if fam else None
    return best if best and fam[best] > 0.02 else "unknown"


def draw(img, dets: list[dict]):
    import cv2

    out = img.copy()
    if max(out.shape[:2]) < 900:  # small photos: upscale the canvas so labels stay readable
        f = 900 / max(out.shape[:2])
        out = cv2.resize(out, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    else:
        f = 1.0
    scale = max(0.5, out.shape[1] / 1600)
    thick = max(2, int(round(scale * 2)))
    for d in dets:
        x1, y1, x2, y2 = (int(v * f) for v in d["bbox"])
        col = (60, 170, 60) if d.get("agreement") else (0, 150, 255)
        cv2.rectangle(out, (x1, y1), (x2, y2), col, thick)
        txt = f"{d['damage_label']} | {d['location']} | {d['confidence']:.2f}{' x2' if d.get('agreement') else ''}"
        (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        ty = max(th + 6, y1)
        cv2.rectangle(out, (x1, ty - th - 6), (x1 + tw + 6, ty), col, -1)
        cv2.putText(out, txt, (x1 + 3, ty - 4), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), thick)
    return out


def infer_view(text: str) -> str:
    t = text.lower()
    for key, view in (("left", "left"), ("gauche", "left"), ("lateral", "left"), ("right", "right"),
                      ("droit", "right"), ("rear", "rear"), ("arriere", "rear"), ("back", "rear"),
                      ("front", "front"), ("avant", "front"), ("top", "top"), ("toit", "top")):
        if key in t:
            return view
    return "unknown"


def color_outliers(results: list[ViewResult], max_delta_e: float = 25.0) -> list[dict[str, Any]]:
    """Flag views whose body colour differs strongly from the median of the other views
    (possible photo of a different vehicle). Needs >= 3 raster views."""
    cols = [(r.view, np.array(r.body_color_lab)) for r in results if r.body_color_lab is not None]
    if len(cols) < 3:
        return []
    out = []
    for i, (v, c) in enumerate(cols):
        others = np.median(np.stack([cc for j, (_, cc) in enumerate(cols) if j != i]), axis=0)
        # OpenCV Lab is scaled to 0-255; this is an approximate Delta-E
        de = float(np.linalg.norm((c - others) * np.array([100 / 255, 1, 1])))
        if de > max_delta_e:
            out.append({"view": v, "delta_e": round(de, 1)})
    return out


_analyzer: DamageAnalyzer | None = None


def get_analyzer() -> DamageAnalyzer:
    global _analyzer
    if _analyzer is None:
        _analyzer = DamageAnalyzer()
    return _analyzer
