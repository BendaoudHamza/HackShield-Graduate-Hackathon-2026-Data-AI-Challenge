"""Real-photo evaluation of the image agent: outcomes, labels and the committed photos."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from vericlaim.agents.image import Detection, QualityReport
from vericlaim.evaluation.photos import PHOTOS_DIR, evaluate_photos, outcome_of

#: Start of every JPEG file (checked without an imaging library, so `[dev]` is enough).
JPEG_MAGIC = b"\xff\xd8\xff"


def test_outcomes() -> None:
    assert outcome_of("damage", True, False) == "correct"
    assert outcome_of("damage", False, True) == "missed"
    assert outcome_of("no-damage", False, True) == "correct"
    assert outcome_of("no-damage", True, False) == "false_alarm"
    assert outcome_of("damage", False, False) == "rejected"


def test_committed_photos_match_their_labels() -> None:
    """Every labelled photo exists, is a raster JPEG, and the labels cover both classes."""
    labels = json.loads((PHOTOS_DIR / "labels.json").read_text("utf-8"))
    assert {v["expected"] for v in labels.values()} == {"damage", "no-damage"}
    for name in labels:
        assert (PHOTOS_DIR / name).read_bytes()[:3] == JPEG_MAGIC
    assert sorted(p.name for p in PHOTOS_DIR.glob("*.jpg")) == sorted(labels)


def test_report_with_a_fake_detector(tmp_path: Path) -> None:
    """Outcomes and counts, without the YOLO weights."""
    for name in ("dent.jpg", "clean.jpg", "dark.jpg"):
        (tmp_path / name).write_bytes(JPEG_MAGIC + bytes(64))
    (tmp_path / "labels.json").write_text(
        json.dumps(
            {
                "dent.jpg": {"expected": "damage"},
                "clean.jpg": {"expected": "no-damage"},
                "dark.jpg": {"expected": "damage"},
            }
        ),
        encoding="utf-8",
    )

    def detector(path: Path) -> list[Detection]:
        return [Detection("dent", 0.8, (0, 0, 5, 5), 0.1)] if path.name == "dent.jpg" else []

    def quality(path: Path) -> QualityReport:
        if path.name == "dark.jpg":
            return QualityReport(ok=False, state="low_quality", reason="too dark")
        return QualityReport(ok=True)

    report = asyncio.run(evaluate_photos(tmp_path, detector=detector, quality_check=quality))

    by_name = {r.photo: r for r in report.photos}
    assert by_name["dent.jpg"].outcome == "correct"
    assert by_name["dent.jpg"].detections[0]["damage_class"] == "dent"
    assert by_name["clean.jpg"].outcome == "correct"
    assert by_name["dark.jpg"].outcome == "rejected"
    assert by_name["dark.jpg"].error_states == ["low_quality"]
    assert report.counts == {"correct": 2, "missed": 0, "false_alarm": 0, "rejected": 1}
    assert report.weights_available
