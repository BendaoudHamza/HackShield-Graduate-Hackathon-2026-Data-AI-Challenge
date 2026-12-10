"""Pick a fixed, class-balanced sample of VehiDE validation images for the vision evaluation (seed 42).

Usage: python -m eval.make_vision_split
Writes data/vision-split/split.json (file names and labels only, no images) and, if it does not exist yet,
data/vision-split/zone-labels.csv for a human to fill in. The test set is never used to tune the prompt.
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VEHIDE = ROOT / "data" / "vehide"
OUT = ROOT / "data" / "vision-split"
IMAGE_DIR = "validation/validation"  # relative to data/vehide/
PER_CLASS, DEV_PER_CLASS, ZONE_SAMPLE = 20, 6, 40

# VehiDE class -> (English meaning, damage types we accept as a correct prediction)
CLASSES = {
    "tray_son": ("paint scratch", ["scratch"]),
    "mop_lom": ("dent", ["dent"]),
    "rach": ("tear", ["crack", "broken_part"]),
    "vo_kinh": ("broken glass", ["broken_part", "crack"]),
    "be_den": ("broken lamp", ["broken_part", "crack"]),
    "mat_bo_phan": ("missing part", ["broken_part"]),
    "thung": ("puncture", ["broken_part", "crack"]),
}


def main(out: Path = OUT) -> None:
    rng = random.Random(42)
    annos = json.loads((VEHIDE / "0Val_via_annos.json").read_text())
    single: dict[str, list[str]] = {c: [] for c in CLASSES}  # images with exactly one damage class
    for name, a in sorted(annos.items()):
        found = {r["class"] for r in a["regions"]}
        if len(found) == 1 and (cls := found.pop()) in single and (VEHIDE / IMAGE_DIR / name).is_file():
            single[cls].append(name)

    rows = []
    for cls, names in single.items():
        for i, name in enumerate(rng.sample(names, PER_CLASS)):
            rows.append({"image": f"{IMAGE_DIR}/{name}", "set": "dev" if i < DEV_PER_CLASS else "test",
                         "vehide_class": cls, "meaning": CLASSES[cls][0], "accepted_types": CLASSES[cls][1]})
    rng.shuffle(rows)  # mixed classes, so --limit N in run_vision_eval covers several classes
    out.mkdir(parents=True, exist_ok=True)
    (out / "split.json").write_text(json.dumps(rows, indent=2) + "\n")

    zones = out / "zone-labels.csv"
    if not zones.exists():  # never overwrite a teammate's labels
        test = [r["image"] for r in rows if r["set"] == "test"]
        with zones.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["image", "zone"])
            w.writerows([img, ""] for img in sorted(rng.sample(test, ZONE_SAMPLE)))
    print(f"Wrote {len(rows)} images to {out / 'split.json'}")


if __name__ == "__main__":
    main()
