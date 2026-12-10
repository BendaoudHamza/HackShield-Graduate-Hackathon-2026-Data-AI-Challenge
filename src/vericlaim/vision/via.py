"""VIA (VGG Image Annotator) parser for VehiDE annotations (owner: AI).

Tolerant on purpose: regions may be a dict or a list; shapes polygon/rect/circle/ellipse; the damage class is
read from the first useful region attribute. Run `python -m vericlaim.vision.train --inspect` to see what was parsed.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
CLASS_KEYS = ("name", "class", "damage", "label", "type", "category")


@dataclass
class Region:
    cls: str
    area_px: float


@dataclass
class ImageAnno:
    filename: str
    regions: list[Region] = field(default_factory=list)
    width: int = 0
    height: int = 0

    @property
    def damage_fraction(self) -> float:
        if not self.width or not self.height:
            return 0.0
        return float(min(1.0, sum(r.area_px for r in self.regions) / (self.width * self.height)))

    @property
    def classes(self) -> set[str]:
        return {r.cls for r in self.regions}


def polygon_area(xs, ys) -> float:
    x, y = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    if len(x) < 3:
        return 0.0
    return float(0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _region_area(shape: dict) -> float:
    name = shape.get("name")
    if name == "polygon" or "all_points_x" in shape:
        return polygon_area(shape.get("all_points_x", []), shape.get("all_points_y", []))
    if name == "rect":
        return float(shape.get("width", 0)) * float(shape.get("height", 0))
    if name == "circle":
        return math.pi * float(shape.get("r", 0)) ** 2
    if name == "ellipse":
        return math.pi * float(shape.get("rx", 0)) * float(shape.get("ry", 0))
    return 0.0


def _region_class(attrs) -> str:
    if isinstance(attrs, dict):
        for k in CLASS_KEYS:
            if isinstance(attrs.get(k), str) and attrs[k].strip():
                return attrs[k].strip().lower()
        for v in attrs.values():
            if isinstance(v, str) and v.strip():
                return v.strip().lower()
    return "damage"


def load_via(path: Path) -> list[ImageAnno]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "_via_img_metadata" in data:
        data = data["_via_img_metadata"]
    items = list(data.values()) if isinstance(data, dict) else list(data)
    out = []
    for it in items:
        if not isinstance(it, dict) or not it.get("filename"):
            continue
        regs = it.get("regions", [])
        regs = list(regs.values()) if isinstance(regs, dict) else regs
        out.append(ImageAnno(filename=it["filename"], regions=[
            Region(_region_class(r.get("region_attributes")), _region_area(r.get("shape_attributes", {}))) for r in regs]))
    return out


def build_image_index(image_dir: Path) -> dict[str, Path]:
    """basename -> path, searching sub-folders (the archive layout may differ between versions)."""
    idx = {}
    for root, _, files in os.walk(image_dir):
        for f in files:
            if Path(f).suffix.lower() in IMG_EXT:
                idx.setdefault(f, Path(root) / f)
    return idx


def attach_sizes(annos: list[ImageAnno], index: dict[str, Path]) -> list[ImageAnno]:
    """Fills width/height from the image header (cheap) and drops annotations whose image is missing."""
    from PIL import Image
    kept = []
    for a in annos:
        p = index.get(a.filename)
        if p is None:
            continue
        with Image.open(p) as im:
            a.width, a.height = im.size
        kept.append(a)
    return kept


@dataclass
class SeverityBins:
    q1: float
    q2: float

    def label(self, fraction: float) -> str:
        return "minor" if fraction < self.q1 else "moderate" if fraction < self.q2 else "severe"


def fit_bins(fractions) -> SeverityBins:
    pos = np.asarray([f for f in fractions if f > 0])
    q1, q2 = np.quantile(pos, [0.33, 0.66]) if len(pos) else (0.02, 0.08)
    return SeverityBins(float(q1), float(q2))
