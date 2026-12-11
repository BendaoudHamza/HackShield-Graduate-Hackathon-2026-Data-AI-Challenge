"""Tests for vericlaim.intake (BUILD_GUIDE S3a / S10)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from vericlaim.intake import load_policies, load_raw_claims, validate_claim
from vericlaim.schemas import Claim, ErrorState, IntakeError

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT / "data" / "sample-claim"
SYNTH_DIR = ROOT / "data" / "synthetic-dataset"

pytestmark = pytest.mark.skipif(not SYNTH_DIR.exists(), reason="organizer data not present")


@pytest.fixture(scope="module")
def policies() -> dict[str, dict]:
    return load_policies(SYNTH_DIR / "policies.json")


@pytest.fixture(scope="module")
def synthetic_claims(policies) -> dict[str, Claim]:
    raws = load_raw_claims(SYNTH_DIR / "claims.json")
    return {c.claim_id: c for c in (validate_claim(r, SYNTH_DIR, policies) for r in raws)}


def good_raw(**overrides) -> dict:
    raw = {
        "claim_id": "CLM-T-1",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "d"},
        "estimated_amount_eur": 1850,
        "attachments": [],
    }
    raw.update(overrides)
    return raw


def problems_of(raw: dict, policies=None, base_dir: Path = SYNTH_DIR) -> list[str]:
    with pytest.raises(IntakeError) as info:
        validate_claim(raw, base_dir, policies)
    assert info.value.state is ErrorState.invalid_input
    assert info.value.problems
    return info.value.problems


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def test_load_single_object_format() -> None:
    raws = load_raw_claims(SAMPLE_DIR / "claim.json")
    assert [r["claim_id"] for r in raws] == ["CLM-DEMO-001"]


def test_load_list_format() -> None:
    raws = load_raw_claims(SYNTH_DIR / "claims.json")
    assert [r["claim_id"] for r in raws] == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


def test_load_policies_keyed_by_id(policies) -> None:
    assert set(policies) == {f"POL-SYN-AUTO-00{i}" for i in range(1, 5)}
    assert policies["POL-SYN-AUTO-003"]["deductible_eur"] == 750


@pytest.mark.parametrize(
    "content",
    [b"{not json", b"", b"42", b'"text"', b"[]", b"[1, 2]", b'[{"a": 1}, "x"]', b"[NaN]", b"\xff\xfe\x00bad"],
)
def test_unreadable_or_invalid_claims_file_raises_intake_error(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "claims.json"
    path.write_bytes(content)
    with pytest.raises(IntakeError):
        load_raw_claims(path)


def test_missing_claims_file_and_directory_raise_intake_error(tmp_path: Path) -> None:
    with pytest.raises(IntakeError):
        load_raw_claims(tmp_path / "nope.json")
    with pytest.raises(IntakeError):
        load_raw_claims(tmp_path)


def test_bad_policies_files_raise_intake_error(tmp_path: Path) -> None:
    cases = {
        "bad.json": "{oops",
        "scalar.json": "3",
        "noid.json": '[{"product": "x"}]',
        "dup.json": '[{"policy_id": "A"}, {"policy_id": "A"}]',
        "notobj.json": "[1]",
    }
    for name, text in cases.items():
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        with pytest.raises(IntakeError):
            load_policies(path)


# --------------------------------------------------------------------------- #
# Both formats normalize into one Claim
# --------------------------------------------------------------------------- #


def test_sample_format_is_normalized(policies) -> None:
    raw = load_raw_claims(SAMPLE_DIR / "claim.json")[0]
    claim = validate_claim(raw, SAMPLE_DIR, policies)
    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.policy_id == "POL-SYN-001"  # not in policies.json: embedded block is used
    assert claim.declared_amount_eur == 1850
    assert claim.incident.date.isoformat() == "2026-11-17"
    assert claim.incident.type == "collision"  # inferred from the coverage
    assert claim.policy is not None
    assert claim.policy.coverage == ["collision_damage"]
    assert claim.policy.deductible_eur == 300
    assert claim.declared_at is not None
    assert [(a.type, a.name, a.exists) for a in claim.attachments] == [
        ("image", "damage-left-side.svg", True),
        ("image", "damage-front-bumper.svg", True),
        ("image", "damage-rear-view.svg", True),
        ("document", "repair-estimate.txt", True),
    ]


def test_sample_format_without_registry() -> None:
    raw = load_raw_claims(SAMPLE_DIR / "claim.json")[0]
    claim = validate_claim(raw, SAMPLE_DIR)
    assert claim.policy is not None and claim.policy.deductible_eur == 300


def test_synthetic_format_is_normalized(synthetic_claims) -> None:
    c1 = synthetic_claims["CLM-SYN-001"]
    assert (c1.declared_amount_eur, c1.incident.type, c1.policy_id) == (1850, "collision", "POL-SYN-AUTO-001")
    assert c1.policy is not None
    assert (c1.policy.deductible_eur, c1.policy.coverage) == (300, ["collision_damage", "theft", "glass"])
    assert str(c1.policy.effective_from) == "2026-01-01"
    assert [(a.type, a.exists) for a in c1.attachments] == [("image", True), ("document", True)]
    # relative path as declared, resolved against the claims file folder
    assert c1.attachments[0].path == "../sample-claim/damage-left-side.svg"

    c3 = synthetic_claims["CLM-SYN-003"]
    assert c3.declared_amount_eur == 9800
    assert c3.policy is not None and str(c3.policy.effective_from) == "2026-06-01"

    c4 = synthetic_claims["CLM-SYN-004"]
    assert c4.incident.type == "mechanical_failure"
    assert c4.policy is not None and c4.policy.coverage == ["third_party_liability"]
    assert c4.policy.deductible_eur == 0


def test_claim_without_registry_has_no_policy_details() -> None:
    claim = validate_claim(good_raw(), SYNTH_DIR)
    assert claim.policy is None and claim.policy_id == "POL-SYN-AUTO-001"


def test_registry_entry_is_authoritative_over_embedded_block(policies) -> None:
    raw = good_raw(policy={"policy_id": "POL-SYN-AUTO-001", "deductible_eur": 1, "coverage": "vol"})
    claim = validate_claim(raw, SYNTH_DIR, policies)
    assert claim.policy is not None and claim.policy.deductible_eur == 300


def test_incident_type_not_inferred_when_coverage_has_no_collision(policies) -> None:
    raw = good_raw(policy_id="POL-SYN-AUTO-004")
    del raw["incident"]["type"]
    assert validate_claim(raw, SYNTH_DIR, policies).incident.type is None


def test_description_is_optional() -> None:
    raw = good_raw()
    del raw["incident"]["description"]
    assert validate_claim(raw, SYNTH_DIR).incident.description == ""


# --------------------------------------------------------------------------- #
# CLM-SYN-002: missing evidence is not invalid input
# --------------------------------------------------------------------------- #


def test_syn_002_without_estimate_does_not_raise(synthetic_claims) -> None:
    claim = synthetic_claims["CLM-SYN-002"]
    assert [a.type for a in claim.attachments] == ["image"]
    assert not any(a.type == "document" for a in claim.attachments)


def test_declared_attachment_with_missing_file_is_recorded_not_raised(policies, tmp_path: Path) -> None:
    raw = good_raw(attachments=["estimate.pdf", {"type": "image", "path": "photos/front.jpg"}])
    claim = validate_claim(raw, tmp_path, policies)
    assert [(a.type, a.path, a.exists) for a in claim.attachments] == [
        ("document", "estimate.pdf", False),
        ("image", "photos/front.jpg", False),
    ]


def test_exists_flag_follows_the_file_system(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    (tmp_path / "folder.txt").mkdir()  # a directory is not a file
    claim = validate_claim(good_raw(attachments=["a.txt", "b.txt", "folder.txt"]), tmp_path)
    assert [a.exists for a in claim.attachments] == [True, False, False]


# --------------------------------------------------------------------------- #
# Attachments
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("a.svg", "image"),
        ("a.png", "image"),
        ("a.jpg", "image"),
        ("a.jpeg", "image"),
        ("A.JPG", "image"),
        ("a.txt", "document"),
        ("a.pdf", "document"),
        ("dir/a.PDF", "document"),
    ],
)
def test_attachment_type_from_extension(path: str, kind: str) -> None:
    claim = validate_claim(good_raw(attachments=[path]), SYNTH_DIR)
    assert claim.attachments[0].type == kind


def test_declared_type_is_ignored() -> None:
    claim = validate_claim(good_raw(attachments=[{"type": "pdf", "path": "repair-estimate.txt"}]), SYNTH_DIR)
    assert claim.attachments[0].type == "document"


@pytest.mark.parametrize("path", ["malware.exe", "script.sh", "noextension", "archive.zip", "photo.gif", "x."])
def test_unsupported_attachment_is_invalid_input(path: str) -> None:
    problems = problems_of(good_raw(attachments=[path]))
    assert any("unsupported file type" in p for p in problems)


def test_exe_in_dict_attachment_is_invalid_input() -> None:
    problems = problems_of(good_raw(attachments=[{"type": "image", "path": "photo.exe"}]))
    assert any("attachments[0]" in p and "unsupported" in p for p in problems)


@pytest.mark.parametrize("path", ["/etc/passwd.txt", "C:\\Users\\me\\a.pdf", "C:/a.pdf", "~/a.txt", "\\\\srv\\a.txt"])
def test_absolute_attachment_paths_rejected(path: str) -> None:
    assert any("relative" in p for p in problems_of(good_raw(attachments=[path])))


@pytest.mark.parametrize("item", [None, 3, "", "  ", {"type": "image"}, {"path": 5}, ["a.txt"], "a\x00.txt"])
def test_malformed_attachment_entries_rejected(item) -> None:
    problems_of(good_raw(attachments=[item]))


def test_attachments_must_be_a_list_and_may_be_absent() -> None:
    problems_of(good_raw(attachments="a.txt"))
    raw = good_raw()
    del raw["attachments"]
    assert validate_claim(raw, SYNTH_DIR).attachments == []
    assert validate_claim(good_raw(attachments=None), SYNTH_DIR).attachments == []


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "bad_date",
    ["17/11/2026", "2026-13-01", "2026-02-30", "2026-1-5", "", "tomorrow", "20261117", "2026-11-17T10:00:00",
     "٢٠٢٦-١١-١٧", 20261117, True, ["2026-11-17"]],
)
def test_bad_incident_date_is_invalid_input(bad_date) -> None:
    raw = good_raw()
    raw["incident"]["date"] = bad_date
    assert any("incident.date" in p for p in problems_of(raw))


def test_missing_incident_date_or_incident_is_invalid_input() -> None:
    raw = good_raw()
    del raw["incident"]["date"]
    assert any("incident.date: required" in p for p in problems_of(raw))
    raw = good_raw()
    del raw["incident"]
    assert any("incident: required" in p for p in problems_of(raw))
    problems_of(good_raw(incident="2026-11-17"))


def test_bad_declared_at_is_invalid_input() -> None:
    assert any("declared_at" in p for p in problems_of(good_raw(declared_at="yesterday")))


def test_bad_policy_dates_in_registry_are_reported(policies) -> None:
    broken = copy.deepcopy(policies)
    broken["POL-SYN-AUTO-001"]["effective_to"] = "31/12/2026"
    assert any("effective_to" in p for p in problems_of(good_raw(), broken))
    inverted = copy.deepcopy(policies)
    inverted["POL-SYN-AUTO-001"].update(effective_from="2027-01-01", effective_to="2026-01-01")
    assert any("effective_from" in p for p in problems_of(good_raw(), inverted))


# --------------------------------------------------------------------------- #
# Policy
# --------------------------------------------------------------------------- #


def test_unknown_policy_is_invalid_input(policies) -> None:
    problems = problems_of(good_raw(policy_id="POL-DOES-NOT-EXIST"), policies)
    assert any("unknown policy" in p and "POL-DOES-NOT-EXIST" in p for p in problems)


def test_missing_or_malformed_policy_id_is_invalid_input(policies) -> None:
    raw = good_raw()
    del raw["policy_id"]
    assert any("policy_id: required" in p for p in problems_of(raw, policies))
    assert any("policy_id" in p for p in problems_of(good_raw(policy_id=""), policies))
    assert any("policy_id" in p for p in problems_of(good_raw(policy_id=7), policies))
    assert any("policy: must be an object" in p for p in problems_of(good_raw(policy="POL-1"), policies))


def test_conflicting_policy_ids_are_invalid_input(policies) -> None:
    raw = good_raw(policy={"policy_id": "POL-SYN-AUTO-002"})
    assert any("disagree" in p for p in problems_of(raw, policies))


@pytest.mark.parametrize(
    "embedded",
    [{"policy_id": "P", "deductible_eur": -1}, {"policy_id": "P", "deductible_eur": "300"},
     {"policy_id": "P", "coverage": 3}, {"policy_id": "P", "coverage": [1]},
     {"policy_id": "P", "effective_from": "bad"}],
)
def test_malformed_embedded_policy_is_invalid_input(embedded: dict) -> None:
    problems_of(good_raw(policy_id="P", policy=embedded), {})


def test_coverage_labels_are_normalized() -> None:
    raw = good_raw(policy_id="P", policy={"policy_id": "P", "coverage": ["Dommages collision", "Bris de glace", "Vol", "Autre Garantie"]})
    claim = validate_claim(raw, SYNTH_DIR)
    assert claim.policy is not None
    assert claim.policy.coverage == ["collision_damage", "glass", "theft", "autre_garantie"]


# --------------------------------------------------------------------------- #
# Required fields, amount, type, domain
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad", [0, -1, -0.01, "1850", None, True, False, float("nan"), float("inf"), [1850], {}])
def test_amount_must_be_a_positive_number(bad) -> None:
    problems = problems_of(good_raw(estimated_amount_eur=bad))
    assert any("estimated_amount_eur" in p for p in problems)


def test_missing_amount_is_invalid_input() -> None:
    raw = good_raw()
    del raw["estimated_amount_eur"]
    assert any("estimated_amount_eur: required" in p for p in problems_of(raw))


def test_amount_conflict_between_locations_is_invalid_input() -> None:
    raw = good_raw()
    raw["incident"]["estimated_amount_eur"] = 999
    assert any("disagree" in p for p in problems_of(raw))
    raw["incident"]["estimated_amount_eur"] = 1850
    assert validate_claim(raw, SYNTH_DIR).declared_amount_eur == 1850


@pytest.mark.parametrize("bad_id", [None, "", "   ", 3])
def test_claim_id_is_required(bad_id) -> None:
    raw = good_raw()
    raw["claim_id"] = bad_id
    assert any("claim_id" in p for p in problems_of(raw))


def test_unsupported_incident_type_and_domain() -> None:
    raw = good_raw()
    raw["incident"]["type"] = "theft"
    assert any("incident.type" in p for p in problems_of(raw))
    assert any("domain" in p for p in problems_of(good_raw(domain="home")))
    assert validate_claim(good_raw(domain="auto"), SYNTH_DIR).claim_id == "CLM-T-1"


@pytest.mark.parametrize("raw", [None, [], "claim", 3])
def test_raw_claim_must_be_an_object(raw) -> None:
    with pytest.raises(IntakeError):
        validate_claim(raw, SYNTH_DIR)


def test_all_problems_are_reported_together(policies) -> None:
    raw = {
        "claim_id": "",
        "policy_id": "NOPE",
        "incident": {"date": "17/11/2026"},
        "estimated_amount_eur": -5,
        "attachments": ["virus.exe"],
    }
    problems = problems_of(raw, policies)
    for needle in ("claim_id", "incident.date", "estimated_amount_eur", "unknown policy", "unsupported file type"):
        assert any(needle in p for p in problems), needle
    assert len(problems) == 5


def test_validate_claim_does_not_mutate_the_raw_claim(policies) -> None:
    raw = load_raw_claims(SYNTH_DIR / "claims.json")[0]
    before = json.dumps(raw, sort_keys=True)
    validate_claim(raw, SYNTH_DIR, policies)
    assert json.dumps(raw, sort_keys=True) == before