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


def test_load_subset_supports_nested_image_layout(tmp_path):
    root = tmp_path / "vehide"
    nested = root / "image" / "image"
    nested.mkdir(parents=True)
    Image.new("RGB", (32, 24), color=(200, 200, 200)).save(nested / "a.png")
    annotations = {"a.png": {"regions": [{"shape": "rect"}]}}
    (root / "0annos.json").write_text(json.dumps(annotations), encoding="utf-8")

    subset = load_subset(root, limit_per_class=10)

    assert [item.path.name for item in subset.images] == ["a.png"]
    assert subset.images[0].damaged is True


def test_evaluate_skips_without_backend(tmp_path, monkeypatch):
    root = _dataset(tmp_path)
    settings = Settings(var_dir=tmp_path / "var")

    from vericlaim.agents.image_agent_photo import PhotoResult
    from vericlaim.contracts.errors import ErrorState, ValidationIssue
    from vericlaim.evaluation import vehide as module

    def fake_process_photo(attachment, taken, timeout_s=20.0, cache=None, model_path=None, confidence=0.15):
        return PhotoResult(
            attachment=attachment.relative_path,
            issues=[
                ValidationIssue(
                    state=ErrorState.EXTRACTION_FAILED,
                    code="vision_backend_unavailable",
                    message="not installed",
                )
            ],
        )

    monkeypatch.setattr(module, "process_photo", fake_process_photo)

    result = evaluate(root, settings, limit_per_class=10)

    assert result.images == 0
    assert result.skipped_reason is not None
    assert "vision backend unavailable" in result.skipped_reason


def test_evaluate_tolerates_per_image_failure(tmp_path, monkeypatch):
    root = tmp_path / "vehide"
    images = root / "image"
    images.mkdir(parents=True)
    for name in ("one.png", "two.png"):
        Image.new("RGB", (32, 24), color=(120, 120, 120)).save(images / name)
    annotations = {
        "one.png": {"regions": [{"shape": "rect"}]},
        "two.png": {"regions": [{"shape": "rect"}]},
    }
    (root / "0annos.json").write_text(json.dumps(annotations), encoding="utf-8")

    from vericlaim.agents.image_agent_svg import BBox, DamageFinding, Severity
    from vericlaim.contracts.errors import ErrorState, ValidationIssue
    from vericlaim.evaluation import vehide as module
    from vericlaim.agents.image_agent_photo import PhotoResult

    calls = {"count": 0}

    def fake_process_photo(attachment, taken, timeout_s=20.0, cache=None, model_path=None, confidence=0.15):
        calls["count"] += 1
        if calls["count"] == 1:
            return PhotoResult(
                attachment=attachment.relative_path,
                issues=[
                    ValidationIssue(
                        state=ErrorState.LOW_QUALITY,
                        code="image_detection_timeout",
                        message="timed out",
                    )
                ],
            )
        return PhotoResult(
            attachment=attachment.relative_path,
            findings=[
                DamageFinding(
                    zone="front_bumper",
                    bbox=BBox(x=0, y=0, width=10, height=10),
                    area_ratio=0.1,
                    severity=Severity.LIGHT,
                )
            ],
        )

    monkeypatch.setattr(module, "process_photo", fake_process_photo)

    result = evaluate(root, Settings(var_dir=tmp_path / "var"), limit_per_class=10)

    assert result.skipped_reason is None
    assert result.images == 2
    assert result.damaged_found == 1
    assert result.detection_rate == 0.5
    assert any("could not be assessed" in note for note in result.notes)
