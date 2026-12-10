from __future__ import annotations

import numpy as np
import pytest

from backend.multimodal.agents import VisionAgent
from backend.multimodal.common import llm
from backend.multimodal.vision import opencv_detector, svg, vlm
from backend.multimodal.vision.agent import _fuse, compose_zone, derive_side, iou, orientation_is_reliable

from .conftest import SAMPLE, png_file, run_agent


class _R:
    """Flatten AgentReport for terse assertions."""

    def __init__(self, rep):
        self.rep, self.result = rep, rep.result
        self.status, self.evidences, self.errors = rep.result.status, rep.result.evidences, rep.result.errors
        self.artifacts = rep.artifacts

    def evidence_ids(self):
        return [e.evidence_id for e in self.evidences]


def _run(*paths):
    return _R(run_agent(VisionAgent, *paths))


# --- SVG security ------------------------------------------------------------

def test_sanitize_removes_answer_text_and_active_content():
    raw = (
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="100" height="100">'
        "<title>Dommage portiere</title><desc>zone rouge</desc><script>alert(1)</script>"
        '<foreignObject><div>x</div></foreignObject><text x="1" y="1">REPONSE</text>'
        '<image href="http://evil.example/x.png" width="10" height="10"/>'
        '<rect width="10" height="10" onload="alert(2)" fill="url(http://evil.example/p)"/>'
        '<rect width="5" height="5" fill="#ff0000"/></svg>'
    )
    clean, report = svg.sanitize_svg(raw)
    for needle in ("REPONSE", "Dommage", "zone rouge", "script", "foreignObject", "evil.example", "onload"):
        assert needle not in clean
    assert report.removed_text_chars > 0
    assert svg.rasterize_svg(clean).startswith(b"\x89PNG")


def test_billion_laughs_rejected():
    bomb = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]><svg xmlns="http://www.w3.org/2000/svg">&lol2;</svg>'
    with pytest.raises(svg.SVGRejected):
        svg.sanitize_svg(bomb)


def test_non_svg_root_rejected():
    with pytest.raises(svg.SVGRejected):
        svg.sanitize_svg("<html><body/></html>")


def test_official_svgs_contain_no_text_after_sanitize():
    for p in SAMPLE.glob("*.svg"):
        clean, report = svg.sanitize_svg(p.read_text(encoding="utf-8"))
        assert "<text" not in clean and "<title" not in clean and "SYNTHETIQUE" not in clean
        assert report.removed_text_chars > 0


# --- deterministic path ------------------------------------------------------------

def test_sample_svgs_opencv_only():
    r = _run(SAMPLE / "damage-left-side.svg", SAMPLE / "damage-front-bumper.svg", SAMPLE / "damage-rear-view.svg")
    assert r.status == "success"
    ids = r.evidence_ids()
    assert "ev-image-left-side-damage" in ids
    assert "ev-image-front-bumper-clear" in ids and "ev-image-rear-view-clear" in ids
    left = next(e for e in r.evidences if e.evidence_id == "ev-image-left-side-damage")
    a = left.attributes
    assert a["analysis_method"] == "opencv" and a["zone"] == "unknown" and a["severity"] == "moderate"
    assert a["image_width_px"] == 1200 and a["image_height_px"] == 700 and a["mask_polygon_normalized"]
    assert left.source_ref.startswith("damage-left-side.svg#bbox=")
    assert left.confidence <= 0.6  # heuristic alone stays low-confidence
    x0, y0, x1, y1 = a["bbox_normalized"]
    # drawn damage rectangle in the SVG: x 465..620, y 280..395 on 1200x700
    assert iou([x0, y0, x1, y1], [465 / 1200, 280 / 700, 620 / 1200, 395 / 700]) > 0.7


def test_result_does_not_depend_on_file_name(tmp_path):
    """Renaming the damaged image to a 'clear' name must not change the finding."""
    target = tmp_path / "front-bumper-intact.svg"
    target.write_bytes((SAMPLE / "damage-left-side.svg").read_bytes())
    r = _run(target)
    assert r.evidences[0].evidence_id.endswith("-damage")


def test_blank_image_is_low_quality(tmp_path):
    p = png_file(tmp_path / "blank.png", np.full((600, 800, 3), 128))
    r = _run(p)
    assert r.status == "failure" and {e.code for e in r.errors} == {"low_quality"}
    assert r.evidences[0].attributes["image_quality"] == "unusable"


