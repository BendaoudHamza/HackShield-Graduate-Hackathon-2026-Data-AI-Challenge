"""The fraud signals and the consistency audit, on hand-built records (plan section 5, spec 003)."""

from __future__ import annotations

import pytest

from conftest import claim_records, ev
from vericlaim.consistency import audit_consistency, sides
from vericlaim.fraud import assess_fraud, fraud_label


def names(fraud) -> list[str]:
    return [s.split(" ", 1)[0] for s in fraud.signals]


def test_a_clean_claim_has_no_signal():
    fraud = assess_fraud(claim_records())
    assert (fraud.score, fraud.signals, fraud.not_checked) == (0.0, [], [])


def test_three_contradictions_give_0_88_and_cite_their_records():
    """CLM-SYN-003: estimate dated before the incident, 9,800 claimed for a 1,850 estimate, files of an earlier
    claim.
    """
    records = claim_records(incident="2026-11-25", claimed=9800) + [
        ev("ev-form-attachment-2-reused", other_claim_id="CLM-SYN-001", other_claim_ids=["CLM-SYN-001"])]
    fraud = assess_fraud(records)
    assert names(fraud) == ["estimate_before_incident", "amount_far_above_estimate", "attachment_reused"]
    assert fraud.score == 0.88 and fraud_label(fraud.score) == "high"
    assert set(fraud.evidence_ids) == {"ev-pdf-estimate-date", "ev-form-incident-date", "ev-form-claimed-amount",
                                       "ev-pdf-estimate-amount", "ev-form-attachment-2-reused"}
    assert fraud.signals[1].startswith(
        "amount_far_above_estimate (0.5): the claimed amount 9,800.00 EUR is more than twice")
    assert fraud.signals[2].endswith("already sent with claim CLM-SYN-001 (ev-form-attachment-2-reused)")


def test_exactly_twice_the_estimate_does_not_fire_and_a_recent_policy_does():
    fraud = assess_fraud(claim_records(claimed=3700, start="2026-11-01"))
    assert names(fraud) == ["policy_started_recently"]
    assert (fraud.score, fraud_label(fraud.score)) == (0.2, "low")


def test_missing_or_poor_evidence_is_never_a_signal():
    """Clause C-03: no estimate, no image, a low-quality photo: nothing fires."""
    records = claim_records(estimate=None, damage=None) + [
        ev("ev-missing-estimate", document="repair_estimate", low_quality_files=["a.jpg"]),
        ev("ev-form-attachment-1", quality="low", note="The photo is too dark.")]
    assert assess_fraud(records).signals == []


def test_a_similar_photo_is_not_counted_as_reused():
    records = claim_records() + [ev("ev-image-closeup-similar", "image", 0.8, level="similar", other_claim_id="CLM-A")]
    assert assess_fraud(records).signals == []


def test_labels():
    assert [fraud_label(s) for s in (0.0, 0.29, 0.3, 0.49, 0.5, 0.88)] == ["low", "low", "medium", "medium", "high",
                                                                          "high"]


def test_a_document_that_gives_another_accident_date_is_inconsistent():
    records = claim_records(incident="2026-11-24") + [
        ev("ev-pdf-estimate-incident-date", "pdf", 0.95, incident_date="2026-11-17", document_type="repair_estimate")]
    consistency = audit_consistency(records)
    assert consistency.status == "inconsistent"
    assert consistency.issues == ["incident_date_mismatch: the repair_estimate gives 2026-11-17 as the date of the "
                                  "accident, the customer declared 2026-11-24 (ev-pdf-estimate-incident-date, "
                                  "ev-form-incident-date)"]


def test_two_documents_naming_different_plates_are_inconsistent_and_the_same_plate_is_not():
    same = [ev("ev-pdf-estimate-vehicle", "pdf", plate="AB-123-CD"),
            ev("ev-pdf-invoice-vehicle", "pdf", plate="ab123cd")]
    assert audit_consistency(claim_records() + same).status == "consistent"
    other = [same[0], ev("ev-pdf-invoice-vehicle", "pdf", plate="ZZ-999-ZZ")]
    assert audit_consistency(claim_records() + other).issues[0].startswith("vehicle_plate_mismatch")


def zones(story: str, drawing: str, repaired: str):
    """A claim whose story, drawing and repair estimate each say where the damage is."""
    return claim_records(damage=None) + [
        ev("ev-form-description", text=story),
        ev("ev-image-damage-closeup-damage", "image", 0.5, level="damage", zone=drawing),
        ev("ev-pdf-estimate-zone", "pdf", 0.95, zone=repaired, parts=[], document_type="repair_estimate")]


def test_the_side_of_the_car_a_text_names():
    assert sides("avant droit") == {"front_rear": "front", "left_right": "right"}
    assert sides("Feu arrière gauche") == {"front_rear": "rear", "left_right": "left"}
    assert sides("the rear-view mirror broke right away; I was in front of a shop") == {}
    assert sides("damage at the front and the rear, on the left") == {"left_right": "left"}


def test_opposite_sides_are_a_contradiction_and_a_story_mismatch():
    """The mock data's 'damaged zone differs': the estimate repairs the front right, the story and drawing say rear
    left.
    """
    records = zones("A car reversed into mine; the rear left door is damaged.", "carrosserie arrière gauche",
                    "avant droit")
    consistency, fraud = audit_consistency(records), assess_fraud(records)
    assert consistency.status == "inconsistent"
    assert consistency.issues[0].startswith("damage_zone_mismatch: the sources put the damage on opposite sides")
    assert names(fraud) == ["damage_story_mismatch"] and (fraud.score, fraud_label(fraud.score)) == (0.3, "medium")
    assert set(fraud.evidence_ids) == {"ev-form-description", "ev-pdf-estimate-zone"}


