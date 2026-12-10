"""Image agent on real photos: does it see damage where there is some, and none elsewhere?

``python -m vericlaim.evaluation.photos [--no-write]`` runs the image agent on every photo
listed in ``data/real-photos/labels.json`` and writes ``results/image-real-photos.{json,md}``.

Each photo ends in one of four outcomes:

* ``correct``: damage expected and detected, or no damage expected and a ``no-damage`` evidence;
* ``missed``: damage expected, ``no-damage`` evidence (the dangerous case);
* ``false_alarm``: no damage expected, damage detected;
* ``rejected``: the quality check or the model refused the photo (explicit error state).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from vericlaim.agents.classifier import classify_file
from vericlaim.agents.image import CONFIDENCE_THRESHOLD, Detector, QualityCheck, run_image_agent
from vericlaim.config import REPO_ROOT

PHOTOS_DIR = REPO_ROOT / "data" / "real-photos"
RESULTS_DIR = REPO_ROOT / "results"
REPORT_STEM = "image-real-photos"

Outcome = Literal["correct", "missed", "false_alarm", "rejected"]


class PhotoResult(BaseModel):
    photo: str
    expected: Literal["damage", "no-damage"]
    outcome: Outcome
    detections: list[dict[str, object]]
    error_states: list[str]
    messages: list[str]


class PhotoReport(BaseModel):
    threshold: float
    weights_available: bool
    photos: list[PhotoResult]
    counts: dict[str, int]


def outcome_of(expected: str, damage_found: bool, no_damage: bool) -> Outcome:
    """Classify one photo; a photo with neither evidence was rejected."""
    if damage_found:
        return "correct" if expected == "damage" else "false_alarm"
    if no_damage:
        return "missed" if expected == "damage" else "correct"
    return "rejected"


async def evaluate_photos(
    folder: Path = PHOTOS_DIR,
    *,
    weights_path: Path | None = None,
    detector: Detector | None = None,
    quality_check: QualityCheck | None = None,
) -> PhotoReport:
    """Run the image agent on each labelled photo, one at a time."""
    labels: dict[str, dict[str, str]] = json.loads((folder / "labels.json").read_text("utf-8"))
    results: list[PhotoResult] = []
    weights_ok = True
    for name, label in sorted(labels.items()):
        file = classify_file(folder / name, name)
        output = await run_image_agent(
            [file], weights_path=weights_path, detector=detector, quality_check=quality_check
        )
        damage = [e for e in output.evidences if not e.evidence_id.endswith("-no-damage")]
        no_damage = len(damage) < len(output.evidences)
        if any("model unavailable" in e.message for e in output.errors):
            weights_ok = False
        results.append(
            PhotoResult(
                photo=name,
                expected="damage" if label["expected"] == "damage" else "no-damage",
                outcome=outcome_of(label["expected"], bool(damage), no_damage),
                detections=[
                    {
                        "evidence_id": e.evidence_id,
                        "damage_class": e.attributes.get("damage_class"),
                        "confidence": round(e.confidence, 2),
                    }
                    for e in damage
                ],
                error_states=[e.state for e in output.errors],
                messages=[e.message for e in output.errors],
            )
        )
    counts = Counter(r.outcome for r in results)
    return PhotoReport(
        threshold=CONFIDENCE_THRESHOLD,
        weights_available=weights_ok,
        photos=results,
        counts={
            key: counts.get(key, 0) for key in ("correct", "missed", "false_alarm", "rejected")
        },
    )


def render_markdown(report: PhotoReport) -> str:
    lines = [
        "# Image agent on real photos",
        "",
        f"Real photos in `data/real-photos/` (sources in its README), plates and window stickers "
        f"blurred. Detection threshold "
        f"{report.threshold}. Produced by `python -m vericlaim.evaluation.photos`.",
        "",
        "| Photo | Expected | Outcome | Detections | Error state |",
        "|---|---|---|---|---|",
    ]
    for r in report.photos:
        found = ", ".join(f"{d['damage_class']} {d['confidence']}" for d in r.detections) or "—"
        errors = "; ".join(r.messages) or "—"
        lines.append(f"| `{r.photo}` | {r.expected} | **{r.outcome}** | {found} | {errors} |")
    c = report.counts
    lines += [
        "",
        f"Correct {c['correct']}, missed {c['missed']}, false alarm {c['false_alarm']}, "
        f"rejected {c['rejected']} (out of {len(report.photos)}).",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the image agent on the labelled real photos.")
    parser.add_argument("--no-write", action="store_true", help="print only, write no file")
    args = parser.parse_args(argv)

    report = asyncio.run(evaluate_photos())
    text = render_markdown(report)
    print(text)
    if not report.weights_available:
        print("YOLO weights missing: copy models/vehide-yolov8-seg.pt first (models/README.md).")
        return 1
    if not args.no_write:
        RESULTS_DIR.mkdir(exist_ok=True)
        (RESULTS_DIR / f"{REPORT_STEM}.json").write_text(
            report.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        (RESULTS_DIR / f"{REPORT_STEM}.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