def _scene() -> np.ndarray:
    import cv2

    img = np.full((600, 800, 3), 200, np.uint8)
    rng = np.random.default_rng(0)
    for _ in range(40):
        x, y = rng.integers(0, 760), rng.integers(0, 560)
        cv2.rectangle(img, (int(x), int(y)), (int(x + rng.integers(20, 200)), int(y + rng.integers(20, 120))),
                      tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
    cv2.putText(img, "PARE-CHOCS", (80, 300), cv2.FONT_HERSHEY_SIMPLEX, 2, (20, 20, 20), 4)
    return img


def test_blurry_photo_is_low_quality(tmp_path):
    import cv2

    r = _run(png_file(tmp_path / "blur.png", cv2.GaussianBlur(_scene(), (0, 0), 3)))
    assert "blurry" in r.artifacts["images"][0]["quality"]["issues"]
    assert r.status == "failure"


def test_sharp_closeup_with_smooth_areas_is_not_blurry():
    """Regression: a sharp scratch on a large smooth panel (VehiDE close-ups) was flagged blurry."""
    import cv2

    from backend.multimodal.vision import quality

    img = np.full((1512, 2016, 3), 175, np.uint8)  # smooth panel
    cv2.line(img, (600, 1100), (1300, 800), (240, 240, 240), 6)  # one sharp scratch
    cv2.line(img, (0, 1300), (2016, 1000), (90, 90, 90), 3)  # panel edge
    q = quality.assess(img)
    assert "blurry" not in q.issues, q


def test_photo_without_llm_abstains(tmp_path):
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (600, 800, 3))
    r = _run(png_file(tmp_path / "photo.png", img))
    assert not any(e.evidence_id.endswith(("-damage", "-clear")) for e in r.evidences)
    assert r.status == "failure" and {e.code for e in r.errors} <= {"extraction_failed", "low_quality"}


def test_unsupported_and_spoofed_files(tmp_path):
    fake = tmp_path / "fake.png"
    fake.write_text("not an image at all, just text", encoding="utf-8")
    r = _run(fake)
    # text content is not an image: the vision agent does not take it
    assert r.status == "skipped" and not r.evidences


# --- LLM path (mocked: tests the code, produces no metric) -------------------------

def _fake_vlm(damages):
    return vlm.VLMImageAnalysis(
        vehicle_present=True, is_photograph=False, view="left_side", image_usable=True,
        usability_issues=[], damage_visible=bool(damages), damages=damages,
        uncertainty_notes="", suspicious_instructions_found=False,
    )


def _region(bbox, severity="moderate"):
    return opencv_detector.Region(bbox=bbox, polygon=[], area_px=100, area_ratio_vehicle=0.1,
                                  severity=severity, mean_hsv=[0, 0, 0], position_hint="x")


def _det(*regions):
    return opencv_detector.DetectorResult(applicable=True, vehicle_bbox=[0.1, 0.3, 0.9, 0.7], regions=list(regions))


def test_fusion_agreement_raises_confidence():
    d = vlm.VLMDamage(zone="left_front_door", zone_raw="portiere avant gauche", damage_type="dent", severity="moderate",
                      bbox=[0.39, 0.40, 0.52, 0.57], confidence=0.8, visual_evidence="zone enfoncee")
    f = _fuse(_det(_region([0.38, 0.39, 0.52, 0.57])), _fake_vlm([d]))
    assert f["zone"] == "left_front_door" and f["agreement"] == "agree" and f["confidence"] > 0.8


def test_fusion_disagreement_lowers_confidence():
    d = vlm.VLMDamage(zone="rear_bumper", zone_raw="pare-chocs arriere", damage_type="scratch", severity="minor",
                      bbox=[0.05, 0.05, 0.1, 0.1], confidence=0.8, visual_evidence="x")
    f = _fuse(_det(_region([0.38, 0.39, 0.52, 0.57])), _fake_vlm([d]))
    assert f["agreement"] == "disagree" and f["confidence"] < 0.8


def test_unknown_vlm_severity_falls_back_to_measured_area():
    d = vlm.VLMDamage(zone="other", zone_raw="vitre laterale", damage_type="crack", severity="unknown",
                      bbox=[0.38, 0.39, 0.52, 0.57], confidence=0.85, visual_evidence="zone rouge")
    f = _fuse(_det(_region([0.38, 0.39, 0.52, 0.57])), _fake_vlm([d]))
    assert f["severity"] == "moderate" and f["severity_method"] == "area_ratio"


def test_llm_unavailable_falls_back_to_opencv(monkeypatch):
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)

    def boom(*a, **k):
        raise llm.LLMUnavailable("timeout", retryable=True, code="timeout")

    monkeypatch.setattr(vlm, "name_region_voted", boom)
    r = _run(SAMPLE / "damage-left-side.svg")
    assert r.status == "partial"
    assert r.evidences[0].attributes["analysis_method"] == "opencv"
    assert any(e.code == "timeout" and e.retryable for e in r.errors)


