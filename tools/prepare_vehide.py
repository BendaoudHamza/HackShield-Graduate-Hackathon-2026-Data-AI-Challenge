"""Extract deterministic train/validation subsets from the official VehiDE ZIP."""
import argparse
import hashlib
import json
from pathlib import Path
import random
from zipfile import ZipFile


def prepare(archive, output, train_count, val_count):
    output.mkdir(parents=True, exist_ok=True)
    used = set()
    with ZipFile(archive) as source:
        photos = {Path(name).name: name for name in source.namelist()
                  if name.lower().endswith((".jpg", ".png", ".jpeg"))}
        for split, count in (("Train", train_count), ("Val", val_count)):
            labels = json.loads(source.read(f"0{split}_via_annos.json"))
            names = sorted(photos.keys() & labels.keys())
            random.Random(2026).shuffle(names)
            rows = []
            for name in names:
                data = source.read(photos[name])
                digest = hashlib.sha256(data).hexdigest()
                if digest in used:
                    continue
                boxes = []
                for region in labels[name]["regions"]:
                    x, y = region["all_x"], region["all_y"]
                    if len(x) == len(y) and x and max(x) > min(x) and max(y) > min(y):
                        boxes.append([min(x), min(y), max(x), max(y)])
                dest = output / (digest + Path(name).suffix.lower())
                dest.write_bytes(data)
                rows.append({"path": str(dest.resolve()), "boxes": boxes})
                used.add(digest)
                if len(rows) == count:
                    break
            if len(rows) != count:
                raise ValueError(f"Incomplete {split} subset: {len(rows)}")
            (output / f"{split.lower()}.json").write_text(json.dumps(rows), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--train", type=int, default=128)
    parser.add_argument("--val", type=int, default=40)
    args = parser.parse_args()
    prepare(args.archive, args.output, args.train, args.val)
