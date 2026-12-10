import copy
import json

import pytest
from pydantic import ValidationError

from hackshield_graduate_hackathon_2026_data_ai_challenge import validation
from hackshield_graduate_hackathon_2026_data_ai_challenge.validation import (
    Attachment,
    Claim,
)

VALID_CLAIM = {
    "claim_id": "CLM-AUTO-1000",
    "domain": "auto",
    "declared_at": "2026-11-18T09:30:00Z",
    "incident": {
        "date": "2026-11-17",
        "location": "Paris, France",
        "description": "Fender bender.",
        "estimated_amount_eur": 1250.50,
    },
    "policy": {
        "policy_id": "POL-XYZ-999",
        "coverage": "Comprehensive",
        "deductible_eur": 200.00,
    },
    "attachments": [{"type": "pdf", "path": "docs/report.pdf"}],
}

LOG_FIELDS = {
    "schema_version",
    "step",
    "validation_id",
    "received_at",
    "claim_id",
    "claim_id_trusted",
    "payload_sha256",
    "verdict",
    "route",
    "terminal",
    "reason_codes",
    "errors",
}


@pytest.fixture(autouse=True)
def log_path(tmp_path, monkeypatch):
    """Redirect logs to a temp folder so tests never touch the real log file."""
    path = tmp_path / "claim_logs.jsonl"
    monkeypatch.setattr(validation, "LOG_PATH", path)
    return path


