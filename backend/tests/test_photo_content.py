"""The upload check looks at what is in a photo, and reads a document before accepting it.

The image models are replaced by fakes here (their real behaviour is tested in the `model` tests); what is checked
is the rule for each slot and the message the customer gets.
"""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw

from conftest import photo
from vericlaim import photo_content
from vericlaim.intake import check_file, guess_doc_kind, read_issuer
from vericlaim.photo_content import Part, judge, sharpness

DOOR = Part("left_front-door", 0.9, (0, 0, 400, 400))
WHEEL = Part("left_front-wheel", 0.8, (0, 300, 200, 500))
BUMPER = Part("front-bumper", 0.7, (100, 400, 700, 600))


class FakeParts:
    def __init__(self, *parts):
        self.found = list(parts)

    def parts(self, image):
        return self.found


class FakeDamage:
    def __init__(self, found=False):
        self.found = found

    def detect(self, image, min_score):
        return ["dent"] if self.found else []


def models(*parts, damage=False):
    return photo_content.Models(parts=FakeParts(*parts), damage=FakeDamage(damage))


def sharp_plate_photo(size=(1200, 900)):
    """A white photo with a sharp black and white plate pattern in the middle."""
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    for x in range(420, 780, 12):
        draw.rectangle([x, 400, x + 5, 470], fill="black")
    return img


@pytest.mark.parametrize(("slot", "found", "damage", "expected"), [
    ("whole_car", (DOOR, WHEEL, BUMPER), False, (True, "car_found")),
    ("whole_car", (DOOR,), False, (False, "no_car")),
    ("whole_car", (), False, (False, "no_car")),  # a screenshot of a web page
    ("damage_closeup", (DOOR,), True, (True, "damage_found")),
    ("damage_closeup", (DOOR,), False, (False, "no_damage")),
    ("damage_closeup", (), False, (False, "no_car")),
    ("number_plate", (DOOR, WHEEL), False, (False, "no_plate")),
])
def test_each_slot_asks_for_its_own_content(slot, found, damage, expected):
    assert judge(slot, Image.new("RGB", (1200, 900)), models(*found, damage=damage)) == expected


def test_a_plate_must_be_big_and_sharp():
    image = sharp_plate_photo()
    big = Part("license-plate", 0.9, (410, 390, 790, 480))
    small = Part("license-plate", 0.9, (410, 390, 460, 410))
    assert judge("number_plate", image, models(big)) == (True, "plate_found")
    assert judge("number_plate", image, models(small)) == (False, "plate_unreadable")
    blurred = Image.new("RGB", (1200, 900), "grey")
    assert judge("number_plate", blurred, models(big)) == (False, "plate_unreadable")
    assert sharpness(image.crop((410, 390, 790, 480))) > sharpness(blurred.crop((410, 390, 790, 480)))


@pytest.fixture()
def content_check(monkeypatch):
    """Turn the content check on, with fake models the test sets."""
    from vericlaim.config import get_settings

    monkeypatch.setattr(get_settings(), "check_photo_content", True)
    holder = {"models": models()}
    photo_content.use_models(lambda: holder["models"])
    yield holder
    photo_content.use_models(None)


def test_a_screenshot_sent_as_the_plate_is_refused_with_a_clear_message(content_check):
    """The audit's case: a web page screenshot passed as 'The number plate - Looks good'."""
    check = check_file("number_plate.png", photo(), slot="number_plate")
    assert (check.quality, check.code) == ("low", "no_plate")
    assert check.note == "We can't see a number plate in this photo. Take it again, facing the plate."


def test_a_real_car_photo_passes(content_check):
    content_check["models"] = models(DOOR, WHEEL, BUMPER)
    check = check_file("IMG_0042.jpg", photo(), slot="whole_car")
    assert (check.quality, check.code) == ("ok", "car_found")


def test_a_broken_model_does_not_block_the_customer(content_check):
    """If the models cannot run, the photo is accepted on its size and light alone."""
    photo_content.use_models(lambda: (_ for _ in ()).throw(RuntimeError("no GPU")))
    check = check_file("whole_car.jpg", photo())
    assert (check.quality, check.code) == ("ok", "looks_good")


def test_a_car_photo_sent_as_the_estimate_is_refused(content_check):
    content_check["models"] = models(DOOR, WHEEL, BUMPER)
    check = check_file("repair_estimate.jpg", photo())
    assert (check.quality, check.code) == ("low", "doc_not_document")


def test_a_photo_of_a_paper_estimate_is_accepted_but_not_read_yet(content_check):
    page = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(page)
    for y in range(100, 1600, 40):
        draw.line([(100, y), (1100, y)], fill="black", width=3)
    buf = io.BytesIO()
    page.save(buf, "JPEG")
    check = check_file("repair_estimate.jpg", buf.getvalue())
    assert (check.quality, check.code, check.doc_kind) == ("ok", "doc_photo_unread", "estimate")
    assert check.amount_eur is None


ESTIMATE = ("GARAGE DU CENTRE SARL\nDEVIS N° 2026-118\nDate : 18/11/2026\nPorte arriere gauche\n"
            "Total TTC : 1 850,00 EUR\n")


def test_a_complete_estimate_gives_its_total_date_and_issuer():
    check = check_file("repair_estimate.txt", ESTIMATE.encode())
    assert (check.quality, check.code, check.doc_kind) == ("ok", "doc_read", "estimate")
    assert (check.amount_eur, str(check.document_date), check.issuer) == (1850.0, "2026-11-18", "GARAGE DU CENTRE SARL")
    assert check.missing_fields == []
    assert check.currency == "EUR"


def test_the_currency_of_the_total_is_given():
    """A Moroccan estimate in dirhams must not be shown, or used, as euros."""
    text = b"GARAGE ATLAS SARL\nDEVIS\nDate : 01/12/2026\nTotal TTC : 5 928,00 MAD\n"
    check = check_file("repair_estimate.txt", text)
    assert (check.amount_eur, check.currency) == (5928.0, "MAD")


def test_an_estimate_without_a_total_is_refused_at_once():
    check = check_file("repair_estimate.txt", b"GARAGE DU CENTRE\nDEVIS\nPorte arriere gauche, a reparer\n")
    assert (check.quality, check.code) == ("low", "doc_no_total")
    assert check.missing_fields == ["total", "date"]


def test_missing_date_or_issuer_is_said_but_accepted():
    check = check_file("repair_estimate.txt", b"DEVIS\nTotal TTC : 900,00 EUR\n")
    assert (check.quality, check.code, check.missing_fields) == ("ok", "doc_fields_missing", ["date", "issuer"])
    assert check.note.endswith("no date, no issuer found")


def test_the_kind_comes_from_the_content_not_the_slot():
    """An invoice is an invoice even if the customer dropped it first (so in the estimate slot)."""
    assert guess_doc_kind("repair_estimate.txt", "FACTURE N° 77\nTotal TTC : 10 EUR") == "invoice"
    letter = check_file("repair_estimate.txt", b"Dear Sir,\nPlease find my holiday plans attached.\n")
    assert (letter.quality, letter.code) == ("low", "doc_wrong_kind")


def test_the_issuer_is_the_company_line_at_the_top():
    assert read_issuer("Carrosserie Atlas - Devis\nDate: 01/01/2026") == "Carrosserie Atlas"
    assert read_issuer("Bonjour\nmerci") is None
