"""results/vision/model_comparison.json: three detectors on the same test split (read-only checks)."""

import json

from vericlaim.config import RESULTS_DIR

COMPARISON = RESULTS_DIR / "vision" / "model_comparison.json"
TEST_METRICS = RESULTS_DIR / "vision" / "test_metrics.json"


def _models() -> list[dict]:
    return json.loads(COMPARISON.read_text(encoding="utf-8"))["models"]


def test_three_complete_models_with_test_metrics_and_latency() -> None:
    models = _models()
    assert [m["label"] for m in models] == ["YOLO11s @ 640", "YOLO11s @ 896", "YOLO11m @ 896"]
    for m in models:
        assert m["status"] == "complete"
        assert {"mAP50", "mAP50_95", "precision", "recall", "per_class_mAP50"} <= set(m["test"])
        assert len(m["test"]["per_class_mAP50"]) == 7
        assert m["latency"]["cpu_mean_s"] < m["latency"]["cpu_p95_s"]


def test_only_the_shipped_model_is_flagged_and_it_matches_its_test_file() -> None:
    models = _models()
    assert [m["label"] for m in models if m["shipped"]] == ["YOLO11s @ 640"]
    shipped = next(m for m in models if m["shipped"])
    test = json.loads(TEST_METRICS.read_text(encoding="utf-8"))
    assert shipped["test"]["mAP50"] == test["mAP50"] and shipped["test"]["mAP50_95"] == test["mAP50_95"]
    assert shipped["test"]["per_class_mAP50"] == {c: x["ap50"] for c, x in test["per_class"].items()}


def test_the_shipped_model_is_the_fastest_on_cpu() -> None:
    models = _models()
    fastest = min(models, key=lambda m: m["latency"]["cpu_mean_s"])
    assert fastest["shipped"]