@pytest.mark.parametrize(("story", "drawing", "repaired"), [
    ("Side impact; the left front door and mirror are damaged.", "latéral gauche", "latéral gauche"),
    ("Lateral impact while parking.", "latéral gauche", "avant gauche"),
    ("The car in front braked; my front bumper is damaged.", "avant", "Pare-chocs avant"),
])
def test_sides_that_are_not_opposite_do_not_contradict(story, drawing, repaired):
    records = zones(story, drawing, repaired)
    assert audit_consistency(records).status == "consistent" and assess_fraud(records).signals == []


def test_an_accident_report_in_another_city_is_a_contradiction():
    report = {"document_type": "constat"}
    elsewhere = claim_records() + [ev("ev-form-incident-location", location="Lyon"),
                                   ev("ev-pdf-constat-location", "pdf", 0.9, location="Rue Nationale, Lille", **report)]
    consistency = audit_consistency(elsewhere)
    assert consistency.status == "inconsistent"
    assert consistency.issues == ["location_mismatch: the constat places the accident at Rue Nationale, Lille, the "
                                  "customer declared Lyon (ev-pdf-constat-location, ev-form-incident-location)"]
    same = claim_records() + [ev("ev-form-incident-location", location="Lille"),
                              ev("ev-pdf-constat-location", "pdf", 0.9, location="12 rue de Paris, Lille", **report)]
    assert audit_consistency(same).status == "consistent"


def test_the_parts_found_on_a_photo_do_not_count_as_a_side_yet():
    """The parts model sometimes names the wrong side of a damaged car, so photo parts stay out of the check."""
    records = claim_records(damage=None) + [
        ev("ev-form-description", text="The rear left door is damaged."),
        ev("ev-image-damage-closeup-dent-1", "image", 0.8, level="damage", parts=["front-bumper", "right_fender"])]
    assert audit_consistency(records).status == "consistent" and assess_fraud(records).signals == []


def read_side(story: str, **side):
    """The side reader's record for a story."""
    return ev("ev-form-description-side", text=story, reader="fake-side-model",
              **{"front_rear": None, "left_right": None, **side})


def test_the_side_reader_replaces_the_regex_on_the_description():
    """'I turned right' names no side of the car: the regex reads 'right', the side reader only 'rear', so a rear
    left drawing and estimate agree with the story.
    """
    story = "I turned right at the junction and a scooter scratched my rear bumper."
    plain = zones(story, "carrosserie arrière gauche", "arrière gauche")
    assert audit_consistency(plain).status == "inconsistent"
    read = plain + [read_side(story, front_rear="rear")]
    assert audit_consistency(read).status == "consistent" and assess_fraud(read).signals == []


def test_a_description_its_two_readers_read_differently_is_ambiguous():
    """The words say front ("l'avant"), the side reader rear: the text can be read two ways. It is left
    out of the side comparison, so a front drawing and estimate raise no fraud signal, and a person reads it.
    """
    story = "En reculant, l'avant de la voiture a touché un poteau."
    records = zones(story, "carrosserie avant", "avant droit") + [read_side(story, front_rear="rear")]
    consistency = audit_consistency(records)
    assert consistency.status == "ambiguous" and consistency.evidence_ids == ["ev-form-description-side"]
    assert consistency.issues == [
        "description_unclear: the description's words put the damage on the front of the car, the side reader on the "
        "rear: 'En reculant, l'avant de la voiture a touché un poteau.' (ev-form-description-side)"]
    assert assess_fraud(records).signals == []


def test_readers_that_agree_or_a_reader_with_no_side_are_not_ambiguous():
    """'Turned right' is not a side of the car: the reader's 'none' does not oppose the words' 'right'. The regex
    standing in for a failed model cannot disagree with itself.
    """
    story = "I turned right and scraped the rear bumper on a post."
    agree = zones(story, "carrosserie arrière", "arrière") + [read_side(story, front_rear="rear")]
    assert audit_consistency(agree).status == "consistent"
    fallback = zones(story, "carrosserie arrière", "arrière") + [
        ev("ev-form-description-side", text=story, reader="regex (the model failed)", front_rear="rear",
           left_right="right")]
    assert audit_consistency(fallback).status == "consistent"


def test_a_contradiction_wins_over_an_unclear_description():
    """Another source's contradiction still makes the claim inconsistent (fraud review); the unclear reading is
    listed with it.
    """
    story = "En reculant, l'avant de la voiture a touché un poteau."
    records = zones(story, "carrosserie avant", "avant droit") + [
        read_side(story, front_rear="rear"),
        ev("ev-pdf-constat-date", "pdf", 0.95, incident_date="2026-11-10", document_type="constat")]
    consistency = audit_consistency(records)
    assert consistency.status == "inconsistent"
    assert [i.split(":")[0] for i in consistency.issues] == ["incident_date_mismatch", "description_unclear"]


def test_a_side_only_the_reader_finds_can_contradict_the_documents():
    """'Hit from behind' gives no side to the regex; the reader's 'rear' contradicts a front right estimate."""
    story = "I was hit from behind at a red light."
    records = zones(story, "carrosserie arrière", "avant droit") + [read_side(story, front_rear="rear")]
    fraud = assess_fraud(records)
    assert names(fraud) == ["damage_story_mismatch"]
    assert set(fraud.evidence_ids) == {"ev-form-description-side", "ev-pdf-estimate-zone"}
    assert "ev-form-description-side" in audit_consistency(records).evidence_ids
