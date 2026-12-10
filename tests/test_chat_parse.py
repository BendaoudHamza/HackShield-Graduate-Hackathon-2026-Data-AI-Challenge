"""Chat assistant parsers (FR + EN): what is read, and what is refused and asked again."""

from datetime import date

import pytest

from vericlaim.chat import parse
from vericlaim.chat.flow import ChatSession
from vericlaim.chat.texts import CHAT_TEXTS, TYPE_LABELS

TODAY = date(2026, 12, 10)
POLICIES = ["POL-SYN-AUTO-001", "POL-PHO-001"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("14/10/2026", date(2026, 10, 14)),
        ("14-10-2026", date(2026, 10, 14)),
        ("14.10.2026", date(2026, 10, 14)),
        ("2026-10-14", date(2026, 10, 14)),
        ("14 octobre", date(2026, 10, 14)),
        ("le 1er octobre 2026", date(2026, 10, 1)),
        ("October 14", date(2026, 10, 14)),
        ("Oct 14th, 2026", date(2026, 10, 14)),
        ("14 Oct", date(2026, 10, 14)),
        ("hier", date(2026, 12, 9)),
        ("Avant-hier soir", date(2026, 12, 8)),
        ("aujourd'hui", TODAY),
        ("yesterday", date(2026, 12, 9)),
        ("the day before yesterday", date(2026, 12, 8)),
        ("15/12", date(2025, 12, 15)),  # no year and this year's 15/12 is ahead: last year
        ("c'était le 17/11/2026 vers 18h", date(2026, 11, 17)),
    ],
)
def test_dates_are_read(text: str, expected: date) -> None:
    assert parse.parse_date(text, TODAY) == parse.Parsed(expected)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("demain", "date_future"),
        ("tomorrow", "date_future"),
        ("20/12/2026", "date_future"),
        ("14/10/2019", "date_too_old"),
        ("31/02/2026", "date_impossible"),
        ("le 14/10 ou le 15/10", "date_unreadable"),  # two dates: never pick one silently
        ("je ne sais plus", "date_unreadable"),
        ("", "date_unreadable"),
    ],
)
def test_bad_dates_are_refused(text: str, error: str) -> None:
    assert parse.parse_date(text, TODAY).error == error


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 200 €", 1200.0),
        ("1 200 €", 1200.0),
        ("1200 euros", 1200.0),
        ("1,200 EUR", 1200.0),
        ("€1,200.50", 1200.5),
        ("1 200,50 €", 1200.5),
        ("1200", 1200.0),
        ("environ 850 €", 850.0),
        ("le 14/10 pour 1200 €", 1200.0),  # the number next to the currency wins
    ],
)
def test_amounts_are_read(text: str, expected: float) -> None:
    assert parse.parse_amount(text) == parse.Parsed(expected)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("0 €", "amount_not_positive"),
        ("-50 €", "amount_not_positive"),
        ("2 000 000 €", "amount_too_high"),
        ("entre 1000 et 1500", "amount_unreadable"),
        ("1000 € ou 1500 €", "amount_unreadable"),
        ("beaucoup", "amount_unreadable"),
    ],
)
def test_bad_amounts_are_refused(text: str, error: str) -> None:
    assert parse.parse_amount(text).error == error


def test_a_bare_number_needs_the_amount_question() -> None:
    assert parse.parse_amount("1200", require_currency=True).error == "amount_unreadable"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Collision", "collision"),
        ("Bris de glace", "glass"),
        ("Vol", "theft"),
        ("Panne mécanique", "mechanical_failure"),
        ("Broken glass", "glass"),
        ("Theft", "theft"),
        ("Mechanical failure", "mechanical_failure"),
        ("on m'a volé ma voiture", "theft"),
        ("Hit by another car at a traffic light", "collision"),
        ("ma voiture ne démarre plus", "mechanical_failure"),
    ],
)
def test_incident_types_are_read(text: str, expected: str) -> None:
    assert parse.parse_incident_type(text) == parse.Parsed(expected)


@pytest.mark.parametrize("text", ["pare-brise fissuré après un choc", "je sais pas", "le volant tremble"])
def test_unclear_incident_types_are_refused(text: str) -> None:
    assert parse.parse_incident_type(text).error == "type_unknown"


