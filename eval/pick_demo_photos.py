"""Pick the VehiDE test-split photos used by data/demo-photo-claims from GROUND-TRUTH labels only.

The model is never run here, so the choice cannot favour photos the detector handles well.
Criteria (first match in sorted filename order):
- clear_dent:   exactly one labelled region, class dent, box area 8-30 % of the photo;
- small_scratch: exactly one labelled region, class scratch, box area 0.5-3 % of the photo.

Usage (from the repo root, after training/vehide_to_yolo.py built datasets/vehide_yolo):
    python eval/pick_demo_photos.py
"""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LABELS = REPO_ROOT / "datasets" / "vehide_yolo" / "labels" / "test"
SOURCE_DIR = REPO_ROOT / "data" / "vehide" / "validation" / "validation"
CLASSES = {
    c["en"]: c["id"]
    for c in json.loads((REPO_ROOT / "training" / "classes.json").read_text("utf-8"))["classes"]
}
CRITERIA = {
    "clear_dent": (CLASSES["dent"], 8.0, 30.0),
    "small_scratch": (CLASSES["scratch"], 0.5, 3.0),
}


def regions(label_file: Path) -> list[tuple[int, float]]:
    """(class id, box area % of the photo) for each ground-truth box."""
    out = []
    for line in label_file.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 5:
            out.append((int(parts[0]), float(parts[3]) * float(parts[4]) * 100))
    return out


def pick() -> dict[str, dict[str, object]]:
    """Pick the demo photos from ground-truth labels only (criteria in the module docstring)."""
    chosen: dict[str, dict[str, object]] = {}
    for label_file in sorted(LABELS.glob("*.txt")):
        regs = regions(label_file)
        photo = SOURCE_DIR / f"{label_file.stem}.jpg"
        if len(regs) != 1 or not photo.is_file():
            continue
        cls, area = regs[0]
        for name, (want_cls, lo, hi) in CRITERIA.items():
            if name not in chosen and cls == want_cls and lo <= area <= hi:
                chosen[name] = {"photo": photo.name, "class_id": cls, "area_pct": round(area, 2)}
        if len(chosen) == len(CRITERIA):
            break
    return chosen


if __name__ == "__main__":
    print(json.dumps(pick(), indent=2))
