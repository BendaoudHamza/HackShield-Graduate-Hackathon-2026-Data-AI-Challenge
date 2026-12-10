"""Convert VehiDE polygon annotations to a YOLO detection dataset.

VehiDE annotation files are dicts keyed by filename:
    {"<file>.jpg": {"name": "<file>.jpg",
                    "regions": [{"all_x": [...], "all_y": [...], "class": "rach"}, ...]}}

Truly broken JPEGs (16 in VehiDE) are still written; ultralytics skips them when scanning.

Splits: official train file -> train; official val file -> 50/50 val/test (image level, seeded).
Images are hardlinked (fallback: copied) into datasets/vehide_yolo; source files are never moved.

Usage (from the repo root):
    python training/vehide_to_yolo.py
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[1]
CLASSES_FILE = REPO_ROOT / "training" / "classes.json"
DATA_YAML = REPO_ROOT / "training" / "data.yaml"

# Polygons may overshoot the image slightly (annotation tool artefact); beyond this
# fraction of the image size the box is considered unreliable and is skipped.
MAX_OVERSHOOT_FRAC = 0.25
MIN_BOX_PX = 2.0


def find_dir(base: Path, candidates: list[str]) -> Path:
    """First candidate sub-folder of `base` that contains images."""
    for c in candidates:
        p = base / c
        if p.is_dir() and any(f.suffix.lower() in {".jpg", ".jpeg", ".png"} for f in p.iterdir()):
            return p
    raise FileNotFoundError(f"No image folder found under {base} among {candidates}")


def load_classes() -> tuple[dict[str, int], list[str]]:
    """VehiDE label -> class id, and the ordered class names, from training/classes.json."""
    spec = json.loads(CLASSES_FILE.read_text(encoding="utf-8"))["classes"]
    spec = sorted(spec, key=lambda c: c["id"])
    return {c["vi"]: c["id"] for c in spec}, [c["en"] for c in spec]


def image_size(path: Path) -> tuple[int, int]:
    """(width, height) of an image file."""
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).size if im.getexif().get(0x0112, 1) != 1 else im.size


def region_to_yolo(region: dict, w: int, h: int, vi_to_id: dict[str, int]) -> tuple[str | None, str | None]:
    """Return (yolo_line, None) or (None, skip_reason)."""
    cls = region.get("class")
    if cls not in vi_to_id:
        return None, f"unknown_class:{cls}"
    xs, ys = region.get("all_x") or [], region.get("all_y") or []
    if len(xs) != len(ys):
        return None, "point_count_mismatch"
    if len(xs) < 2:
        return None, "too_few_points"
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 < 0 or y1 < 0 or x0 > w or y0 > h:
        return None, "fully_outside_image"
    over = max(-x0, x1 - w, 0) / w, max(-y0, y1 - h, 0) / h
    if max(over) > MAX_OVERSHOOT_FRAC:
        return None, "far_outside_image"
    x0, x1 = max(0.0, x0), min(float(w), x1)
    y0, y1 = max(0.0, y0), min(float(h), y1)
    bw, bh = x1 - x0, y1 - y0
    if bw < MIN_BOX_PX or bh < MIN_BOX_PX:
        return None, "degenerate_box"
    cx, cy = (x0 + x1) / 2 / w, (y0 + y1) / 2 / h
    return f"{vi_to_id[cls]} {cx:.6f} {cy:.6f} {bw / w:.6f} {bh / h:.6f}", None


def link_or_copy(src: Path, dst: Path) -> str:
    """Hardlink `src` to `dst` (copy if hardlinks are not possible); returns what was done."""
    if dst.exists():
        return "exists"
    try:
        os.link(src, dst)
        return "hardlink"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def main() -> int:
    """Convert VehiDE annotations to YOLO format with a seeded val/test split."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=REPO_ROOT / "data" / "vehide")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "datasets" / "vehide_yolo")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--test-frac", type=float, default=0.5, help="fraction of the official val file used as test"
    )
    args = ap.parse_args()

    src, out = args.src.resolve(), args.out.resolve()
    if src == out or src in out.parents or out in src.parents:
        sys.exit("--out must not overlap with --src")

    vi_to_id, names = load_classes()
    train_dir = find_dir(src, ["image/image", "image", "train"])
    val_dir = find_dir(src, ["validation/validation", "validation", "val"])
    train_ann = json.loads((src / "0Train_via_annos.json").read_text(encoding="utf-8"))
    val_ann = json.loads((src / "0Val_via_annos.json").read_text(encoding="utf-8"))
    print(f"train images: {train_dir}\nval images:   {val_dir}")

    val_names = sorted(val_ann)
    random.Random(args.seed).shuffle(val_names)
    n_test = round(len(val_names) * args.test_frac)
    test_set = set(val_names[:n_test])
    jobs = [("train", k, train_dir, train_ann[k]) for k in sorted(train_ann)]
    jobs += [("test" if k in test_set else "val", k, val_dir, val_ann[k]) for k in sorted(val_ann)]

    if out.exists():
        shutil.rmtree(out)  # only removes links/copies inside datasets/, never the source images
    for split in ("train", "val", "test"):
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)

    skipped: Counter = Counter()
    clipped = 0
    inst: dict[str, Counter] = {s: Counter() for s in ("train", "val", "test")}
    imgs_with: dict[str, Counter] = {s: Counter() for s in ("train", "val", "test")}
    n_images: Counter = Counter()
    n_empty: Counter = Counter()
    missing: list[str] = []
    link_modes: Counter = Counter()

    for i, (split, name, img_dir, entry) in enumerate(jobs, 1):
        img_path = img_dir / name
        if not img_path.is_file():
            missing.append(f"{split}/{name}")
            continue
        w, h = image_size(img_path)
        lines, present = [], set()
        for region in entry.get("regions") or []:
            line, reason = region_to_yolo(region, w, h, vi_to_id)
            if reason:
                skipped[reason] += 1
                continue
            xs, ys = region["all_x"], region["all_y"]
            if min(xs) < 0 or min(ys) < 0 or max(xs) > w or max(ys) > h:
                clipped += 1
            lines.append(line)
            cid = int(line.split()[0])
            inst[split][names[cid]] += 1
            present.add(names[cid])
        for n in present:
            imgs_with[split][n] += 1
        if not lines:
            n_empty[split] += 1
        link_modes[link_or_copy(img_path, out / "images" / split / name)] += 1
        (out / "labels" / split / (Path(name).stem + ".txt")).write_text(
            "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
        )
        n_images[split] += 1
        if i % 2000 == 0:
            print(f"  {i}/{len(jobs)} images processed")

    data_yaml = (
        "# Generated by training/vehide_to_yolo.py. `path` is relative to the repo root\n"
        "# (training/train_yolo.py and training/eval_yolo.py run from there).\n"
        "path: datasets/vehide_yolo\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        f"nc: {len(names)}\n"
        "names:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(names))
    )
    DATA_YAML.write_text(data_yaml, encoding="utf-8")

    report = {
        "seed": args.seed,
        "images": dict(n_images),
        "images_without_boxes": dict(n_empty),
        "instances_per_class": {s: dict(inst[s]) for s in inst},
        "images_containing_class": {s: dict(imgs_with[s]) for s in imgs_with},
        "skipped_annotations": dict(skipped),
        "clipped_annotations": clipped,
        "missing_images": missing,
        "file_mode": dict(link_modes),
    }
    (out / "conversion_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\nfiles: {dict(link_modes)} | missing images: {len(missing)}")
    print(f"annotations clipped to image bounds: {clipped}")
    print(f"annotations skipped: {sum(skipped.values())} {dict(skipped) or ''}")
    header = f"{'class':<14}" + "".join(f"{s:>9}" for s in ("train", "val", "test", "total"))
    print("\n" + header + "\n" + "-" * len(header))
    for n in names:
        row = [inst[s][n] for s in ("train", "val", "test")]
        print(f"{n:<14}" + "".join(f"{v:>9}" for v in row + [sum(row)]))
    tot = [sum(inst[s].values()) for s in ("train", "val", "test")]
    print(f"{'instances':<14}" + "".join(f"{v:>9}" for v in tot + [sum(tot)]))
    imgs = [n_images[s] for s in ("train", "val", "test")]
    print(f"{'images':<14}" + "".join(f"{v:>9}" for v in imgs + [sum(imgs)]))
    print(f"\nwrote {DATA_YAML.relative_to(REPO_ROOT)} and {out / 'conversion_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