def test_every_quick_reply_label_is_understood() -> None:
    for lang, labels in TYPE_LABELS.items():
        for kind, label in labels.items():
            assert parse.parse_incident_type(label).value == kind, (lang, label)
    for lang in ("fr", "en"):
        t = CHAT_TEXTS[lang]
        assert parse.parse_yes_no(t["qr_yes"]).value is True
        assert parse.parse_yes_no(t["qr_no"]).value is False
        for key in ("qr_dont_know", "qr_no_photo", "qr_photos_done", "qr_no_quote"):
            assert parse.is_skip(t[key]), (lang, key)
        assert parse.parse_date(t["qr_today"], TODAY).value == TODAY
        assert parse.parse_date(t["qr_yesterday"], TODAY).value == date(2026, 12, 9)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pare-chocs arrière", ["rear", "bumper"]),
        ("portière gauche", ["left", "door"]),
        ("front bumper and headlight", ["front", "bumper", "headlight"]),
        ("le rétroviseur et la roue", ["mirror", "wheel"]),
    ],
)
def test_parts_are_read(text: str, expected: list[str]) -> None:
    assert parse.parse_parts(text) == parse.Parsed(expected)


def test_unknown_parts_are_refused() -> None:
    assert parse.parse_parts("un peu partout").error == "parts_unknown"
    assert parse.check_parts(["door", "decision", "door", 3]) == ["door"]


@pytest.mark.parametrize(
    ("text", "expected", "error"),
    [
        ("POL-SYN-AUTO-001", "POL-SYN-AUTO-001", None),
        ("mon contrat : pol-pho-001", "POL-PHO-001", None),
        ("POL-XYZ-999", "POL-XYZ-999", None),  # not in the list: kept, a claims handler checks it
        ("Je ne connais pas mon numéro / autre contrat", parse.UNKNOWN_POLICY, None),
        ("I don't know my number / other policy", parse.UNKNOWN_POLICY, None),
        ("je ne sais pas", parse.UNKNOWN_POLICY, None),
        ("POL-SYN-AUTO-001 ou POL-PHO-001", None, "policy_unknown"),
        ("123", None, "policy_unreadable"),
    ],
)
def test_policy_ids(text: str, expected: str | None, error: str | None) -> None:
    assert parse.parse_policy_id(text, POLICIES) == parse.Parsed(expected, error)


NUMBERS = {"POL-SYN-AUTO-001": 1, "POL-PHO-001": 5, "POL-NOT-OFFERED": 9}


@pytest.mark.parametrize(
    ("text", "expected", "error"),
    [
        ("1", "POL-SYN-AUTO-001", None),
        ("n° 5", "POL-PHO-001", None),
        ("no. 1", "POL-SYN-AUTO-001", None),
        ("contrat 5", "POL-PHO-001", None),
        ("Tous risques · Contrat auto n° 1", "POL-SYN-AUTO-001", None),  # a picked label
        ("Comprehensive · Car policy no. 5", "POL-PHO-001", None),
        ("pol-pho-001", "POL-PHO-001", None),  # the full reference still works
        ("2", None, "policy_unreadable"),  # no such display number
        ("9", None, "policy_unreadable"),  # numbered, but not one of this session's policies
        ("le 1er", None, "policy_unreadable"),
    ],
)
def test_policy_display_numbers(text: str, expected: str | None, error: str | None) -> None:
    assert parse.parse_policy_id(text, POLICIES, NUMBERS) == parse.Parsed(expected, error)


def test_without_display_numbers_a_bare_number_is_not_a_policy() -> None:
    assert parse.parse_policy_id("1", POLICIES).error == "policy_unreadable"


