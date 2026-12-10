"""Image agent: vector drawings, missing weights, and detections from a fake model."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from vericlaim.agents import image as image_module
from vericlaim.agents.classifier import classify_attachments, classify_file
from vericlaim.agents.image import (
    CONFIDENCE_THRESHOLD,
    IMGSZ,
    MIN_SIDE_PX,
    MODEL_NAME,
    VEHIDE_CLASSES,
    WEIGHTS_FILENAME,
    Detection,
    QualityReport,
    assess_image_quality,
    english_class,
    run_image_agent,
)
from vericlaim.agents.intake import load_synthetic_case
from vericlaim.config import REPO_ROOT
from vericlaim.schemas import ClassifiedFile

SVG = REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg"
MISSING_WEIGHTS = Path("models") / "missing-vehide.pt"


def _photo(
    name: str = "left-door.png", *, exists: bool = True, raster: bool = True
) -> ClassifiedFile:
    """A classified damage photo that the tests never have to open."""
    return ClassifiedFile(
        name=name,
        path=Path(name),
        exists=exists,
        attachment_type="image",
        kind="damage_photo",
        raster=raster,
        size_bytes=100 if exists else None,
    )


def _ok(_: Path) -> QualityReport:
    """Skip OpenCV: the photo is usable."""
    return QualityReport(ok=True)


def _run(files: list[ClassifiedFile], **kwargs: object):
    """Run the async agent from a synchronous test."""
    return asyncio.run(run_image_agent(files, weights_path=MISSING_WEIGHTS, **kwargs))  # type: ignore[arg-type]


def test_synthetic_photos_are_drawings() -> None:
    """The kit's damage photos are vector drawings, and case 004 has none."""
    dataset = REPO_ROOT / "data" / "synthetic-dataset"
    for claim_id in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
        loaded = load_synthetic_case(claim_id, dataset)
        assert loaded.claim is not None
        classified = classify_attachments(loaded.claim)
        output = _run(classified.files)
        photos = [item for item in classified.files if item.kind == "damage_photo"]
        assert output.evidences == []
        assert all(not item.raster for item in photos)
        assert len(output.errors) == len(photos)
        assert all(error.state == "low_quality" for error in output.errors)
    assert _photo_count("CLM-SYN-004", dataset) == 0


def _photo_count(claim_id: str, dataset: Path) -> int:
    """Number of damage photos classified on one synthetic claim."""
    loaded = load_synthetic_case(claim_id, dataset)
    assert loaded.claim is not None
    return sum(
        1 for item in classify_attachments(loaded.claim).files if item.kind == "damage_photo"
    )


def test_weights_contract_matches_the_training_notebook() -> None:
    """Inference uses the file name, resolution and threshold the notebook must train with."""
    assert WEIGHTS_FILENAME == "vehide-yolov8-seg.pt"
    assert IMGSZ == 640
    assert MODEL_NAME == "yolov8-seg"
    assert CONFIDENCE_THRESHOLD == 0.25


def test_svg_drawing_is_low_quality_and_not_a_detection() -> None:
    """The kit's illustrations are damage photos that YOLO cannot read."""
    drawing = classify_file(SVG, SVG.name)
    assert drawing.kind == "damage_photo"
    assert drawing.raster is False

    output = _run([drawing])

    assert output.evidences == []
    assert len(output.errors) == 1
    error = output.errors[0]
    assert error.state == "low_quality"
    assert error.source == "agent.image"
    assert "vector illustration, not a photo" in error.message
    assert SVG.name in error.message
    assert str(SVG) not in error.message


def test_missing_weights_do_not_invent_damage() -> None:
    """A real photo without the weight file is an extraction failure, not a guess."""
    output = _run([_photo()], quality_check=_ok)

    assert output.evidences == []
    assert output.errors[0].state == "extraction_failed"
    assert output.errors[0].message == "left-door.png: damage model unavailable"