def test_out_of_domain_from_vlm(monkeypatch):
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)
    res = _fake_vlm([]).model_copy(update={"vehicle_present": False, "view": "unknown"})
    monkeypatch.setattr(vlm, "analyze_voted", lambda png, usage: (res, vlm.VoteInfo(3, 3)))
    r = _run(SAMPLE / "damage-rear-view.svg")
    assert r.evidences[0].attributes["image_quality"] == "out_of_domain"


# --- option 1: illustration -> OpenCV localises, the model names the part --------

def _part(**kw):
    base = dict(vehicle_present=True, view="left_side", front_of_vehicle_in_image="left",
                marked_region_is_damage_marker=True, part_family="door", longitudinal_position="undetermined",
                part_raw="portiere", damage_type="crack", confidence=0.8, visual_evidence="zone marquee",
                uncertainty_notes="", suspicious_instructions_found=False)
    base.update(kw)
    return vlm.VLMPartNaming(**base)


def test_illustration_uses_part_naming_and_geometric_side(monkeypatch):
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)
    seen = {}

    def fake(png, bbox, usage, votes=None):
        seen["png"], seen["bbox"] = png, bbox
        return _part(), vlm.VoteInfo(3, 3)

    monkeypatch.setattr(vlm, "name_region_voted", fake)
    monkeypatch.setattr(vlm, "analyze_voted", lambda *a, **k: pytest.fail("open analysis must not run"))
    r = _run(SAMPLE / "damage-left-side.svg")
    a = r.evidences[0].attributes
    assert r.artifacts["images"][0]["vision_mode"] == "illustration-part-naming"
    assert a["analysis_method"] == "opencv-localization+openai-part-naming"
    # profile facing image-left shows the left side; the region lies in the front half
    assert a["zone"] == "left_front_door" and a["zone_raw"] == "portière avant gauche"
    assert a["severity"] == "moderate" and a["severity_method"] == "area_ratio"
    assert a["part_naming"]["longitudinal_method"] == "geometry"
    assert seen["png"][:8] == b"\x89PNG\r\n\x1a\n" and len(seen["bbox"]) == 4


def test_illustration_undetermined_orientation_stays_explicit(monkeypatch):
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)
    monkeypatch.setattr(vlm, "name_region_voted",
                        lambda *a, **k: (_part(front_of_vehicle_in_image="undetermined"), vlm.VoteInfo(3, 3)))
    a = _run(SAMPLE / "damage-left-side.svg").evidences[0].attributes
    assert a["zone"] == "unknown" and "non déterminable" in a["zone_raw"]


def test_split_orientation_vote_withholds_side_and_front_rear(monkeypatch):
    """Seen on damage-left-side.svg: 2/3 votes said 'front points right' -> 'portière arrière droite'.

    Without unanimity neither the side nor front/rear is asserted; the part family is kept.
    """
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)
    note = "L'avant est déduit de l'inclinaison du profil à droite."
    monkeypatch.setattr(vlm, "name_region_voted",
                        lambda *a, **k: (_part(front_of_vehicle_in_image="right", view="right_side",
                                               longitudinal_position="rear", uncertainty_notes=note),
                                         vlm.VoteInfo(3, 2)))
    a = _run(SAMPLE / "damage-left-side.svg").evidences[0].attributes
    assert a["zone"] == "unknown"
    assert a["zone_raw"] == "portière (côté et avant/arrière non déterminable)"
    assert "droite" not in a["zone_raw"] and "arrière droite" not in a["zone_raw"]
    assert a["part_naming"]["side"] == "undetermined" and a["part_naming"]["longitudinal"] == "undetermined"
    assert a["part_naming"]["longitudinal_method"] == "withheld_split_vote"
    assert a["part_naming"]["orientation_votes"] == "2/3"
    # the model's note justified an orientation that was not retained: it is replaced
    assert "non unanimes (2/3)" in a["uncertainty"] and note not in a["uncertainty"]


@pytest.mark.parametrize("votes,agree,reliable", [(3, 3, True), (2, 2, True), (3, 2, False), (2, 1, False), (1, 1, False)])
def test_orientation_requires_unanimous_vote(votes, agree, reliable):
    assert orientation_is_reliable(vlm.VoteInfo(votes, agree)) is reliable


def test_region_not_a_damage_marker_is_flagged(monkeypatch):
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)
    monkeypatch.setattr(vlm, "name_region_voted",
                        lambda *a, **k: (_part(marked_region_is_damage_marker=False, part_family="lamp"),
                                         vlm.VoteInfo(3, 3)))
    r = _run(SAMPLE / "damage-left-side.svg")
    assert r.evidences[0].confidence <= 0.4
    assert any("Desaccord" in e.message for e in r.errors)