def read_logs(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# ---------------------------------------------------------------------------
# Model: structural validation only
# ---------------------------------------------------------------------------


def test_pure_model_success():
    assert Claim.model_validate(VALID_CLAIM).claim_id == "CLM-AUTO-1000"


def test_model_allows_empty_attachments():
    """Completeness is a business verdict, not a schema error."""
    payload = copy.deepcopy(VALID_CLAIM)
    payload["attachments"] = []

    assert Claim.model_validate(payload).attachments == []


def test_model_allows_future_incident():
    """Cross-field contradictions are routed by the service, not the model."""
    payload = copy.deepcopy(VALID_CLAIM)
    payload["incident"]["date"] = "2026-11-19"

    assert Claim.model_validate(payload).incident.date.isoformat() == "2026-11-19"


@pytest.mark.parametrize(
    "bad_path",
    ["../../illegal/climb.pdf", "/etc/a.pdf", "C:\\a.pdf", "\\dir\\a.pdf"],
)
def test_attachment_rejects_unsafe_path(bad_path):
    with pytest.raises(ValidationError):
        Attachment(type="pdf", path=bad_path)


def test_attachment_rejects_unsupported_extension():
    with pytest.raises(ValidationError):
        Attachment(type="pdf", path="docs/report.exe")


def test_model_rejects_duplicate_attachments():
    payload = copy.deepcopy(VALID_CLAIM)
    payload["attachments"] = [
        {"type": "pdf", "path": "docs/report.pdf"},
        {"type": "image", "path": "docs/report.pdf"},
    ]

    with pytest.raises(ValidationError):
        Claim.model_validate(payload)


# ---------------------------------------------------------------------------
# Service: verdicts, routes and log content
# ---------------------------------------------------------------------------


def test_service_accepts_and_logs(log_path):
    record = validation.validate_claim_entry(VALID_CLAIM)

    assert (record.verdict, record.route) == ("valid", "continue")
    assert record.terminal is False
    assert record.reason_codes == []
    assert record.claim_id_trusted is True

    [entry] = read_logs(log_path)
    assert set(entry) == LOG_FIELDS
    assert entry["schema_version"] == 1
    assert entry["step"] == "validation"
    assert entry["claim_id"] == "CLM-AUTO-1000"
    assert entry["verdict"] == "valid"
    assert entry["terminal"] is False
    assert entry["errors"] == []


def test_service_marks_empty_attachments_incomplete(log_path):
    payload = copy.deepcopy(VALID_CLAIM)
    payload["attachments"] = []

    record = validation.validate_claim_entry(payload)

    assert (record.verdict, record.route) == ("incomplete", "human_review")
    assert record.terminal is True
    assert record.reason_codes == ["no_attachments"]
    [entry] = read_logs(log_path)
    assert entry["errors"] == [
        {
            "field": "attachments",
            "code": "no_attachments",
            "message": "at least one attachment is required",
        }
    ]


def test_service_marks_future_incident_contradictory(log_path):
    payload = copy.deepcopy(VALID_CLAIM)
    payload["incident"]["date"] = "2026-11-19"

    record = validation.validate_claim_entry(payload)

    assert (record.verdict, record.route) == ("contradictory", "fraud_review")
    assert record.terminal is True
    assert record.reason_codes == ["incident_after_declaration"]
    [entry] = read_logs(log_path)
    assert entry["errors"][0]["field"] == "incident.date"


def test_service_rejects_structural_error(log_path):
    payload = copy.deepcopy(VALID_CLAIM)
    payload["incident"]["estimated_amount_eur"] = -100
    payload["attachments"] = []

    record = validation.validate_claim_entry(payload)

    assert (record.verdict, record.route) == ("invalid_input", "rejected")
    assert record.terminal is True
    [entry] = read_logs(log_path)
    assert {error["field"] for error in entry["errors"]} == {
        "incident.estimated_amount_eur",
    }
    assert entry["errors"][0]["code"] == "greater_than"


def test_service_handles_non_dict_payload(log_path):
    record = validation.validate_claim_entry("not a dict")

    assert (record.verdict, record.route) == ("invalid_input", "rejected")
    assert record.claim_id is None
    assert record.claim_id_trusted is False
    assert record.validation_id
    [entry] = read_logs(log_path)
    assert entry["claim_id"] is None
    assert entry["errors"][0]["field"] == ""
    assert entry["errors"][0]["code"] == "model_type"


def test_service_keeps_untrusted_claim_id(log_path):
    payload = copy.deepcopy(VALID_CLAIM)
    payload["claim_id"] = "BAD-ID"

    record = validation.validate_claim_entry(payload)

    assert (record.verdict, record.route) == ("invalid_input", "rejected")
    assert record.claim_id == "BAD-ID"
    assert record.claim_id_trusted is False
    [entry] = read_logs(log_path)
    assert entry["claim_id"] == "BAD-ID"
    assert entry["claim_id_trusted"] is False


def test_logs_are_appended(log_path):
    validation.validate_claim_entry(VALID_CLAIM)
    validation.validate_claim_entry("not a dict")

    assert [entry["verdict"] for entry in read_logs(log_path)] == [
        "valid",
        "invalid_input",
    ]


def test_same_payload_gets_same_hash_but_new_id(log_path):
    first = validation.validate_claim_entry(VALID_CLAIM)
    second = validation.validate_claim_entry(VALID_CLAIM)

    assert first.validation_id != second.validation_id
    assert first.payload_sha256 == second.payload_sha256


def test_log_never_contains_claim_values(log_path):
    validation.validate_claim_entry(VALID_CLAIM)

    text = log_path.read_text(encoding="utf-8")
    assert "docs/report.pdf" not in text
    assert "Paris" not in text
    assert "Fender bender" not in text
    [entry] = read_logs(log_path)
    assert "raw_payload" not in entry
    assert "claim" not in entry


def test_rejection_messages_do_not_leak_paths(log_path):
    payload = copy.deepcopy(VALID_CLAIM)
    payload["attachments"] = [{"type": "pdf", "path": "../../illegal/climb.pdf"}]

    validation.validate_claim_entry(payload)

    text = log_path.read_text(encoding="utf-8")
    assert "../../illegal/climb.pdf" not in text
    [entry] = read_logs(log_path)
    assert entry["errors"][0]["code"] == "unsafe_attachment_path"


def test_terminals_are_true_except_continue():
    valid = validation.validate_claim_entry(VALID_CLAIM)

    incomplete_payload = copy.deepcopy(VALID_CLAIM)
    incomplete_payload["attachments"] = []

    for payload in (
        incomplete_payload,
        {**copy.deepcopy(VALID_CLAIM), "incident": {
            **VALID_CLAIM["incident"], "date": "2026-11-19"
        }},
        "not a dict",
    ):
        record = validation.validate_claim_entry(payload)
        assert record.terminal is True
        assert record.route != "continue"

    assert valid.terminal is False


# ---------------------------------------------------------------------------
# Unparseable bodies and log helpers
# ---------------------------------------------------------------------------


def test_log_unparseable(log_path):
    record = validation.log_unparseable(b"{not json")

    assert (record.verdict, record.route) == ("invalid_input", "rejected")
    assert record.claim_id is None
    assert record.claim_id_trusted is False
    assert record.reason_codes == ["invalid_json"]
    [entry] = read_logs(log_path)
    assert entry["errors"] == [
        {
            "field": "",
            "code": "invalid_json",
            "message": "request body is not valid JSON",
        }
    ]


def test_log_write_failure_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(validation, "LOG_PATH", tmp_path)

    with pytest.raises(validation.LogWriteError):
        validation.validate_claim_entry(VALID_CLAIM)


def test_iter_log_entries_accepts_legacy_lines(log_path):
    log_path.write_text(
        json.dumps({"claim_id": "CLM-AUTO-1", "state": "valid"}) + "\n",
        encoding="utf-8",
    )

    [entry] = list(validation.iter_log_entries(log_path))
    assert entry["schema_version"] == 0


def test_iter_log_entries_missing_file(tmp_path):
    assert list(validation.iter_log_entries(tmp_path / "missing.jsonl")) == []


# ---------------------------------------------------------------------------
# Project layout
# ---------------------------------------------------------------------------


def test_default_log_location():
    root = validation.PROJECT_ROOT
    assert (root / "pyproject.toml").is_file()
    assert validation.__file__.startswith(str(root / "src"))
