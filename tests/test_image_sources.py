"""Image evidence says where it comes from (D-17): SVG text annotations are never passed off as computer vision."""

import importlib.util

import pytest

from vericlaim.citations.validator import validate_decision
from vericlaim.contract.index import ContractIndex
from vericlaim.models import Attachment
from vericlaim.specialists.image import run_image

needs_imagehash = pytest.mark.skipif(importlib.util.find_spec("imagehash") is None,
                                     reason="the pHash evidence needs the photos extra (imagehash)")

INDEX = ContractIndex()


def test_svg_evidence_is_labelled_annotation(kit_results):
    images = [e for r in kit_results.values() for e in r.store.by_source("image")]
    assert len(images) == 3  # SYN-001, 002, 003 each have one SVG; SYN-004 has none
    for e in images:
        assert (e.attributes["source"], e.attributes["vision"], e.method) == ("annotation", False, "svg_annotation")


def test_explanation_discloses_annotations_in_both_languages(kit_results):
    d = kit_results["CLM-SYN-001"].decision
    assert "damage-left-side.svg" in d.explanation and "not from computer vision" in d.explanation
    assert "vision par ordinateur" in d.explanation_fr


def test_validator_rejects_a_decision_hiding_the_annotation_source(kit_results):
    res = kit_results["CLM-SYN-001"]
    d = res.decision.model_copy(deep=True)
    d.explanation = d.explanation.split(" Note:")[0]
    rep = validate_decision(d, res.store, INDEX)
    assert not rep.valid and any("D-17" in e for e in rep.errors)


class _FakeDetector:
    def detect(self, _path):
        return {"detections": [{"class": "dent", "confidence": 0.8, "box_xyxy": [0, 0, 50, 50],
                                "area_fraction": 0.05, "threshold": 0.4}], "support": "strong",
                "model": "fake.pt", "model_sha256": "0" * 64, "imgsz": 640}


def _photo(tmp_path):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (400, 300), "white")
    draw = ImageDraw.Draw(im)
    for i in range(0, 400, 20):
        draw.line([(i, 0), (400 - i, 300)], fill=(i % 255, 40, 90), width=3)
    path = tmp_path / "photo.png"
    im.save(path)
    return Attachment(attachment_id="att-1", path="photo.png", declared_type="image", resolved_path=str(path),
                      exists=True, readable=True, detected_type="raster")


@needs_imagehash
def test_raster_detector_evidence_is_labelled_vision(tmp_path):
    out = run_image(_photo(tmp_path), 1, _FakeDetector())
    *vision, ph = out.evidences
    assert len(vision) == 2  # the photo, then one evidence per detection
    for e in vision:
        assert (e.attributes["source"], e.attributes["vision"], e.method) == ("vision", True, "vision_model")
    # the pHash evidence is computed from the pixels, not by the model
    assert (ph.evidence_id, ph.attributes["source"], ph.attributes["vision"], ph.method) == \
        ("ev-image-photo-phash", "none", False, "rule")


@needs_imagehash
def test_raster_without_detector_is_not_vision(tmp_path):
    out = run_image(_photo(tmp_path), 1, None)
    e, ph = out.evidences
    assert (e.attributes["source"], e.attributes["vision"]) == ("none", False)
    assert ph.evidence_id == "ev-image-photo-phash" and not ph.attributes["vision"]
    assert out.stage.status == "skipped"
