import copy
import json

import pytest

from vericlaim import classification, validation

BASE_CLAIM = {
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
    "classification_id",
    "classified_at",
    "validation_id",
    "claim_id",
    "agents",
}


@pytest.fixture(autouse=True)
def log_paths(tmp_path, monkeypatch):
    """Keep both the validation and classification logs out of the repo."""
    validation_log = tmp_path / "validation.jsonl"
    classification_log = tmp_path / "classification.jsonl"
    monkeypatch.setattr(validation, "LOG_PATH", validation_log)
    monkeypatch.setattr(classification, "LOG_PATH", classification_log)
    return classification_log


def read_logs(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def make_record(attachments):
    payload = copy.deepcopy(BASE_CLAIM)
    payload["attachments"] = attachments
    record = validation.validate_claim_entry(payload)
    assert record.verdict == "valid", record.errors
    assert record.claim is not None
    return record


IMAGE = {"type": "image", "path": "img/damage.png"}
PDF = {"type": "pdf", "path": "docs/report.pdf"}
AUDIO = {"type": "audio", "path": "audio/note.wav"}


def test_image_and_pdf_select_image_and_pdf_agents(log_paths):
    record = make_record([IMAGE, PDF])

    plan = classification.classify_claim(record)

    assert plan.agents == ["form_agent", "image_agent", "pdf_agent"]
    assert plan.validation_id == record.validation_id
    assert plan.claim_id == record.claim_id


def test_pdf_only_selects_pdf_agent():
    plan = classification.classify_claim(make_record([PDF]))

    assert plan.agents == ["form_agent", "pdf_agent"]


def test_audio_only_selects_audio_agent():
    plan = classification.classify_claim(make_record([AUDIO]))

    assert plan.agents == ["form_agent", "audio_agent"]


def test_duplicate_attachment_types_do_not_duplicate_agents():
    second_image = {"type": "image", "path": "img/other.png"}

    plan = classification.classify_claim(make_record([IMAGE, second_image]))

    assert plan.agents == ["form_agent", "image_agent"]


def test_all_modalities_keep_fixed_order():
    plan = classification.classify_claim(make_record([AUDIO, PDF, IMAGE]))

    assert plan.agents == [
        "form_agent",
        "image_agent",
        "pdf_agent",
        "audio_agent",
    ]


def test_rejects_record_not_accepted_by_validation():
    payload = copy.deepcopy(BASE_CLAIM)
    payload["incident"]["estimated_amount_eur"] = -100
    record = validation.validate_claim_entry(payload)

    assert record.verdict == "invalid_input"
    with pytest.raises(classification.ClassificationError):
        classification.classify_claim(record)


def test_rejects_valid_record_without_parsed_claim():
    record = make_record([PDF]).model_copy(update={"claim": None})

    with pytest.raises(classification.ClassificationError):
        classification.classify_claim(record)


def test_log_line_shape_and_correlation(log_paths):
    record = make_record([IMAGE, PDF])

    plan = classification.classify_claim(record)

    [entry] = read_logs(log_paths)
    assert set(entry) == LOG_FIELDS
    assert entry["schema_version"] == 1
    assert entry["step"] == "classification"
    assert entry["classification_id"] == plan.classification_id
    assert entry["validation_id"] == record.validation_id
    assert entry["claim_id"] == "CLM-AUTO-1000"
    assert entry["agents"] == ["form_agent", "image_agent", "pdf_agent"]


def test_log_never_contains_claim_values(log_paths):
    classification.classify_claim(make_record([IMAGE, PDF, AUDIO]))

    text = log_paths.read_text(encoding="utf-8")
    assert "img/damage.png" not in text
    assert "docs/report.pdf" not in text
    assert "audio/note.wav" not in text
    assert "Paris" not in text
    [entry] = read_logs(log_paths)
    assert "raw_payload" not in entry
    assert "claim" not in entry


def test_two_calls_have_unique_ids_and_shared_validation_id(log_paths):
    record = make_record([PDF])

    first = classification.classify_claim(record)
    second = classification.classify_claim(record)

    assert first.classification_id != second.classification_id
    assert first.validation_id == second.validation_id
    assert len(read_logs(log_paths)) == 2


def test_log_write_failure_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(classification, "LOG_PATH", tmp_path)

    with pytest.raises(classification.ClassificationLogWriteError):
        classification.classify_claim(make_record([PDF]))


def test_iter_log_missing_file(tmp_path):
    assert list(classification.iter_classification_log(tmp_path / "missing.jsonl")) == []


def test_iter_log_accepts_unversioned_lines(tmp_path):
    path = tmp_path / "legacy.jsonl"
    path.write_text(
        json.dumps({"claim_id": "CLM-AUTO-1", "agents": []}) + "\n",
        encoding="utf-8",
    )

    [entry] = list(classification.iter_classification_log(path))
    assert entry["schema_version"] == 0
