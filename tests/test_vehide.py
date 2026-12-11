"""Tests for the VehiDE adapter (no downloaded dataset required)."""

import json

from PIL import Image

from vericlaim.config import Settings
from vericlaim.evaluation.vehide import evaluate, load_subset


def _dataset(tmp_path):
    root = tmp_path / "vehide"
    images = root / "image"
    images.mkdir(parents=True)
    for name in ("damaged-1.png", "clean-1.png", "clean-2.png"):
        Image.new("RGB", (32, 24), color=(200, 200, 200)).save(images / name)
    annotations = {
        "damaged-1.png": {"regions": [{"shape": "rect"}]},
        "clean-1.png": {"regions": []},
    }
    (root / "0annos.json").write_text(json.dumps(annotations), encoding="utf-8")
    return root


def test_load_subset_labels_images(tmp_path):
    root = _dataset(tmp_path)

    subset = load_subset(root, limit_per_class=10)

    assert len(subset.images) == 3
    labels = {item.path.name: item.damaged for item in subset.images}
    assert labels["damaged-1.png"] is True
    assert labels["clean-1.png"] is False
    assert "0annos.json" in subset.annotation_files


def test_load_subset_missing_dataset(tmp_path):
    subset_root = tmp_path / "empty"

    try:
        load_subset(subset_root)
    except FileNotFoundError as exc:
        assert "not found" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("expected FileNotFoundError")


def test_evaluate_skips_without_backend(tmp_path):
    root = _dataset(tmp_path)
    settings = Settings(var_dir=tmp_path / "var")

    result = evaluate(root, settings, limit_per_class=10)

    assert result.images == 0
    assert result.skipped_reason is not None
    assert "vision backend unavailable" in result.skipped_reason
