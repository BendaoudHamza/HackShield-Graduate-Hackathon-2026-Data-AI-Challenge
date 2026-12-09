"""Convert VehiDE (VIA-style polygon annotations) to a YOLO detection dataset.

Splits (no leakage):
  - test  = VehiDE's official validation annotations (never used for training or model selection)
  - train / val = VehiDE's train annotations, split 90/10 by a stable hash of the file name

Images are re-encoded with their longest side capped at --max-side (labels are normalised, so this is lossless for
training at imgsz <= max-side and makes data loading much faster on Kaggle's 4 CPUs).

The annotation layout is detected, not assumed. Supported region layouts:
  - VIA standard:  {"shape_attributes": {"name": "polygon", "all_points_x": [...], "all_points_y": [...]}
                    | {"name": "rect", "x", "y", "width", "height"}, "region_attributes": {...: "<class>"}}
  - flattened:     {"all_x": [...], "all_y": [...], "class": "<class>"}
Entries may be a dict keyed by image (VIA) or a list; "regions" may be a list or a dict.

Usage:
  python vehide_to_yolo.py --src /kaggle/input --out /kaggle/working/vehide_yolo
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

# VehiDE class names are Vietnamese; English names are used in data.yaml and for zero-shot prompts.
VI_TO_EN = {
    "tray_son": "scratch",
    "mop_lom": "dent",
    "rach": "tear",
    "vo_kinh": "broken glass",
    "be_den": "broken lamp",
    "thung": "puncture",
    "mat_bo_phan": "missing part",
    "mat_bo_phan_khac": "missing part other",
}
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _stable_frac(name: str) -> float:
    return int(hashlib.md5(name.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


def _region_class(region: dict) -> str | None:
    for key in ("class", "label", "name_class"):
        if isinstance(region.get(key), str):
            return region[key]
    attrs = region.get("region_attributes") or {}
    for value in attrs.values():
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):  # VIA checkbox / dropdown style {"dent": true}
            for k, v in value.items():
                if v:
                    return k
    return None


def _region_points(region: dict) -> tuple[list[float], list[float]] | None:
    shape = region.get("shape_attributes")
    if isinstance(shape, dict):
        if "all_points_x" in shape:
            return list(shape["all_points_x"]), list(shape["all_points_y"])
        if shape.get("name") == "rect":
            x, y, w, h = shape["x"], shape["y"], shape["width"], shape["height"]
            return [x, x + w], [y, y + h]
    if "all_x" in region:
        return list(region["all_x"]), list(region["all_y"])
    return None


def parse_annotations(path: Path) -> tuple[dict[str, list[tuple[str, list[float], list[float]]]], Counter]:
    """Return {image_basename: [(class, xs, ys), ...]} and a counter of layout problems."""
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("_via_img_metadata", data) if isinstance(data, dict) else data
    items = entries.items() if isinstance(entries, dict) else ((None, e) for e in entries)
    out: dict[str, list] = {}
    problems: Counter = Counter()
    for key, entry in items:
        if not isinstance(entry, dict):
            problems["entry_not_dict"] += 1
            continue
        fname = entry.get("filename") or entry.get("name") or entry.get("file_name") or key
        if not fname:
            problems["no_filename"] += 1
            continue
        fname = Path(str(fname)).name
        regions = entry.get("regions", [])
        if isinstance(regions, dict):
            regions = list(regions.values())
        anns = []
        for region in regions:
            cls = _region_class(region)
            pts = _region_points(region)
            if cls is None:
                problems["region_without_class"] += 1
                continue
            if pts is None or len(pts[0]) < 2:
                problems["region_without_geometry"] += 1
                continue
            anns.append((cls, *pts))
        out[fname] = anns
    return out, problems


def _convert_one(job: tuple[str, str, str, list, dict[str, int], int]) -> tuple[str, int, str | None]:
    from PIL import Image

    src, dst_img, dst_lbl, anns, class_ids, max_side = job
    try:
        with Image.open(src) as im:
            w, h = im.size  # raw pixel grid, same frame as the VIA coordinates (no EXIF transpose)
            im = im.convert("RGB")
            scale = min(1.0, max_side / max(w, h))
            if scale < 1.0:
                im = im.resize((round(w * scale), round(h * scale)), Image.BILINEAR)
            im.save(dst_img, quality=92)
    except Exception as exc:  # unreadable image: report and skip
        return src, 0, f"{type(exc).__name__}: {exc}"
    lines = []
    for cls, xs, ys in anns:
        x0, x1 = max(0.0, min(xs)), min(float(w), max(xs))
        y0, y1 = max(0.0, min(ys)), min(float(h), max(ys))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        cx, cy, bw, bh = (x0 + x1) / 2 / w, (y0 + y1) / 2 / h, (x1 - x0) / w, (y1 - y0) / h
        lines.append(f"{class_ids[cls]} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
    Path(dst_lbl).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return src, len(lines), None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default="/kaggle/input")
    ap.add_argument("--out", default="/kaggle/working/vehide_yolo")
    ap.add_argument("--max-side", type=int, default=640)
    ap.add_argument("--val-frac", type=float, default=0.10)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="Debug: convert at most N images per split.")
    args = ap.parse_args(argv)

    src, out = Path(args.src), Path(args.out)
    jsons = sorted(p for p in src.rglob("*.json") if p.stat().st_size > 1000)
    train_jsons = [p for p in jsons if "train" in p.name.lower()]
    test_jsons = [p for p in jsons if "val" in p.name.lower() or "test" in p.name.lower()]
    print("annotation files:", [str(p) for p in jsons])
    if not train_jsons or not test_jsons:
        print("ERROR: could not identify train and val/test annotation files; pass a narrower --src.")
        return 2

    images = {}
    for p in src.rglob("*"):
        if p.suffix.lower() in IMG_EXT:
            images.setdefault(p.name, p)
    print(f"images indexed: {len(images)}")

    splits: dict[str, dict[str, list]] = {"train": {}, "val": {}, "test": {}}
    problems: Counter = Counter()
    for p in train_jsons:
        anns, prob = parse_annotations(p)
        problems.update(prob)
        for name, a in anns.items():
            splits["val" if _stable_frac(name) < args.val_frac else "train"][name] = a
    for p in test_jsons:
        anns, prob = parse_annotations(p)
        problems.update(prob)
        splits["test"].update(anns)

    leak = set(splits["test"]) & (set(splits["train"]) | set(splits["val"]))
    if leak:
        print(f"WARNING: {len(leak)} images appear in both train and test annotations; removed from train/val.")
        for name in leak:
            splits["train"].pop(name, None)
            splits["val"].pop(name, None)

    raw_classes = Counter(c for s in splits.values() for a in s.values() for c, *_ in a)
    print("raw classes:", dict(raw_classes))
    print("layout problems:", dict(problems) or "none")
    vi_names = sorted(raw_classes)
    en_names = [VI_TO_EN.get(c, c) for c in vi_names]
    class_ids = {c: i for i, c in enumerate(vi_names)}

    jobs, missing = [], Counter()
    for split, anns in splits.items():
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        names = sorted(anns)[: args.limit] if args.limit else sorted(anns)
        for name in names:
            if name not in images:
                missing[split] += 1
                continue
            stem = Path(name).stem
            jobs.append((str(images[name]), str(out / "images" / split / f"{stem}.jpg"),
                         str(out / "labels" / split / f"{stem}.txt"), anns[name], class_ids, args.max_side))
    print("annotated images without a file:", dict(missing) or "none")

    errors, boxes = [], Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, (srcp, n, err) in enumerate(pool.map(_convert_one, jobs, chunksize=32)):
            if err:
                errors.append((srcp, err))
            boxes["total"] += n
            if i % 2000 == 0:
                print(f"  {i}/{len(jobs)}", flush=True)

    yaml = [f"path: {out.resolve()}", "train: images/train", "val: images/val", "test: images/test",
            f"nc: {len(en_names)}", "names:"] + [f"  {i}: {n}" for i, n in enumerate(en_names)]
    (out / "data.yaml").write_text("\n".join(yaml) + "\n", encoding="utf-8")
    failed = {src for src, _ in errors}
    summary = {
        "source": ("VehiDE (Kaggle hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection); "
                   "Kaggle page tags it Apache 2.0; the images are Flickr/Shutterstock copyright, "
                   "non-commercial research/education only (see models/MODEL_CARD.md)"),
        "annotation_files": [str(p) for p in jsons],
        "class_map": [{"id": i, "vehide": v, "name": e, "instances": raw_classes[v]}
                      for i, (v, e) in enumerate(zip(vi_names, en_names, strict=True))],
        # count only images actually written: unreadable source files are skipped
        "images_per_split": {s: sum(1 for j in jobs
                                    if j[0] not in failed and f"/images/{s}/" in j[1].replace("\\", "/"))
                             for s in splits},
        "boxes_written": boxes["total"],
        "unreadable_images": len(errors),
        "missing_images": dict(missing),
        "layout_problems": dict(problems),
        "split_rule": f"test = official val; train/val = md5(name) split with val_frac={args.val_frac}",
        "max_side": args.max_side,
    }
    (out / "dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if errors:
        print("first unreadable images:", errors[:5])
    return 0


if __name__ == "__main__":
    sys.exit(main())
