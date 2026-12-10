import copy
import json
from pathlib import Path

import pytest

from vericlaim.config import DATA_DIR
from vericlaim.intake import (
    ClaimFileError,
    PolicyFileError,
    check_attachment,
    intake_claim,
    intake_file,
    load_claim_file,
    load_policies,
)
from vericlaim.models import (
    Attachment,
    AttachmentKind,
    AttachmentStatus,
    Claim,
    ErrorState,
    IntakeResult,
    IntakeStatus,
    IssueCode,
    RequiredItem,
)

SYNTHETIC_CLAIMS = DATA_DIR / "synthetic-dataset" / "claims.json"
SAMPLE_CLAIM = DATA_DIR / "sample-claim" / "claim.json"

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><title>damage</title></svg>'
TXT = b"Montant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n"


@pytest.fixture(scope="module")
def policies():
    return load_policies()


@pytest.fixture(scope="module")
def synthetic(policies):
    return {r.claim_id: r for r in intake_file(SYNTHETIC_CLAIMS, policies=policies)}


def collision_claim(attachments):
    return {
        "claim_id": "CLM-TEST-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
        "estimated_amount_eur": 1850,
        "attachments": attachments,
        "reported_by": "policyholder",
    }


@pytest.fixture
def claim_dir(tmp_path):
    """A temporary claim folder with one valid photo and one valid estimate."""
    (tmp_path / "photo.svg").write_bytes(SVG)
    (tmp_path / "estimate.txt").write_bytes(TXT)
    return tmp_path


def run(raw, base_dir, policies, **kwargs):
    return intake_claim(raw, policies=policies, base_dir=base_dir, allowed_root=base_dir, **kwargs)


# --- Normalisation on the real repository files -------------------------------


def test_synthetic_cases_match_documented_intake_outcomes(synthetic):
    assert {cid: r.status for cid, r in synthetic.items()} == {
        "CLM-SYN-001": IntakeStatus.VALID,
        "CLM-SYN-002": IntakeStatus.VALID_WITH_GAPS,  # no repair estimate: continue, do not reject
        "CLM-SYN-003": IntakeStatus.VALID,
        "CLM-SYN-004": IntakeStatus.VALID,
    }
    assert synthetic["CLM-SYN-002"].missing == [RequiredItem.REPAIR_ESTIMATE]
    assert synthetic["CLM-SYN-002"].error_states == []
    assert synthetic["CLM-SYN-002"].can_proceed


def test_synthetic_claims_normalised_and_preserved(synthetic):
    raws = json.loads(SYNTHETIC_CLAIMS.read_text(encoding="utf-8"))
    for i, raw in enumerate(raws):
        result = synthetic[raw["claim_id"]]
        assert isinstance(result.claim, Claim)
        assert result.claim.claim_id == raw["claim_id"]
        assert [a.path for a in result.attachments] == raw["attachments"]
        assert result.raw == raw  # original input kept untouched
        assert result.source_ref == f"data/synthetic-dataset/claims.json#/{i}"
        assert result.policy.policy_id == raw["policy_id"]
        for check in result.attachments:  # "../sample-claim/..." resolves inside data/
            assert check.resolved_path.is_relative_to(DATA_DIR)
            assert check.resolved_path.is_file()


def test_attachment_kinds_classified(synthetic):
    kinds = [(Path(a.path).name, a.kind) for a in synthetic["CLM-SYN-001"].attachments]
    assert kinds == [("damage-left-side.svg", AttachmentKind.IMAGE), ("repair-estimate.txt", AttachmentKind.DOCUMENT)]
    assert synthetic["CLM-SYN-001"].usable_attachments(AttachmentKind.DOCUMENT)[0].path.endswith("repair-estimate.txt")


def test_sample_claim_normalised_to_same_model(policies):
    [result] = intake_file(SAMPLE_CLAIM, policies=policies)
    assert result.status == IntakeStatus.VALID
    assert isinstance(result.claim, Claim)
    assert result.claim_id == "CLM-DEMO-001"
    assert result.claim.policy.deductible_eur == 300
    assert [(a.path, a.declared_type, a.kind) for a in result.attachments] == [
        ("damage-left-side.svg", "image", AttachmentKind.IMAGE),
        ("damage-front-bumper.svg", "image", AttachmentKind.IMAGE),
        ("damage-rear-view.svg", "image", AttachmentKind.IMAGE),
        ("repair-estimate.txt", "pdf", AttachmentKind.DOCUMENT),  # declared type kept; kind from extension
    ]
    codes = {w.code for w in result.warnings}
    assert codes == {IssueCode.POLICY_NOT_IN_REGISTRY, IssueCode.INCIDENT_TYPE_MISSING}
    assert result.policy is None


