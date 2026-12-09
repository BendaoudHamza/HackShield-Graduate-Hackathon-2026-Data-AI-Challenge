"""Calibrate the vision quality gates against controlled degradations (offline, no provider).

For each base image the harness applies graded blur, darkening, overexposure and
downscaling, then records the measured sharpness and brightness and which gates fire.
The result is a response curve, not an accuracy: "too blurry" has no ground truth here.

Usage (from backend/):
    python -m extractors.evaluation.quality_eval --output ../docs/evaluation/vision-quality-offline.json
    python -m extractors.evaluation.quality_eval --images data/vehide/image --limit 30 --output ...

Without --images the base set is generated (textured synthetic scenes) and labelled so.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from ..vision import MAX_BRIGHTNESS, MIN_BRIGHTNESS, MIN_SHARPNESS, MIN_SHORT_SIDE_PX, quality_metrics

BLUR_RADII = [0, 1, 2, 3, 4, 6, 8]
BRIGHTNESS_FACTORS = [0.1, 0.2, 0.3, 0.5, 1.0, 1.6, 2.2, 3.0]
SHORT_SIDES = [160, 240, 320, 480, 720]


def synthetic_scene(seed: int, size: tuple[int, int] = (1024, 768)) -> Image.Image:
    """A textured scene with edges at several scales, standing in for a photo."""
    rng = random.Random(seed)
    im = Image.new("RGB", size, tuple(rng.randrange(60, 190) for _ in range(3)))
    d = ImageDraw.Draw(im)
    for _ in range(60):
        x0, y0 = rng.randrange(size[0]), rng.randrange(size[1])
        x1, y1 = x0 + rng.randrange(20, 300), y0 + rng.randrange(20, 200)
        color = tuple(rng.randrange(0, 256) for _ in range(3))
        (d.rectangle if rng.random() < 0.5 else d.ellipse)([x0, y0, x1, y1], outline=color, width=rng.randrange(1, 6))
    noise = Image.effect_noise(size, 18).convert("RGB")
    return Image.blend(im, noise, 0.12)


def _row(level, metrics_list: list[dict], gate: str) -> dict:
    return {
        "level": level,
        "sharpness_median": round(statistics.median(m["sharpness"] for m in metrics_list), 1),
        "brightness_median": round(statistics.median(m["brightness"] for m in metrics_list), 1),
        "flagged_rate": round(sum(gate in m["issues"] for m in metrics_list) / len(metrics_list), 3),
        "usable_rate": round(sum(m["usable"] for m in metrics_list) / len(metrics_list), 3),
    }


def calibrate(bases: list[Image.Image]) -> dict:
    def run(transform) -> list[dict]:
        return [quality_metrics(transform(b)) for b in bases]

    def resize(b: Image.Image, short: int) -> Image.Image:
        scale = short / min(b.size)
        return b.resize((max(1, round(b.width * scale)), max(1, round(b.height * scale))))

    return {
        "thresholds": {
            "min_sharpness": MIN_SHARPNESS,
            "brightness_range": [MIN_BRIGHTNESS, MAX_BRIGHTNESS],
            "min_short_side_px": MIN_SHORT_SIDE_PX,
        },
        "baseline": _row("original", run(lambda b: b), "blurry"),
        "blur": [_row(r, run(lambda b, r=r: b.filter(ImageFilter.GaussianBlur(r))), "blurry") for r in BLUR_RADII],
        "darken": [
            _row(f, run(lambda b, f=f: ImageEnhance.Brightness(b).enhance(f)), "too_dark")
            for f in BRIGHTNESS_FACTORS if f < 1
        ],
        "brighten": [
            _row(f, run(lambda b, f=f: ImageEnhance.Brightness(b).enhance(f)), "overexposed")
            for f in BRIGHTNESS_FACTORS if f > 1
        ],
        "resolution": [_row(s, run(lambda b, s=s: resize(b, s)), "low_resolution") for s in SHORT_SIDES],
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--images", type=Path)
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.images:
        paths = sorted(q for q in args.images.iterdir() if q.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})[: args.limit]
        bases = []
        for q in paths:
            with Image.open(q) as im:
                bases.append(im.convert("RGB"))
        source = f"{len(bases)} images from {args.images.name}"
    else:
        bases = [synthetic_scene(seed) for seed in range(args.limit)]
        source = f"{len(bases)} generated synthetic scenes (not photographs)"
    report = {"base_set": source, **calibrate(bases)}
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