def test_one_evidence_per_detection() -> None:
    """Detections use the image id prefix and the attributes the consistency agent reads."""
    found = Detection("dent", 0.91, (10.0, 20.0, 40.0, 80.0), 0.125)

    output = _run([_photo()], quality_check=_ok, detector=lambda _path: [found])

    assert output.errors == []
    assert len(output.evidences) == 1
    evidence = output.evidences[0]
    assert evidence.evidence_id == "ev-image-left-door-dent-1"
    assert evidence.source_type == "image"
    assert evidence.source_ref == "left-door.png#det-1"
    assert evidence.confidence == pytest.approx(0.91)
    assert "YOLOv8-seg" in evidence.claim
    assert evidence.attributes == {
        "damage_class": "dent",
        "bbox": [10.0, 20.0, 40.0, 80.0],
        "mask_area_ratio": 0.125,
        "model": "yolov8-seg",
        "image_quality": "ok",
    }


def test_no_detection_is_a_citable_fact() -> None:
    """An empty detector result ends with the suffix the consistency agent looks for."""
    output = _run([_photo("front.png")], quality_check=_ok, detector=lambda _path: [])

    evidence = output.evidences[0]
    assert evidence.evidence_id == "ev-image-front-no-damage"
    assert evidence.evidence_id.endswith("-no-damage")
    assert evidence.attributes["damage_class"] == "none"
    assert evidence.confidence == pytest.approx(1.0 - CONFIDENCE_THRESHOLD)
    assert output.errors == []


def test_detection_below_the_threshold_counts_as_no_damage() -> None:
    """A weak box is dropped, and the photo is reported as showing no damage."""
    weak = Detection("scratch", CONFIDENCE_THRESHOLD - 0.01, (0.0, 0.0, 2.0, 2.0), 0.01)

    output = _run([_photo()], quality_check=_ok, detector=lambda _path: [weak])

    assert output.evidences[0].evidence_id.endswith("-no-damage")
    assert output.errors == []


def test_poor_quality_skips_the_detector() -> None:
    """A failed quality check does not call the model."""
    called = {"count": 0}

    def detect(_path: Path) -> list[Detection]:
        called["count"] += 1
        return []

    def blurry(_path: Path) -> QualityReport:
        return QualityReport(ok=False, state="low_quality", reason="image is too blurry")

    output = _run([_photo()], quality_check=blurry, detector=detect)

    assert called["count"] == 0
    assert output.evidences == []
    assert output.errors[0].state == "low_quality"
    assert "too blurry" in output.errors[0].message


def test_detector_crash_is_an_error_not_a_silent_photo() -> None:
    """A model exception is recorded and does not become a no-damage evidence."""

    def explode(_path: Path) -> list[Detection]:
        raise RuntimeError(r"C:\secret\weights.pt failed")

    output = _run([_photo()], quality_check=_ok, detector=explode)

    assert output.evidences == []
    assert output.errors[0].state == "extraction_failed"
    assert output.errors[0].message == "left-door.png: damage detection failed"
    assert "secret" not in output.errors[0].message


def test_other_attachments_are_ignored() -> None:
    """Estimates and vector files in the same list do not hide a real detection."""
    estimate = ClassifiedFile(
        name="repair-estimate.txt",
        path=Path("repair-estimate.txt"),
        exists=True,
        attachment_type="text",
        kind="repair_estimate",
        raster=False,
    )
    found = Detection("crack", 0.8, (1.0, 1.0, 3.0, 3.0), 0.02)

    output = _run(
        [estimate, _photo()],
        quality_check=_ok,
        detector=lambda _path: [found],
    )

    assert [item.evidence_id for item in output.evidences] == ["ev-image-left-door-crack-1"]
    assert output.errors == []


def test_two_photos_with_the_same_name_keep_unique_ids() -> None:
    """Duplicate file names still satisfy the AgentOutput id rule."""
    output = _run(
        [_photo("door.png"), _photo("door.png")],
        quality_check=_ok,
        detector=lambda _path: [],
    )

    ids = [item.evidence_id for item in output.evidences]
    assert ids == ["ev-image-door-no-damage", "ev-image-door-2-no-damage"]
    assert output.ok is True