def test_loader_handles_object_and_list_layouts():
    assert len(load_claim_file(SAMPLE_CLAIM)) == 1
    raws = load_claim_file(SYNTHETIC_CLAIMS)
    assert [r.source_ref for r in raws][-1] == "data/synthetic-dataset/claims.json#/3"
    assert raws[0].base_dir == SYNTHETIC_CLAIMS.parent


@pytest.mark.parametrize("content", ["{not json", "42", "[]", "\xff\xfe"], ids=["syntax", "scalar", "empty", "encoding"])
def test_malformed_claim_file_reported_not_raised(tmp_path, policies, content):
    path = tmp_path / "claims.json"
    path.write_bytes(content.encode("latin-1"))
    with pytest.raises(ClaimFileError):
        load_claim_file(path)
    [result] = intake_file(path, policies=policies, allowed_root=tmp_path)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert result.errors[0].code == IssueCode.MALFORMED_FILE
    assert result.error_states == [ErrorState.INVALID_INPUT]


def test_missing_claim_file_reported(tmp_path, policies):
    [result] = intake_file(tmp_path / "nope.json", policies=policies)
    assert result.status == IntakeStatus.INVALID_INPUT


def test_non_object_claim_in_list(tmp_path, policies, claim_dir):
    path = claim_dir / "claims.json"
    path.write_text(json.dumps([collision_claim(["photo.svg", "estimate.txt"]), "oops"]))
    ok, bad = intake_file(path, policies=policies, allowed_root=claim_dir)
    assert ok.status == IntakeStatus.VALID
    assert bad.status == IntakeStatus.INVALID_INPUT and bad.errors[0].code == IssueCode.INVALID_STRUCTURE


# --- Field validation ---------------------------------------------------------


def test_valid_claim(claim_dir, policies):
    result = run(collision_claim(["photo.svg", "estimate.txt"]), claim_dir, policies)
    assert result.status == IntakeStatus.VALID
    assert result.errors == result.warnings == result.missing == []
    assert result.error_states == []


@pytest.mark.parametrize(
    "mutate, location",
    [
        (lambda c: c.pop("claim_id"), "claim_id"),
        (lambda c: c.pop("policy_id"), "policy_id"),
        (lambda c: c["incident"].pop("date"), "incident.date"),
        (lambda c: c["incident"].pop("description"), "incident.description"),
        (lambda c: c.pop("estimated_amount_eur"), "estimated_amount_eur"),
        (lambda c: c.update(claim_id="   "), "claim_id"),
        (lambda c: c.update(domain="home"), "domain"),
    ],
)
def test_missing_or_blank_required_field(claim_dir, policies, mutate, location):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    mutate(raw)
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert any(e.location == location for e in result.errors), result.errors


@pytest.mark.parametrize("value", ["17/11/2026", "2026-02-30", "", 20261117.5, None])
def test_invalid_incident_date(claim_dir, policies, value):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    raw["incident"]["date"] = value
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert result.errors[0].location == "incident.date"


@pytest.mark.parametrize("value", [0, -10, "1850", True, None, "abc"])
def test_invalid_amount(claim_dir, policies, value):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    raw["estimated_amount_eur"] = value
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert result.errors[0].location == "estimated_amount_eur"
    assert result.claim_id == "CLM-TEST-001"  # id still reported for traceability


def test_unknown_policy_is_invalid(claim_dir, policies):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    raw["policy_id"] = "POL-DOES-NOT-EXIST"
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert result.errors[0].code == IssueCode.UNKNOWN_POLICY
    assert result.claim is not None  # normalised claim kept for display


def test_embedded_policy_deductible_mismatch_warns(claim_dir, policies):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    raw["policy"] = {"policy_id": "POL-SYN-AUTO-001", "deductible_eur": 999}
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.VALID
    assert [w.code for w in result.warnings] == [IssueCode.POLICY_MISMATCH]


