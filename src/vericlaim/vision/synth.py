"""Procedural mini-VehiDE in the same VIA format: smoke-tests the vision pipeline without the 2.35 GB download.
These images are NOT real cars: never report their metrics as VehiDE results."""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

COLORS = {"dent": (70, 70, 80), "scratch": (235, 235, 240), "crack": (15, 15, 15)}


def _blob(rng: random.Random, cx, cy, r, n=9):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        rr = r * rng.uniform(0.7, 1.15)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def make_mini_vehide(root: Path, n_train: int = 150, n_val: int = 60, seed: int = 0, size=(192, 144)) -> Path:
    rng = random.Random(seed)
    img_dir = root / "image"
    img_dir.mkdir(parents=True, exist_ok=True)
    w, h = size
    for split, n in (("Train", n_train), ("Val", n_val)):
        annos = {}
        for i in range(n):
            base = rng.randint(90, 170)
            im = Image.new("RGB", size, (base, base + rng.randint(-10, 10), base + rng.randint(0, 25)))
            d = ImageDraw.Draw(im)
            d.rectangle([0, int(h * 0.72), w, h], fill=(60, 60, 60))  # road
            regions, target = {}, rng.choice([0.01, 0.04, 0.12])
            for k in range(rng.randint(1, 3)):
                cls = rng.choice(list(COLORS))
                r = math.sqrt(target / (math.pi * 1.6)) * min(w, h) * rng.uniform(0.7, 1.3) * (1.0 if cls != "scratch" else 0.6)
                pts = _blob(rng, rng.uniform(r + 5, w - r - 5), rng.uniform(r + 5, h * 0.7 - r), max(r, 3))
                d.polygon(pts, fill=COLORS[cls])
                regions[str(k)] = {"shape_attributes": {"name": "polygon", "all_points_x": [round(p[0]) for p in pts],
                                                         "all_points_y": [round(p[1]) for p in pts]},
                                   "region_attributes": {"name": cls}}
            im = im.filter(ImageFilter.GaussianBlur(0.6))
            name = f"{split.lower()}_{i:04d}.jpg"
            im.save(img_dir / name, quality=88)
            annos[f"{name}{(img_dir / name).stat().st_size}"] = {"filename": name, "size": (img_dir / name).stat().st_size,
                                                                  "regions": regions, "file_attributes": {}}
        (root / f"0{split}_via_annos.json").write_text(json.dumps(annos), encoding="utf-8")
    return root
