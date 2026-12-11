"""Image agent rules, with a fake detector: no PyTorch, no weights, no database."""

from __future__ import annotations

import io
import re

import pytest
from PIL import Image

from conftest import REPO, FakeDetector, FakeLocator, box, scene
from vericlaim.agents.image_agent import AgentConfig, ImageFile, analyse_images
from vericlaim.agents.panels import PanelHit
from vericlaim.agents.photo_hash import KnownPhoto, photo_hash
from vericlaim.evidence import EVIDENCE_ID_PATTERN

CONFIG = AgentConfig()


def jpeg(slot: str, seed: int = 1, path: str | None = None) -> ImageFile:
    return ImageFile(path=path or f"data/uploads/CLM-T/{slot}.jpg", slot=slot, kind="photo", content=scene(seed))


def by_id(report) -> dict:
    return {e.evidence_id: e for e in report.evidences}


def test_one_record_per_box_with_two_levels():
    """>= 0.5 is damage, 0.25-0.5 is possible damage; ids are numbered per damage type; confidence = score."""
    detector = FakeDetector([box("dent", 0.91), box("dent", 0.62), box("scratch", 0.31)])
    report = analyse_images([jpeg("damage_closeup")], detector, [], CONFIG)
    records = by_id(report)
    assert set(records) == {"ev-image-damage-closeup-dent-1", "ev-image-damage-closeup-dent-2",
                            "ev-image-damage-closeup-scratch-1"}
    first, scratch = records["ev-image-damage-closeup-dent-1"], records["ev-image-damage-closeup-scratch-1"]
    assert (first.attributes["level"], first.confidence, first.claim) == ("damage", 0.91,
                                                                          "The damage close-up shows a dent.")
    assert (scratch.attributes["level"], scratch.claim) == ("possible", "The damage close-up may show a scratch.")
    assert first.source_type == "image" and first.source_ref == "data/uploads/CLM-T/damage_closeup.jpg"
    assert first.attributes["box_px"] == [10.0, 20.0, 300.0, 400.0]
    assert detector.min_scores == [0.25]
    assert report.errors == []


def test_each_box_says_which_panel_it_is_on():
    """The panel model gets every box of the photo, and each record names the panel in its sentence."""
    locator = FakeLocator(PanelHit(panel="fender", side="right", share=0.86, score=0.89))
    report = analyse_images([jpeg("whole_car")], FakeDetector([box("crack", 0.92), box("dent", 0.31)]), [], CONFIG,
                            locator)
    crack, dent = by_id(report)["ev-image-whole-car-crack-1"], by_id(report)["ev-image-whole-car-dent-1"]
    assert crack.claim == "The whole-car photo shows a crack on the right fender."
    assert dent.claim == "The whole-car photo may show a dent on the right fender."
    assert {k: crack.attributes[k] for k in ("panel", "side", "panel_share", "panel_score", "panel_model")} == {
        "panel": "fender", "side": "right", "panel_share": 0.86, "panel_score": 0.89, "panel_model": "fake-locator"}
    assert crack.confidence == 0.92  # the record's confidence stays the damage score
    assert locator.boxes == [[(10.0, 20.0, 300.0, 400.0)] * 2] and report.errors == []


def test_a_panel_under_less_than_half_the_box_is_not_trusted():
    report = analyse_images([jpeg("whole_car")], FakeDetector([box("dent", 0.9)]), [], CONFIG,
                            FakeLocator(PanelHit(panel="headlight", side="left", share=0.4, score=0.95)))
    (record,) = report.evidences
    assert record.attributes["panel"] is None and "side" not in record.attributes
    assert record.claim == "The whole-car photo shows a dent."


def test_every_part_a_box_touches_is_kept_and_named():
    """A box on a crushed corner: the bumper is its panel, and it also touches the fender and the headlight."""
    hit = PanelHit(panel="front-bumper", side=None, share=0.6, score=0.9,
                   parts=("front-bumper", "left_fender", "left_headlight"))
    report = analyse_images([jpeg("damage_closeup")], FakeDetector([box("dent", 0.8)]), [], CONFIG, FakeLocator(hit))
    (record,) = report.evidences
    assert record.attributes["parts"] == ["front-bumper", "left_fender", "left_headlight"]
    assert record.claim == ("The damage close-up shows a dent on the front bumper, also touching the left fender, "
                            "left headlight.")


def test_a_box_with_no_main_panel_still_names_the_parts_it_touches():
    hit = PanelHit(panel="hood", side=None, share=0.35, score=0.9, parts=("hood", "windshield"))
    report = analyse_images([jpeg("whole_car")], FakeDetector([box("dent", 0.8)]), [], CONFIG, FakeLocator(hit))
    (record,) = report.evidences
    assert record.attributes["panel"] is None and record.attributes["parts"] == ["hood", "windshield"]
    assert record.claim == "The whole-car photo shows a dent touching the hood, windshield."