def test_quality_check_rejects_a_tiny_image_when_opencv_is_present(tmp_path: Path) -> None:
    """A generated raster below the minimum side is low quality. Skipped without OpenCV."""
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    small = numpy.zeros((MIN_SIDE_PX - 1, MIN_SIDE_PX - 1, 3), dtype="uint8")
    path = tmp_path / "tiny.png"
    assert cv2.imwrite(str(path), small)
    report = assess_image_quality(path)
    assert report.ok is False
    assert report.state == "low_quality"
    assert report.reason is not None
    assert f"{MIN_SIDE_PX - 1}x{MIN_SIDE_PX - 1}" in report.reason


def test_quality_library_or_real_check_does_not_raise(tmp_path: Path) -> None:
    """Missing OpenCV is reported. A missing file is unreadable when OpenCV is installed."""
    try:
        import cv2
    except ImportError:
        report = assess_image_quality(tmp_path / "absent.png")
        assert report.state == "extraction_failed"
        assert report.reason == "image quality library unavailable"
        return

    report = assess_image_quality(tmp_path / "absent.png")
    assert report.ok is False
    assert report.state == "extraction_failed"
    assert cv2 is not None


def test_vehide_codes_are_translated_and_kept() -> None:
    """VehiDE's Vietnamese class codes become English damage classes; the code stays citable."""
    assert english_class("mop_lom") == "dent"
    assert english_class("vo_kinh") == "broken-glass"
    assert english_class("unknown_class") == "unknown_class"
    assert set(VEHIDE_CLASSES) == {
        "be_den", "mat_bo_phan", "mop_lom", "rach", "thung", "tray_son", "vo_kinh",
    }  # fmt: skip

    found = Detection("broken-glass", 0.8, (0.0, 0.0, 5.0, 5.0), 0.1, source_class="vo_kinh")
    output = _run([_photo()], quality_check=_ok, detector=lambda _path: [found])

    evidence = output.evidences[0]
    assert evidence.evidence_id == "ev-image-left-door-broken-glass-1"
    assert "broken glass" in evidence.claim
    assert evidence.attributes["damage_class"] == "broken-glass"
    assert evidence.attributes["source_class"] == "vo_kinh"


def test_model_is_loaded_once_per_weights_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The YOLO model is cached: a second claim does not reload the weights."""
    weights = tmp_path / WEIGHTS_FILENAME
    weights.write_bytes(b"fake")
    loads: list[Path] = []

    def fake_loader(path: Path):
        loads.append(path)
        return lambda _image: [Detection("dent", 0.9, (0.0, 0.0, 1.0, 1.0), 0.0)]

    monkeypatch.setattr(image_module, "_yolo_detector", fake_loader)
    monkeypatch.setattr(image_module, "_DETECTORS", {})
    for _ in range(3):
        output = asyncio.run(run_image_agent([_photo()], weights_path=weights, quality_check=_ok))
        assert [e.evidence_id for e in output.evidences] == ["ev-image-left-door-dent-1"]
    assert len(loads) == 1


def test_unloadable_weights_are_an_extraction_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A corrupt weight file gives an explicit error, never a crash or invented damage."""
    weights = tmp_path / WEIGHTS_FILENAME
    weights.write_bytes(b"not a model")

    def broken_loader(_path: Path):
        raise RuntimeError("bad checkpoint")

    monkeypatch.setattr(image_module, "_yolo_detector", broken_loader)
    monkeypatch.setattr(image_module, "_DETECTORS", {})
    output = asyncio.run(run_image_agent([_photo()], weights_path=weights, quality_check=_ok))

    assert output.evidences == []
    assert output.errors[0].state == "extraction_failed"
    assert output.errors[0].message == "left-door.png: damage model could not be loaded"