def test_the_chat_offers_and_shows_policies_by_their_name() -> None:
    s = ChatSession(session_id="2" * 32, policies=POLICIES)
    s.policy_labels = {"fr": {"POL-SYN-AUTO-001": "Tous risques · Contrat auto n° 1"}}
    s.policy_numbers = NUMBERS
    s.start("fr")
    assert s.quick_replies()[0] == "Tous risques · Contrat auto n° 1"
    assert s.quick_replies()[1] == "POL-PHO-001"  # no label known: the reference
    s.handle_message("1", "fr")
    assert s.draft["policy_id"] == "POL-SYN-AUTO-001"  # the draft keeps the reference
    out = s.set_field("policy_id", "POL-SYN-AUTO-001", "fr")
    edit = out["transcript"][-2]["text"]
    assert "Contrat auto n° 1" in edit and "POL-" not in edit


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_an_unknown_policy_can_still_be_sent(lang: str) -> None:
    """The picker's last option, and a number that is not in the list: recorded, said in plain words,
    and the conversation moves on (the claim goes to a claims handler, see tests/test_api.py)."""
    s = ChatSession(session_id="0" * 32, policies=POLICIES)
    first = s.start(lang)
    label = CHAT_TEXTS[lang]["qr_policy_unknown"]
    assert first["quick_replies"][-1] == label and first["quick_replies"][:-1] == POLICIES
    out = s.handle_message(label, lang, today=TODAY)
    assert s.draft["policy_id"] == parse.UNKNOWN_POLICY and out["slot"] == "incident_date"
    assert CHAT_TEXTS[lang]["policy_dont_know"] in out["reply"]
    s = ChatSession(session_id="1" * 32, policies=POLICIES)
    s.start(lang)
    out = s.handle_message("POL-XYZ-999", lang, today=TODAY)
    assert s.draft["policy_id"] == "POL-XYZ-999" and out["slot"] == "incident_date"
    assert CHAT_TEXTS[lang]["policy_not_listed"] in out["reply"]


def _session() -> ChatSession:
    s = ChatSession(session_id="0" * 32, policies=POLICIES)
    s.start("fr")
    return s


def test_a_failed_parse_asks_again_with_an_example_and_records_nothing() -> None:
    s = _session()
    s.handle_message("POL-SYN-AUTO-001", "fr", today=TODAY)
    out = s.handle_message("la semaine dernière", "fr", today=TODAY)
    assert out["error"] == "date_unreadable"
    assert out["slot"] == "incident_date"
    assert "14/10/2026" in out["reply"]  # the re-ask carries an example
    assert s.draft["incident_date"] is None
    out = s.handle_message("hier", "fr", today=TODAY)
    assert s.draft["incident_date"] == "2026-12-09"
    assert out["slot"] == "description"


def test_the_description_is_kept_verbatim() -> None:
    s = _session()
    s.handle_message("POL-SYN-AUTO-001", "fr", today=TODAY)
    s.handle_message("hier", "fr", today=TODAY)
    words = "  On m'a heurté à l'arrière, au feu rouge ; le pare-chocs est enfoncé !  "
    s.handle_message(words, "fr", today=TODAY)
    assert s.draft["description"] == words.strip()


def test_a_suggested_type_waits_for_the_clients_yes() -> None:
    s = _session()
    for text in ("POL-SYN-AUTO-001", "hier", "On m'a volé ma voiture devant chez moi."):
        out = s.handle_message(text, "fr", today=TODAY)
    assert s.draft["incident_type"] is None  # suggested, not recorded
    assert out["quick_replies"] == ["Oui", "Non"]
    out = s.handle_message("Non", "fr", today=TODAY)
    assert s.draft["incident_type"] is None
    assert out["quick_replies"][0] == "Vol"  # the four choices, the suggestion first
    s.handle_message("Panne mécanique", "fr", today=TODAY)
    assert s.draft["incident_type"] == "mechanical_failure"


def test_edits_use_the_same_validators() -> None:
    s = _session()
    assert s.set_field("incident_date", "2030-01-01", "fr", today=TODAY)["error"] == "date_future"
    assert s.set_field("declared_amount", -5, "fr", today=TODAY)["error"] == "amount_not_positive"
    assert s.set_field("incident_type", "approve", "fr", today=TODAY)["error"] == "type_unknown"
    assert s.set_field("policy_id", "bonjour", "fr", today=TODAY)["error"] == "policy_unreadable"
    assert s.draft["incident_date"] is None and s.draft["declared_amount"] is None
    s.set_field("incident_type", "mechanical_failure", "fr", today=TODAY)
    s.set_field("declared_amount", "980.5", "fr", today=TODAY)
    s.set_field("damaged_parts", ["engine", "not-a-part"], "fr", today=TODAY)
    assert (s.draft["incident_type"], s.draft["declared_amount"], s.draft["damaged_parts"]) == (
        "mechanical_failure",
        980.5,
        ["engine"],
    )
