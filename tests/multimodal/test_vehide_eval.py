from __future__ import annotations

import pytest

from backend.multimodal.vision.evaluate_vehide import TOLERANT, average_precision, match, summarize


def _p(box, conf=0.9, t="scratch"):
    return {"bbox": box, "confidence": conf, "damage_type": t}


def _g(box, cls="scratch"):
    return {"bbox": box, "class": cls}


def test_match_is_one_to_one_and_thresholded():
    preds = [_p([0, 0, 0.5, 0.5]), _p([0, 0, 0.5, 0.5]), _p([0.6, 0.6, 1, 1])]
    gts = [_g([0, 0, 0.5, 0.5])]
    m = match(preds, gts, 0.5)
    assert len(m) == 1 and m[0][2] == pytest.approx(1.0)
    assert match([_p([0.9, 0.9, 1, 1])], gts, 0.3) == []


def test_ap_perfect_and_ranked():
    rows = [{"pred": [_p([0, 0, 0.5, 0.5])], "gt": [_g([0, 0, 0.5, 0.5])]}]
    assert average_precision(rows) == pytest.approx(1.0)
    # a confident false positive ranked first halves precision at full recall
    rows = [{"pred": [_p([0.6, 0.6, 1, 1], 0.99), _p([0, 0, 0.5, 0.5], 0.5)], "gt": [_g([0, 0, 0.5, 0.5])]}]
    assert average_precision(rows) == pytest.approx(0.5)


def test_summary_counts_and_type_agreement():
    rows = [{
        "pred": [_p([0, 0, 0.5, 0.5], t="deformation"), _p([0.6, 0.6, 1, 1])],
        "gt": [_g([0, 0, 0.5, 0.5], "dent"), _g([0.1, 0.6, 0.3, 0.9], "scratch")],
        "agent_damage": True, "cached": False, "latency_ms": 10.0, "llm_calls": 3,
        "prompt_tokens": 100, "completion_tokens": 20, "cost_usd": None, "errors": [],
    }]
    s = summarize(rows)
    assert s["iou50"]["tp"] == 1 and s["iou50"]["precision"] == 0.5 and s["iou50"]["recall"] == 0.5
    assert s["type_accuracy_strict"] == 0.0  # dent vs deformation is not a strict match
    assert s["type_accuracy_tolerant"] == 1.0
    assert s["cost_usd_total"] is None  # unknown price stays unknown


def test_tolerant_map_covers_every_vehide_class():
    from backend.multimodal.vision.vehide import CLASS_MAP

    assert {v["en"] for v in CLASS_MAP.values()} == set(TOLERANT)