def test_policy_file_errors(tmp_path):
    good = json.loads((DATA_DIR / "synthetic-dataset" / "policies.json").read_text(encoding="utf-8"))
    cases = {
        "bad-dates": [{**good[0], "effective_from": "2026-12-31", "effective_to": "2026-01-01"}],
        "bad-date": [{**good[0], "effective_from": "2026-13-01"}],
        "string-deductible": [{**good[0], "deductible_eur": "300"}],
        "duplicate": [good[0], good[0]],
        "not-a-list": good[0],
    }
    for name, data in cases.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(data))
        with pytest.raises(PolicyFileError):
            load_policies(path)


# --- Attachments and evidence gaps ---------------------------------------------


def test_missing_estimate_is_a_gap_not_an_error(claim_dir, policies):
    result = run(collision_claim(["photo.svg"]), claim_dir, policies)
    assert result.status == IntakeStatus.VALID_WITH_GAPS
    assert result.missing == [RequiredItem.REPAIR_ESTIMATE]
    assert result.errors == []
    assert [w.code for w in result.warnings] == [IssueCode.MISSING_EVIDENCE]


def test_no_attachments_at_all(claim_dir, policies):
    result = run(collision_claim([]), claim_dir, policies)
    assert result.status == IntakeStatus.VALID_WITH_GAPS
    assert result.missing == [RequiredItem.DAMAGE_PHOTO, RequiredItem.REPAIR_ESTIMATE]


def test_blank_description_is_a_gap(claim_dir, policies):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    raw["incident"]["description"] = "   "
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.VALID_WITH_GAPS
    assert result.missing == [RequiredItem.DESCRIPTION]


def test_referenced_file_absent_is_reported_as_gap(claim_dir, policies):
    result = run(collision_claim(["photo.svg", "deleted-estimate.pdf"]), claim_dir, policies)
    assert result.status == IntakeStatus.VALID_WITH_GAPS
    assert result.attachments[1].status == AttachmentStatus.MISSING
    assert result.missing == [RequiredItem.REPAIR_ESTIMATE]
    assert {w.code for w in result.warnings} == {IssueCode.ATTACHMENT_MISSING, IssueCode.MISSING_EVIDENCE}


def test_non_collision_has_no_photo_requirement(claim_dir, policies):
    raw = collision_claim(["estimate.txt"])
    raw["incident"]["type"] = "mechanical_failure"
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.VALID
    assert [w.code for w in result.warnings] == [IssueCode.NO_EVIDENCE_RULES]


def test_untyped_incident_uses_collision_requirements(claim_dir, policies):
    raw = collision_claim(["estimate.txt"])
    del raw["incident"]["type"]
    result = run(raw, claim_dir, policies)
    assert result.status == IntakeStatus.VALID_WITH_GAPS
    assert result.missing == [RequiredItem.DAMAGE_PHOTO]


