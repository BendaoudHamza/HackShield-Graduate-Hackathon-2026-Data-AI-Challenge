import numpy as np
import pytest

from vericlaim.config import DATA_DIR
from vericlaim.vision import DamageAnalyzer, color_outliers, fallback_location, image_quality, severity_for, ViewResult

from conftest import needs_vision


def test_svg_schematic():
    r = DamageAnalyzer.analyze_svg(DATA_DIR / "sample-claim" / "damage-left-side.svg")
    assert r.view == "left" and r.detections and r.detections[0]["location"] == "portiere avant gauche"
    assert "synthetic" in r.method
    assert not DamageAnalyzer.analyze_svg(DATA_DIR / "sample-claim" / "damage-front-bumper.svg").detections


def test_blur_detection():
    import cv2
    rng = np.random.default_rng(0)
    sharp = (rng.random((480, 640, 3)) * 255).astype("uint8")
    assert image_quality(sharp)["usable"]
    assert not image_quality(cv2.GaussianBlur(sharp, (41, 41), 0))["usable"]


def test_severity_rules():
    assert severity_for("rayure_peinture", 0.05) == "minor"
    assert severity_for("bosse", 0.5) == "severe"
    assert severity_for("trou", 0.01) == "moderate"


def test_fallback_location():
    assert fallback_location("front", 0.5, 0.8) == "pare-chocs avant"
    assert fallback_location("left", 0.1, 0.5) == "aile avant gauche"


def test_color_outlier():
    mk = lambda v, c: ViewResult(v, "f", "m", {}, body_color_lab=c)
    res = [mk("front", [120, 128, 128]), mk("rear", [122, 127, 129]), mk("left", [121, 128, 127]),
           mk("right", [60, 170, 90])]
    assert [o["view"] for o in color_outliers(res)] == ["right"]


@needs_vision
def test_photo_inference(tmp_path):
    rng = np.random.default_rng(1)
    import cv2
    p = tmp_path / "x.jpg"
    cv2.imwrite(str(p), (rng.random((480, 640, 3)) * 255).astype("uint8"))
    r = DamageAnalyzer().analyze(p, "front")
    assert "yolov8s-seg-vehide" in r.method and "yolo11m-cardd" in r.method and r.error is None


def test_view_coherence():
    from vericlaim.vision import view_coherence
    assert view_coherence("rear", {"front_bumper": 0.2, "hood": 0.1})["looks_like"] == "front"
    assert view_coherence("front", {"front_bumper": 0.2, "back_left_light": 0.01}) is None
    assert view_coherence("top", {"front_bumper": 0.3}) is None
