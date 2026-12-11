"""Tests for the zero-shot photo assessor (no model required)."""

from pathlib import Path

import pytest
from PIL import Image

from vericlaim.agents.image_agent_photo import (
    DAMAGE_CLASSES,
    DETECTION_CLASSES,
    Detection,
    DetectorTimeout,
    VisionBackendUnavailable,
    cache_key_for,
    findings_from_detections,
    process_photo,
)
from vericlaim.agents.image_agent_svg import BBox, Severity
from vericlaim.contracts.claim import Attachment, AttachmentKind


def _image(path: Path, size: tuple[int, int] = (800, 600)) -> Path:
    Image.new("RGB", size, color=(180, 180, 180)).save(path)
    return path


def _attachment(path: Path, kind: AttachmentKind = AttachmentKind.IMAGE) -> Attachment:
    return Attachment(
        path=path,
        relative_path=path.name,
        kind=kind,
        exists=path.is_file(),
        size_bytes=path.stat().st_size if path.is_file() else None,
    )


def _detection(label: str, confidence: float = 0.8, x: float = 10, y: float = 10,
               width: float = 100, height: float = 80) -> Detection:
    return Detection(
        label=label,
        confidence=confidence,
        bbox=BBox(x=x, y=y, width=width, height=height),
    )


def test_vocabulary_is_coherent():
    assert {"dent", "scratch"} <= DAMAGE_CLASSES
    assert {"dents", "scratches"} <= DAMAGE_CLASSES


def test_fine_tuned_model_labels_count_as_damage():
    detections = [
        _detection("dents", x=10, y=10, width=100, height=80),
        _detection("scratches", x=200, y=10, width=60, height=40),
    ]

    findings = findings_from_detections(detections, image_area=480000.0)

    assert len(findings) == 2
    assert findings[0].severity is Severity.MODERATE


def test_cache_key_depends_on_model(tmp_path):
    path = _image(tmp_path / "photo.png")

    assert cache_key_for(path) != cache_key_for(path, str(tmp_path / "model.pt"))


def test_findings_use_overlapping_part_zone():
    detections = [
        _detection("front bumper", x=0, y=0, width=200, height=120),
        _detection("dent", x=10, y=10, width=100, height=80),
    ]

    findings = findings_from_detections(detections, image_area=480000.0)

    assert len(findings) == 1
    assert findings[0].zone == "front_bumper"
    assert findings[0].severity is Severity.LIGHT


def test_findings_without_part_stay_unknown():
    findings = findings_from_detections(
        [_detection("scratch")], image_area=480000.0
    )

    assert findings[0].zone == "unknown"


def test_multiple_damages_raise_severity():
    detections = [
        _detection("dent", x=0, y=0),
        _detection("scratch", x=120, y=0),
        _detection("cracked glass", x=240, y=0),
    ]

    findings = findings_from_detections(detections, image_area=480000.0)

    assert findings[0].severity is Severity.MODERATE


def test_process_photo_with_injected_detector(tmp_path):
    path = _image(tmp_path / "photo.png")
    detections = [
        _detection("front bumper", x=0, y=0, width=300, height=200),
        _detection("dent", confidence=0.7, x=20, y=20, width=100, height=80),
    ]

    result = process_photo(
        _attachment(path), set(), detector=lambda _: detections
    )

    assert result.issues == []
    assert len(result.findings) == 1
    assert result.findings[0].zone == "front_bumper"
    assert result.evidence[0].evidence_id == "ev-image-photo-front-bumper"
    assert result.evidence[0].attributes["damage_type"] == "dent"
    assert result.evidence[0].confidence == 0.7
    assert result.cached is False


def test_process_photo_without_damage_emits_clear_evidence(tmp_path):
    path = _image(tmp_path / "clean.png")

    result = process_photo(
        _attachment(path),
        set(),
        detector=lambda _: [_detection("door", x=0, y=0, width=400, height=300)],
    )

    assert result.findings == []
    assert result.severity is Severity.NONE
    assert [entry.evidence_id for entry in result.evidence] == [
        "ev-image-photo-clear"
    ]


def test_missing_backend_is_reported(tmp_path):
    path = _image(tmp_path / "photo.png")

    def unavailable(_: Path) -> list[Detection]:
        raise VisionBackendUnavailable("ultralytics is not installed")

    result = process_photo(_attachment(path), set(), detector=unavailable)

    assert [issue.code for issue in result.issues] == ["vision_backend_unavailable"]
    assert result.issues[0].state.value == "extraction_failed"


def test_detector_timeout_is_reported(tmp_path):
    path = _image(tmp_path / "photo.png")

    def slow(_: Path) -> list[Detection]:
        raise DetectorTimeout("detection exceeded 20s")

    result = process_photo(_attachment(path), set(), detector=slow)

    assert [issue.code for issue in result.issues] == ["image_detection_timeout"]
    assert result.issues[0].state.value == "low_quality"


def test_non_image_attachment_is_rejected(tmp_path):
    path = tmp_path / "file.txt"
    path.write_text("hello", encoding="utf-8")

    result = process_photo(
        _attachment(path, AttachmentKind.DOCUMENT),
        set(),
        detector=lambda _: [],
    )

    assert [issue.code for issue in result.issues] == ["image_type_unsupported"]


def test_evidence_ids_stay_unique_across_calls(tmp_path):
    path = _image(tmp_path / "photo.png")
    detections = [_detection("dent", x=20, y=20, width=100, height=80)]
    taken: set[str] = set()

    first = process_photo(_attachment(path), taken, detector=lambda _: detections)
    second = process_photo(_attachment(path), taken, detector=lambda _: detections)

    assert first.evidence[0].evidence_id == "ev-image-photo-unknown"
    assert second.evidence[0].evidence_id == "ev-image-photo-unknown-2"


def test_trained_model_class_labels_are_damage():
    detections = [
        _detection("broken_lamp", x=0, y=0),
        _detection("missing_part", x=120, y=0),
        _detection("broken_glass", x=240, y=0),
    ]

    findings = findings_from_detections(detections, image_area=480000.0)

    assert len(findings) == 3
    assert findings[0].severity is Severity.MODERATE