@pytest.mark.parametrize("name", ["estimate.docx", "photo.gif", "noextension"])
def test_unsupported_extension_is_invalid(claim_dir, policies, name):
    (claim_dir / name).write_bytes(b"data")
    result = run(collision_claim(["photo.svg", "estimate.txt", name]), claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert result.attachments[2].status == AttachmentStatus.UNSUPPORTED_TYPE
    assert result.errors[0].code == IssueCode.UNSUPPORTED_TYPE and result.errors[0].location == name


@pytest.mark.parametrize(
    "name, content",
    [("photo.png", PNG), ("photo.jpg", JPG), ("photo.jpeg", JPG), ("estimate.pdf", PDF)],
)
def test_every_supported_extension_accepted(claim_dir, policies, name, content):
    (claim_dir / name).write_bytes(content)
    result = run(collision_claim(["photo.svg", "estimate.txt", name]), claim_dir, policies)
    assert result.status == IntakeStatus.VALID
    assert result.attachments[2].size_bytes == len(content)


def test_uppercase_extension_accepted(claim_dir, policies):
    (claim_dir / "PHOTO.PNG").write_bytes(PNG)
    assert run(collision_claim(["PHOTO.PNG", "estimate.txt"]), claim_dir, policies).status == IntakeStatus.VALID


def test_empty_file_is_low_quality(claim_dir, policies):
    (claim_dir / "empty.txt").write_bytes(b"")
    result = run(collision_claim(["photo.svg", "empty.txt"]), claim_dir, policies)
    assert result.status == IntakeStatus.LOW_QUALITY
    assert result.error_states == [ErrorState.LOW_QUALITY]
    assert result.can_proceed
    assert result.missing == [RequiredItem.REPAIR_ESTIMATE]  # an unusable estimate does not count
    assert result.usable_attachments() == [result.attachments[0]]


@pytest.mark.parametrize("name, content", [("fake.pdf", TXT), ("fake.png", SVG), ("fake.jpg", PDF), ("fake.svg", PNG),
                                           ("binary.txt", b"abc\x00def")])
def test_content_not_matching_extension_is_low_quality(claim_dir, policies, name, content):
    (claim_dir / name).write_bytes(content)
    result = run(collision_claim(["photo.svg", "estimate.txt", name]), claim_dir, policies)
    assert result.status == IntakeStatus.LOW_QUALITY
    assert result.attachments[2].status == AttachmentStatus.CONTENT_MISMATCH


def test_directory_in_place_of_file_is_unreadable(claim_dir, policies):
    (claim_dir / "folder.pdf").mkdir()
    result = run(collision_claim(["photo.svg", "folder.pdf"]), claim_dir, policies)
    assert result.status == IntakeStatus.LOW_QUALITY
    assert result.attachments[1].status == AttachmentStatus.UNREADABLE


def test_permission_error_is_unreadable_not_a_crash(claim_dir, monkeypatch):
    def deny(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "open", deny)
    check = check_attachment(Attachment(path="estimate.txt"), base_dir=claim_dir, allowed_root=claim_dir)
    assert check.status == AttachmentStatus.UNREADABLE
    assert "Permission denied" in check.message


@pytest.mark.parametrize(
    "ref",
    ["../outside.txt", "sub/../../outside.txt", "https://example.com/estimate.pdf", "file://estimate.txt", "bad\x00.txt"],
)
def test_unsafe_reference_is_rejected(claim_dir, policies, ref):
    (claim_dir.parent / "outside.txt").write_bytes(TXT)
    result = run(collision_claim(["photo.svg", ref]), claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert result.attachments[1].status == AttachmentStatus.UNSAFE_PATH
    assert result.attachments[1].resolved_path is None
    assert result.errors[0].code == IssueCode.UNSAFE_PATH


def test_absolute_path_outside_root_rejected(claim_dir, policies, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere") / "estimate.txt"
    outside.write_bytes(TXT)
    result = run(collision_claim(["photo.svg", str(outside)]), claim_dir, policies)
    assert result.attachments[1].status == AttachmentStatus.UNSAFE_PATH


def test_absolute_path_inside_root_accepted(claim_dir, policies):
    result = run(collision_claim(["photo.svg", str(claim_dir / "estimate.txt")]), claim_dir, policies)
    assert result.status == IntakeStatus.VALID


def test_resolution_independent_of_working_directory(policies, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    results = intake_file(SYNTHETIC_CLAIMS, policies=policies)
    assert [r.status for r in results][0] == IntakeStatus.VALID


def test_invalid_input_outranks_other_problems(claim_dir, policies):
    (claim_dir / "empty.txt").write_bytes(b"")
    result = run(collision_claim(["empty.txt", "../escape.svg"]), claim_dir, policies)
    assert result.status == IntakeStatus.INVALID_INPUT
    assert [a.status for a in result.attachments] == [AttachmentStatus.EMPTY, AttachmentStatus.UNSAFE_PATH]
    assert result.missing == [RequiredItem.DAMAGE_PHOTO, RequiredItem.REPAIR_ESTIMATE]


def test_input_dict_not_mutated(claim_dir, policies):
    raw = collision_claim(["photo.svg", "estimate.txt"])
    snapshot = copy.deepcopy(raw)
    run(raw, claim_dir, policies)
    assert raw == snapshot


# --- Contract ------------------------------------------------------------------


def test_result_is_serialisable_and_round_trips(synthetic):
    result = synthetic["CLM-SYN-002"]
    restored = IntakeResult.model_validate_json(result.model_dump_json())
    assert restored == result


def test_result_coherence_enforced():
    with pytest.raises(ValueError):
        IntakeResult(claim_id="x", source_ref="x", status=IntakeStatus.INVALID_INPUT)  # no error
    with pytest.raises(ValueError):
        IntakeResult(claim_id="x", source_ref="x", status=IntakeStatus.VALID)  # no claim
