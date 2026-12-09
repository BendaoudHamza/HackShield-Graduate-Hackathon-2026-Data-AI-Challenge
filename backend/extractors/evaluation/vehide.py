"""Read VehiDE annotations (VGG Image Annotator JSON) as normalized gold boxes.

VehiDE (Kaggle, Apache 2.0) ships `*_via_annos.json` files: one entry per image with
polygon or rectangle regions and a damage class in `region_attributes`. Class names are
mapped to the detector's damage types through CLASS_MAP; unmapped names are kept, counted
and reported rather than guessed. Verify the map against the downloaded files before
reading type accuracy.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .metrics import Box

# Candidate VehiDE class names (Vietnamese and English variants) -> detector damage type.
CLASS_MAP = {
    "mop_lom": "dent", "dent": "dent",
    "tray_son": "scratch", "scratch": "scratch",
    "rach": "crack", "nut": "crack", "crack": "crack",
    "vo_kinh": "glass_shatter", "glass_shatter": "glass_shatter",
    "be_den": "lamp_broken", "lamp_broken": "lamp_broken",
    "mat_bo_phan": "other", "missing_part": "other", "thung": "other", "puncture": "other",
}


@dataclass
class GoldImage:
    path: Path
    boxes: list[Box]
    classes: list[str]  # raw dataset class per box
    types: list[str | None]  # mapped damage type per box (None when unmapped)


@dataclass
class GoldSet:
    images: list[GoldImage] = field(default_factory=list)
    unmapped: Counter = field(default_factory=Counter)
    skipped: Counter = field(default_factory=Counter)


def _region_box(shape: dict, width: int, height: int) -> Box | None:
    if shape.get("name") == "rect":
        x, y, w, h = (float(shape.get(k, 0)) for k in ("x", "y", "width", "height"))
        xs, ys = [x, x + w], [y, y + h]
    else:
        xs = [float(v) for v in shape.get("all_points_x", [])]
        ys = [float(v) for v in shape.get("all_points_y", [])]
    if not xs or not ys:
        return None
    box = (
        max(0.0, min(xs) / width), max(0.0, min(ys) / height),
        min(1.0, max(xs) / width), min(1.0, max(ys) / height),
    )
    return box if box[2] > box[0] and box[3] > box[1] else None


def _class_of(attributes: dict) -> str:
    for key in ("class", "label", "name", "type"):
        if isinstance(attributes.get(key), str):
            return attributes[key].strip()
    values = [v for v in attributes.values() if isinstance(v, str)]
    return values[0].strip() if values else "unknown"


def load_via(annotations: Path, images: Path, limit: int | None = None) -> GoldSet:
    data = json.loads(annotations.read_text(encoding="utf-8"))
    entries = data.get("_via_img_metadata", data) if isinstance(data, dict) else {}
    gold = GoldSet()
    for entry in entries.values():
        if limit is not None and len(gold.images) >= limit:
            break
        if not isinstance(entry, dict) or "filename" not in entry:
            gold.skipped["malformed_entry"] += 1
            continue
        path = images / Path(entry["filename"]).name  # never follow directories from the file
        if not path.is_file():
            gold.skipped["image_missing"] += 1
            continue
        with Image.open(path) as im:
            width, height = im.size
        regions = entry.get("regions") or []
        if isinstance(regions, dict):
            regions = list(regions.values())
        boxes, classes, types = [], [], []
        for region in regions:
            box = _region_box(region.get("shape_attributes", {}), width, height)
            if box is None:
                gold.skipped["degenerate_region"] += 1
                continue
            raw = _class_of(region.get("region_attributes", {}))
            mapped = CLASS_MAP.get(raw) or CLASS_MAP.get(raw.lower())
            if mapped is None:
                gold.unmapped[raw] += 1
            boxes.append(box)
            classes.append(raw)
            types.append(mapped)
        gold.images.append(GoldImage(path, boxes, classes, types))
    return gold
