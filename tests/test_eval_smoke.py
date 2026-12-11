"""S11 smoke test: the evaluation runs from scratch and meets its two hard gates (small sizes, no network)."""

from __future__ import annotations

import json

import pytest

from evaluation import generate_dataset as gen
from evaluation.run_eval import main


def test_generator_is_deterministic_and_splits_differ(tmp_path):
    a = gen.generate("dev", 30, tmp_path / "a", "data")
    b = gen.generate("dev", 30, tmp_path / "b", "data")
    assert a.labels.read_bytes() == b.labels.read_bytes()
    assert a.claims.read_bytes() == b.claims.read_bytes()
    t = gen.generate("test", 30, tmp_path / "c", "data")
    assert t.labels.read_bytes() != a.labels.read_bytes()


def test_run_eval_all_meets_the_gates(tmp_path, capsys):
    pytest.importorskip("matplotlib")
    out = tmp_path / "results"
    code = main(["all", "--n-claims", "30", "--n-perturbed", "7", "--out", str(out), "--workdir", str(tmp_path / "gen")])
    shown = capsys.readouterr().out

    test = json.loads((out / "eval-test.json").read_text(encoding="utf-8"))
    perturbed = json.loads((out / "eval-perturbations.json").read_text(encoding="utf-8"))
    assert (out / "eval-dev.json").is_file()
    assert test["citations"]["citation_valid_rate"] == 1.0
    assert perturbed["overall"]["false_auto_approval_rate"] == 0.0
    assert perturbed["overall"]["completion_rate"] == 1.0
    for name in ("fraud_score_hist.png", "route_confusion_matrix.png", "step_latency.png"):
        assert (out / "figures" / name).is_file()
        assert name in shown
    assert code == 0
