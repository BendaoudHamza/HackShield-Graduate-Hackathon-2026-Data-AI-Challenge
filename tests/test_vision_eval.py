import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from eval import make_vision_split
from eval.run_vision_eval import compute_metrics

SPLIT = Path(__file__).resolve().parent.parent / "data" / "vision-split"
TYPES = {"dent", "scratch", "crack", "broken_part"}
ZONES = {"", "front", "rear", "left_side", "right_side", "side", "roof", "unclear"}


def test_split_balanced_and_disjoint():
    rows = json.loads((SPLIT / "split.json").read_text())
    assert Counter(r["set"] for r in rows) == {"dev": 42, "test": 98}
    assert set(Counter(r["vehide_class"] for r in rows).values()) == {20}
    assert len({r["image"] for r in rows}) == 140  # no image in both sets
    assert all(set(r["accepted_types"]) <= TYPES for r in rows)


def test_zone_sheet_only_test_images():
    test = {r["image"] for r in json.loads((SPLIT / "split.json").read_text()) if r["set"] == "test"}
    with (SPLIT / "zone-labels.csv").open() as f:
        labels = list(csv.DictReader(f))
    assert len(labels) == 40 and all(r["image"] in test for r in labels)
    assert all(r["zone"].strip() in ZONES for r in labels), "unknown zone value"


@pytest.mark.skipif(not (make_vision_split.VEHIDE / "0Val_via_annos.json").is_file(), reason="VehiDE not downloaded")
def test_split_deterministic(tmp_path):
    make_vision_split.main(tmp_path)
    assert (tmp_path / "split.json").read_bytes() == (SPLIT / "split.json").read_bytes()


def _rec(img: str, cls: str, accepted: list[str], pred_type: str | None, area: str | None, error=None) -> dict:
    return {"image": img, "vehide_class": cls, "accepted_types": accepted, "pred_type": pred_type,
            "pred_area": area, "error": error, "latency_ms": 10.0, "model": "mock"}


def test_metrics_by_hand():
    recs = [_rec("a", "mop_lom", ["dent"], "dent", "left_side"),        # type ok, zone "side" -> ok
            _rec("b", "tray_son", ["scratch"], "scratch", "rear"),      # type ok, zone wrong (front)
            _rec("c", "rach", ["crack", "broken_part"], "dent", "front"),  # type wrong, zone unclear: skipped
            _rec("d", "thung", ["broken_part"], None, None, error="low_quality")]
    m = compute_metrics(recs, {"a": "side", "b": "front", "c": "unclear", "d": "front"})
    assert m["type_accuracy"] == 0.5 and m["unusable_rate"] == 0.25
    assert m["zone"] == {"n_labelled": 2, "accuracy": 0.5, "predicted_unknown": 0}
    assert m["confusion"]["thung"] == {"low_quality": 1} and m["per_class_accuracy"]["rach"] == 0
