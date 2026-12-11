"""How many damaged car parts the image agent finds on the pinned real photos (data/car-damage-photos), against
the list of their damaged parts made by eye (damaged-parts.json in that folder).

    uv run python -m vericlaim eval-photos

The photos go through the image agent with both real models, as a claim's photos do. A part counts as found when
a damage box touches it (the record's `parts`); "confirmed" uses the boxes scoring 0.5 or more, "any" also the
possible ones. A found part is correct when the list says damaged, wrong when the list says neither damaged nor
unsure. Writes results/eval-photos.json. Photos not downloaded are skipped.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vericlaim.agents.image_agent import AgentConfig, ImageFile, analyse_images
from vericlaim.config import get_settings
from vericlaim.orchestrator import image_models

LEVELS = {"confirmed": ("damage",), "any": ("damage", "possible")}


def score_parts(found: dict[str, set[str]], labels: dict[str, dict[str, list[str]]]) -> dict[str, Any]:
    """Correct, wrong and missed parts per photo and in all, for the photos in `found`."""
    photos, correct, wrong, total = {}, 0, 0, 0
    for name, parts in found.items():
        damaged, unsure = set(labels[name]["damaged"]), set(labels[name]["unsure"])
        row = {"correct": sorted(parts & damaged), "wrong": sorted(parts - damaged - unsure),
               "missed": sorted(damaged - parts)}
        photos[name] = row
        correct, wrong, total = correct + len(row["correct"]), wrong + len(row["wrong"]), total + len(damaged)
    return {"damaged_parts": total, "found": correct, "recall": round(correct / total, 3) if total else None,
            "wrong": wrong, "photos": photos}


def found_parts(photo_dir: Path, names: list[str]) -> dict[str, dict[str, set[str]]]:
    """Run the image agent on each photo; the parts touched by its boxes, per level."""
    settings = get_settings()
    detector, locator = image_models()
    config = AgentConfig.from_settings(settings)
    found: dict[str, dict[str, set[str]]] = {level: {} for level in LEVELS}
    for name in names:
        image = ImageFile(path=f"data/car-damage-photos/{name}", slot="damage_closeup", kind="photo",
                          content=(photo_dir / name).read_bytes())
        records = analyse_images([image], detector, [], config, locator).evidences
        for level, kept in LEVELS.items():
            found[level][name] = {p for r in records if r.attributes.get("level") in kept
                                  for p in r.attributes.get("parts") or []}
    return found


def main() -> int:
    settings = get_settings()
    photo_dir = settings.repo_root / "data" / "car-damage-photos"
    labels = {k: v for k, v in json.loads((photo_dir / "damaged-parts.json").read_text(encoding="utf-8")).items()
              if not k.startswith("_")}
    present = [name for name in labels if (photo_dir / name).is_file()]
    found = found_parts(photo_dir, present)
    result = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"), "photos": len(present),
              "skipped": sorted(set(labels) - set(present)),
              **{level: score_parts(found[level], labels) for level in LEVELS}}
    undamaged = [n for n in present if not labels[n]["damaged"]]
    for level in LEVELS:
        flagged = sum(len(found[level][n]) for n in undamaged)
        result[level]["parts_on_undamaged_cars"] = flagged
        r = result[level]
        print(f"{level:9} found {r['found']}/{r['damaged_parts']} damaged parts ({r['recall']}), wrong {r['wrong']}, "
              f"parts on the {len(undamaged)} undamaged cars {flagged}")
    target = settings.repo_root / "results" / "eval-photos.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{len(present)} photos ({len(result['skipped'])} not downloaded); written to {target}")
    return 0