@pytest.mark.parametrize("front,cx,expected", [
    ("left", 0.3, "left"), ("right", 0.3, "right"),
    ("toward_viewer", 0.2, "right"), ("toward_viewer", 0.8, "left"),
    ("away_from_viewer", 0.2, "left"), ("away_from_viewer", 0.8, "right"),
    ("toward_viewer", 0.5, "undetermined"), ("undetermined", 0.2, "undetermined"),
])
def test_derive_side(front, cx, expected):
    assert derive_side(front, [cx - 0.05, 0.4, cx + 0.05, 0.5], [0.0, 0.2, 1.0, 0.8]) == expected


def test_compose_zone():
    assert compose_zone("door", "right", "rear") == ("right_rear_door", "portière arrière droite")
    assert compose_zone("bumper", "undetermined", "front") == ("front_bumper", "pare-chocs avant")
    assert compose_zone("door", "undetermined", "undetermined") == (
        "unknown", "portière (côté et avant/arrière non déterminable)")
    assert compose_zone("bumper", "left", "undetermined") == ("unknown", "pare-chocs (avant/arrière non déterminable)")
    assert compose_zone("fender", "left", "front")[0] == "other"
    assert compose_zone("door", "undetermined", "front")[0] == "unknown"


# --- self-consistency voting + cache (mocked calls) -------------------------------

def _dmg(conf=0.8):
    return vlm.VLMDamage(zone="other", zone_raw="x", damage_type="crack", severity="moderate",
                         bbox=[0.38, 0.39, 0.52, 0.57], confidence=conf, visual_evidence="x")


def _seq(monkeypatch, answers):
    it = iter(answers)

    def fake(png, usage):
        usage.llm_calls += 1
        usage.prompt_tokens += 10
        a = next(it)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(vlm, "_single", fake)


@pytest.fixture
def no_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("MM_VLM_CACHE", "0")
    monkeypatch.setattr(vlm, "CACHE_DIR", tmp_path)


def test_vote_majority_damage(monkeypatch, no_cache):
    from backend.multimodal.contracts import Usage

    _seq(monkeypatch, [_fake_vlm([_dmg(0.7)]), _fake_vlm([]), _fake_vlm([_dmg(0.9)])])
    u = Usage()
    res, info = vlm.analyze_voted(b"png", u, votes=3)
    assert res.damages[0].confidence == 0.9 and (info.agree, info.votes) == (2, 3)
    assert u.llm_calls == 3 and u.prompt_tokens == 30  # every call is accounted for


def test_vote_tie_is_conservative(monkeypatch, no_cache):
    from backend.multimodal.contracts import Usage

    _seq(monkeypatch, [_fake_vlm([_dmg()]), _fake_vlm([])])
    res, info = vlm.analyze_voted(b"png", Usage(), votes=2)
    assert res.damages == [] and info.ratio == 0.5


def test_vote_partial_failure_and_total_failure(monkeypatch, no_cache):
    from backend.multimodal.contracts import Usage

    _seq(monkeypatch, [_fake_vlm([_dmg()]), llm.LLMUnavailable("x", True), _fake_vlm([_dmg()])])
    res, info = vlm.analyze_voted(b"png", Usage(), votes=3)
    assert info.votes == 2 and res.damages
    _seq(monkeypatch, [llm.LLMUnavailable("x", True)] * 3)
    with pytest.raises(llm.LLMUnavailable):
        vlm.analyze_voted(b"png", Usage(), votes=3)


def test_vote_cache_makes_results_reproducible(monkeypatch, tmp_path):
    from backend.multimodal.contracts import Usage

    monkeypatch.setenv("MM_VLM_CACHE", "1")
    monkeypatch.setattr(vlm, "CACHE_DIR", tmp_path)
    _seq(monkeypatch, [_fake_vlm([_dmg()])] * 3)
    first, _ = vlm.analyze_voted(b"png", Usage(), votes=3)
    _seq(monkeypatch, [])  # any new call would raise StopIteration
    u = Usage()
    second, info = vlm.analyze_voted(b"png", u, votes=3)
    assert info.cached and second == first and u.llm_calls == 0


def test_split_vote_lowers_confidence(monkeypatch):
    monkeypatch.setattr(llm, "llm_configured", lambda role="VISION": True)
    monkeypatch.setattr(vlm, "name_region_voted", lambda *a, **k: (_part(), vlm.VoteInfo(3, 3)))
    unanimous = _run(SAMPLE / "damage-left-side.svg").evidences[0]
    monkeypatch.setattr(vlm, "name_region_voted", lambda *a, **k: (_part(), vlm.VoteInfo(3, 2)))
    split = _run(SAMPLE / "damage-left-side.svg").evidences[0]
    assert split.confidence < unanimous.confidence
    assert split.attributes["vlm_vote"] == "2/3" and unanimous.attributes["vlm_vote"] == "3/3"
