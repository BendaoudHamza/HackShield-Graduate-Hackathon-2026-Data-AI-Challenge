"""Tests for the VehiDE-to-YOLO conversion helpers."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _converter(repo_root: Path):
    path = repo_root / "scripts" / "prepare_vehide_yolo.py"
    spec = importlib.util.spec_from_file_location("prepare_vehide_yolo", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_classes_are_canonical(repo_root):
    module = _converter(repo_root)

    assert module.CLASS_NAMES == [
        "scratch",
        "dent",
        "tear",
        "missing_part",
        "broken_lamp",
        "puncture",
        "broken_glass",
    ]
    assert module.VIA_TO_CLASS["tray_son"] == "scratch"


def test_label_lines_from_polygon(repo_root):
    module = _converter(repo_root)
    region = {
        "class": "tray_son",
        "all_x": [0, 100, 100, 0],
        "all_y": [0, 0, 100, 100],
    }

    lines = module._label_lines({"regions": [region]}, 200, 200)

    assert lines == ["0 0.250000 0.250000 0.500000 0.500000"]


def test_unknown_class_is_skipped(repo_root):
    module = _converter(repo_root)
    region = {"class": "unknown", "all_x": [0, 10, 10], "all_y": [0, 0, 10]}

    assert module._label_lines({"regions": [region]}, 100, 100) == []
