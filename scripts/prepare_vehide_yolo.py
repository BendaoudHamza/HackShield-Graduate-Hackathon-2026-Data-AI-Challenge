"""Convert VehiDE VIA annotations into a YOLO detection dataset.

The dataset stays local (``data/vehide``) and is never committed. Only a bounded
subset is converted so CPU training fits the hackathon window.

Classes are renamed to canonical English damage types:
scratch, dent, tear, missing_part, broken_lamp, puncture, broken_glass.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from PIL import Image

CLASS_NAMES = [
    "scratch",
    "dent",
    "tear",
    "missing_part",
    "broken_lamp",
    "puncture",
    "broken_glass",
]
CLASS_INDEX = {name: index for index, name in enumerate(CLASS_NAMES)}
VIA_TO_CLASS = {
    "tray_son": "scratch",
    "mop_lom": "dent",
    "rach": "tear",
    "mat_bo_phan": "missing_part",
    "be_den": "broken_lamp",
    "thung": "puncture",
    "vo_kinh": "broken_glass",
}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def find_dataset(root: Path) -> Path:
    for candidate in (root / "vehide", root):
        if (candidate / "image").is_dir():
            return candidate
    raise FileNotFoundError(f"VehiDE images not found under {root}")


def _image_files(base: Path) -> list[Path]:
    return sorted(
        path
        for path in base.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )


def _label_lines(meta: dict, width: int, height: int) -> list[str]:
    lines: list[str] = []
    for region in meta.get("regions", []):
        name = VIA_TO_CLASS.get(region.get("class", ""))
        if name is None:
            continue
        xs = region.get("all_x", [])
        ys = region.get("all_y", [])
        if len(xs) < 3 or len(ys) < 3:
            continue
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        if x1 <= x0 or y1 <= y0:
            continue
        cx = ((x0 + x1) / 2) / width
        cy = ((y0 + y1) / 2) / height
        box_w = (x1 - x0) / width
        box_h = (y1 - y0) / height
        if not (0 <= cx <= 1 and 0 <= cy <= 1 and 0 < box_w <= 1 and 0 < box_h <= 1):
            continue
        lines.append(
            f"{CLASS_INDEX[name]} {cx:.6f} {cy:.6f} {box_w:.6f} {box_h:.6f}"
        )
    return lines


def convert_split(
    annotations: dict,
    image_base: Path,
    output: Path,
    split: str,
    limit: int,
) -> dict[str, int]:
    image_dir = output / "images" / split
    label_dir = output / "labels" / split
    image_dir.mkdir(parents=True, exist_ok=True)
    label_dir.mkdir(parents=True, exist_ok=True)
    images = boxes = 0
    index = {path.name: path for path in _image_files(image_base)}
    for name, meta in annotations.items():
        if images >= limit:
            break
        source = index.get(name)
        if source is None:
            continue
        try:
            width, height = Image.open(source).size
        except Exception:
            continue
        lines = _label_lines(meta, width, height)
        if not lines:
            continue
        target = image_dir / name
        if not target.exists():
            os.symlink(source.resolve(), target)
        (label_dir / f"{Path(name).stem}.txt").write_text(
            "\n".join(lines), encoding="utf-8"
        )
        images += 1
        boxes += len(lines)
    return {"images": images, "boxes": boxes}


def write_data_yaml(output: Path) -> Path:
    names = "\n".join(
        f"  {index}: {name}" for index, name in enumerate(CLASS_NAMES)
    )
    path = output / "data.yaml"
    path.write_text(
        f"path: {output}\ntrain: images/train\nval: images/val\nnames:\n{names}\n",
        encoding="utf-8",
    )
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="data/vehide")
    parser.add_argument("--out", default="/tmp/vehide-yolo")
    parser.add_argument("--train-limit", type=int, default=2500)
    parser.add_argument("--val-limit", type=int, default=400)
    parser.add_argument(
        "--strategy",
        choices=["head", "balanced"],
        default="head",
        help="'balanced' includes every image containing a rare damage class first",
    )
    parser.add_argument("--seed", type=int, default=20261211)
    args = parser.parse_args()

    dataset = find_dataset(Path(args.data_dir))
    output = Path(args.out)
    if output.exists():
        shutil.rmtree(output)
    train_annotations = json.loads(
        (dataset / "0Train_via_annos.json").read_text(encoding="utf-8")
    )
    val_annotations = json.loads(
        (dataset / "0Val_via_annos.json").read_text(encoding="utf-8")
    )
    if args.strategy == "balanced":
        import random

        rare = {"tear", "missing_part", "broken_lamp", "puncture", "broken_glass"}
        rare_images = [
            name
            for name, meta in train_annotations.items()
            if any(r.get("class") in rare for r in meta.get("regions", []))
        ]
        random.Random(args.seed).shuffle(rare_images)
        selected = rare_images[: args.train_limit]
        if len(selected) < args.train_limit:
            others = [
                name for name in train_annotations if name not in set(selected)
            ]
            random.Random(args.seed + 1).shuffle(others)
            selected.extend(others[: args.train_limit - len(selected)])
        train_annotations = {
            name: train_annotations[name] for name in selected
        }
        print(f"balanced selection: {len(selected)} images")
    train_stats = convert_split(
        train_annotations,
        dataset / "image",
        output,
        "train",
        args.train_limit,
    )
    val_stats = convert_split(
        val_annotations,
        dataset / "validation",
        output,
        "val",
        args.val_limit,
    )
    data_yaml = write_data_yaml(output)
    print(
        f"train {train_stats['images']} images / {train_stats['boxes']} boxes · "
        f"val {val_stats['images']} images / {val_stats['boxes']} boxes"
    )
    print(f"dataset written to {output} ({data_yaml})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