def test_a_failing_panel_model_keeps_the_damage_records():
    """The damage records stay, without a panel, and the error is reported (the run status becomes 'error')."""
    report = analyse_images([jpeg("whole_car")], FakeDetector([box("dent", 0.9)]), [], CONFIG,
                            FakeLocator(error=FileNotFoundError("panel model weights not found")))
    (record,) = report.evidences
    assert record.evidence_id == "ev-image-whole-car-dent-1" and "panel" not in record.attributes
    assert report.errors == ["data/uploads/CLM-T/whole_car.jpg: the panel model failed "
                             "(FileNotFoundError: panel model weights not found)"]


def test_the_panel_model_only_runs_on_photos_with_damage():
    locator = FakeLocator(PanelHit(panel="hood", side=None, share=1.0, score=0.9))
    report = analyse_images([jpeg("whole_car")], FakeDetector(), [], CONFIG, locator)
    assert [e.evidence_id for e in report.evidences] == ["ev-image-whole-car-clear"] and locator.boxes == []


def test_no_box_gives_one_clear_record():
    report = analyse_images([jpeg("whole_car")], FakeDetector(), [], CONFIG)
    (record,) = report.evidences
    assert record.evidence_id == "ev-image-whole-car-clear"
    assert (record.confidence, record.attributes["level"]) == (0.5, "clear")
    assert record.claim == "No damage is visible on the whole-car photo."


def test_number_plate_is_skipped():
    detector = FakeDetector([box("dent", 0.9)])
    report = analyse_images([jpeg("number_plate")], detector, [], CONFIG)
    assert report.evidences == [] and report.hashes == {} and detector.min_scores == []


def test_dataset_svg_drawings_use_their_text():
    files = [ImageFile(path=f"data/sample-claim/{name}.svg", slot=name, kind="svg",
                       content=(REPO / "data" / "sample-claim" / f"{name}.svg").read_bytes())
             for name in ("damage-left-side", "damage-front-bumper")]
    records = by_id(analyse_images(files, FakeDetector(), [], CONFIG))
    damage = records["ev-image-damage-left-side-damage"]
    assert damage.attributes == {"method": "svg_text", "level": "damage", "zone": "portiere avant gauche"}
    assert records["ev-image-damage-front-bumper-clear"].attributes["level"] == "clear"


def test_same_photo_twice_in_one_claim_is_a_duplicate_note():
    """Not a fraud signal: a 'duplicate' record, and no 'reused' record."""
    report = analyse_images([jpeg("damage_closeup", seed=3), jpeg("whole_car", seed=3)], FakeDetector(), [], CONFIG)
    duplicate = by_id(report)["ev-image-whole-car-duplicate"]
    assert duplicate.attributes["same_as"] == "data/uploads/CLM-T/damage_closeup.jpg"
    assert not any("reused" in e.evidence_id for e in report.evidences)


@pytest.mark.parametrize(("earlier_seed", "kind"), [(5, "reused"), (6, "similar"), (7, None)])
def test_photo_of_an_earlier_claim(earlier_seed, kind):
    """Same photo -> reused; a close hash -> similar; an unrelated photo -> nothing."""
    photo = jpeg("damage_closeup", seed=5)
    earlier_hash = photo_hash(Image.open(io.BytesIO(scene(earlier_seed))).convert("RGB"))
    if kind == "similar":  # flip 8 bits of the photo's own hash: between the two limits
        own = photo_hash(Image.open(io.BytesIO(photo.content)).convert("RGB"))
        earlier_hash = f"{int(own, 16) ^ 0xFF:016x}"
    report = analyse_images([photo], FakeDetector(), [KnownPhoto("CLM-OLD", "old.jpg", earlier_hash)], CONFIG)
    matches = [e for e in report.evidences if e.evidence_id.endswith(("-reused", "-similar"))]
    if kind is None:
        assert matches == []
        return
    (match,) = matches
    assert match.evidence_id == f"ev-image-damage-closeup-{kind}"
    assert (match.attributes["other_claim_id"], match.attributes["other_path"]) == ("CLM-OLD", "old.jpg")
    assert match.confidence == round(1 - match.attributes["distance"] / 64, 3)


def test_model_failure_gives_an_error_record_not_an_exception():
    """The pHash is still kept, so later claims can still be compared with this photo."""
    report = analyse_images([jpeg("damage_closeup")], FakeDetector(error=RuntimeError("out of memory")), [], CONFIG)
    (record,) = report.evidences
    assert record.evidence_id == "ev-image-damage-closeup-error"
    assert record.confidence == 0 and "RuntimeError: out of memory" in record.attributes["error"]
    assert len(report.errors) == 1 and report.hashes


def test_unreadable_photo_gives_an_error_record():
    bad = ImageFile(path="data/uploads/CLM-T/whole_car.jpg", slot="whole_car", kind="photo", content=b"not a jpeg")
    report = analyse_images([bad], FakeDetector(), [], CONFIG)
    assert [e.evidence_id for e in report.evidences] == ["ev-image-whole-car-error"]
    assert report.hashes == {}


def test_every_id_follows_the_contract():
    detector = FakeDetector([box("shattered_glass", 0.8), box("flat_tire", 0.4)])
    report = analyse_images([jpeg("damage_closeup"), jpeg("whole_car", seed=2)], detector, [], CONFIG)
    assert report.evidences
    assert all(re.fullmatch(EVIDENCE_ID_PATTERN, e.evidence_id) for e in report.evidences)
