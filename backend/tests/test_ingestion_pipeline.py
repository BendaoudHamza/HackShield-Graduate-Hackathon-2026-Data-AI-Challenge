import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from app.ingestion.loader import load_claim, load_claims
from app.ingestion.models import IngestionResult, PreparedAttachment
from app.ingestion.pipeline import ingest_claim
from app.schemas.claim import Claim

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPOSITORY_ROOT / "data"


def _valid_claim(attachments: list[dict[str, str]] | None = None) -> dict:
    return {
        "claim_id": "CLM-TEST-001",
        "policy_id": "POL-TEST-001",
        "incident": {
            "date": "2026-11-17",
            "description": "Parking impact",
        },
        "estimated_amount_eur": 125.0,
        "attachments": attachments or [],
    }


def _write_text(path: Path, contents: str = "repair estimate") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


def test_ingests_valid_claim_and_preserves_attachment_details(tmp_path: Path) -> None:
    _write_text(tmp_path / "estimate.txt")
    raw = _valid_claim([{"type": "pdf", "path": "estimate.txt"}])
    original = deepcopy(raw)

    result = ingest_claim(raw, tmp_path, tmp_path)

    assert result.status == "success"
    assert isinstance(result, IngestionResult)
    assert isinstance(result.claim, Claim)
    assert result.claim.claim_id == "CLM-TEST-001"
    assert result.errors == []
    assert len(result.attachments) == 1
    prepared = result.attachments[0]
    assert isinstance(prepared, PreparedAttachment)
    assert prepared.source_ref == "estimate.txt"
    assert prepared.declared_type == "pdf"
    assert prepared.resolved_path == (tmp_path / "estimate.txt").resolve()
    assert prepared.classification.file_format == "txt"
    assert prepared.classification.mime_type == "text/plain"
    assert prepared.classification.category == "document"
    assert raw == original


def test_prepared_attachment_preserves_exact_source_fields(tmp_path: Path) -> None:
    _write_text(tmp_path / "estimate.txt")
    result = ingest_claim(
        _valid_claim([{"type": " pdf ", "path": " estimate.txt "}]), tmp_path, tmp_path
    )
    assert result.status == "success"
    assert result.attachments[0].source_ref == " estimate.txt "
    assert result.attachments[0].declared_type == " pdf "


def test_ingests_multiple_attachments_in_input_order(tmp_path: Path) -> None:
    _write_text(tmp_path / "first.txt", "first")
    _write_text(tmp_path / "second.txt", "second")
    result = ingest_claim(
        _valid_claim(
            [
                {"type": "pdf", "path": "second.txt"},
                {"type": "pdf", "path": "first.txt"},
                {"type": "pdf", "path": "second.txt"},
            ]
        ),
        tmp_path,
        tmp_path,
    )
    assert result.status == "success"
    assert [item.source_ref for item in result.attachments] == [
        "second.txt",
        "first.txt",
        "second.txt",
    ]


def test_ingests_claim_without_attachments(tmp_path: Path) -> None:
    result = ingest_claim(_valid_claim(), tmp_path, tmp_path)
    assert result.status == "success"
    assert result.claim is not None
    assert result.attachments == []
    assert result.errors == []


@pytest.mark.parametrize(
    ("raw", "stage", "code"),
    [
        ([], "normalization", "claim_normalization_failed"),
        ({"claim_id": "missing fields"}, "validation", "claim_validation_failed"),
        (
            {**_valid_claim(), "incident": {"date": "not-a-date", "description": "x"}},
            "validation",
            "claim_validation_failed",
        ),
        ({**_valid_claim(), "estimated_amount_eur": -1}, "validation", "claim_validation_failed"),
        ({**_valid_claim(), "domain": "health"}, "validation", "claim_validation_failed"),
        (
            {**_valid_claim(), "policy_id": "POL-A", "policy": {"policy_id": "POL-B"}},
            "normalization",
            "claim_normalization_failed",
        ),
    ],
)
def test_claim_level_failures_prevent_attachment_processing(
    tmp_path: Path, raw: object, stage: str, code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ingestion import pipeline

    def fail_if_resolved(*_args: object, **_kwargs: object) -> Path:
        pytest.fail("attachments must not be processed for an invalid claim")

    monkeypatch.setattr(pipeline, "resolve_attachment", fail_if_resolved)
    result = ingest_claim(raw, tmp_path, tmp_path)  # type: ignore[arg-type]
    assert result.status == "failed"
    assert result.claim is None
    assert result.attachments == []
    assert len(result.errors) == 1
    assert result.errors[0].stage == stage
    assert result.errors[0].code == code
    assert result.errors[0].recoverable is False


def test_missing_attachment_is_partial_and_other_files_are_prepared(tmp_path: Path) -> None:
    _write_text(tmp_path / "available.txt")
    result = ingest_claim(
        _valid_claim(
            [
                {"type": "pdf", "path": "missing.txt"},
                {"type": "pdf", "path": "available.txt"},
            ]
        ),
        tmp_path,
        tmp_path,
    )
    assert result.status == "partial"
    assert [attachment.source_ref for attachment in result.attachments] == ["available.txt"]
    assert [(error.code, error.stage, error.source_ref) for error in result.errors] == [
        ("attachment_not_found", "resolution", "missing.txt")
    ]
    assert result.errors[0].recoverable is True


@pytest.mark.parametrize(
    ("reference", "contents", "declared_type", "expected_code", "expected_stage"),
    [
        ("missing.txt", None, "pdf", "attachment_not_found", "resolution"),
        ("unsupported.webp", "content", "image", "attachment_classification_failed", "classification"),
        ("bad.pdf", "not a pdf", "pdf", "attachment_classification_failed", "classification"),
        ("photo.txt", "not an image", "image", "attachment_modality_mismatch", "modality_validation"),
        ("estimate.txt", "text", "audio", "attachment_modality_mismatch", "modality_validation"),
        ("../outside.txt", "outside", "pdf", "attachment_path_unauthorized", "resolution"),
    ],
)
def test_attachment_failures_are_explicit_and_partial(
    tmp_path: Path,
    reference: str,
    contents: str | None,
    declared_type: str,
    expected_code: str,
    expected_stage: str,
) -> None:
    if contents is not None and not reference.startswith("../"):
        _write_text(tmp_path / reference, contents)
    if reference.startswith("../"):
        _write_text(tmp_path.parent / reference.removeprefix("../"), contents or "outside")
    result = ingest_claim(
        _valid_claim([{"type": declared_type, "path": reference}]), tmp_path, tmp_path
    )
    assert result.status == "partial"
    assert result.claim is not None
    assert result.attachments == []
    assert len(result.errors) == 1
    assert result.errors[0].code == expected_code
    assert result.errors[0].stage == expected_stage
    assert result.errors[0].source_ref == reference


def test_directory_attachment_is_rejected_as_recoverable_failure(tmp_path: Path) -> None:
    (tmp_path / "directory").mkdir()
    result = ingest_claim(
        _valid_claim([{"type": "pdf", "path": "directory"}]), tmp_path, tmp_path
    )
    assert result.status == "partial"
    assert result.errors[0].code == "attachment_resolution_failed"
    assert result.errors[0].stage == "resolution"


def test_absolute_attachment_error_does_not_echo_absolute_path(tmp_path: Path) -> None:
    absolute = str(tmp_path / "secret.txt")
    result = ingest_claim(_valid_claim([{"type": "pdf", "path": absolute}]), tmp_path, tmp_path)
    assert result.status == "partial"
    assert result.errors[0].source_ref is None
    assert absolute not in result.errors[0].message


def test_all_attachment_failures_keep_validated_claim(tmp_path: Path) -> None:
    result = ingest_claim(
        _valid_claim([{"type": "pdf", "path": "missing.txt"}]), tmp_path, tmp_path
    )
    assert result.status == "partial"
    assert result.claim is not None
    assert result.attachments == []


def test_repeated_calls_are_deterministic_and_do_not_modify_files(tmp_path: Path) -> None:
    path = tmp_path / "estimate.txt"
    _write_text(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    raw = _valid_claim([{"type": "pdf", "path": "estimate.txt"}])
    first = ingest_claim(raw, tmp_path, tmp_path)
    second = ingest_claim(raw, tmp_path, tmp_path)
    assert first == second
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_ingests_demonstration_and_synthetic_claim_datasets() -> None:
    demo_path = DATA_ROOT / "sample-claim" / "claim.json"
    synthetic_path = DATA_ROOT / "synthetic-dataset" / "claims.json"
    raw_claims = [load_claim(demo_path), *load_claims(synthetic_path)]
    observed = []
    results = {}
    for raw in raw_claims:
        base_dir = demo_path.parent if raw["claim_id"] == "CLM-DEMO-001" else synthetic_path.parent
        result = ingest_claim(raw, base_dir, DATA_ROOT)
        results[raw["claim_id"]] = result
        observed.append((raw["claim_id"], result.status, len(raw["attachments"]), len(result.attachments), len(result.errors)))
        assert result.status == "success"
        assert result.claim is not None
        assert all(item.resolved_path.is_relative_to(DATA_ROOT.resolve()) for item in result.attachments)
    assert observed == [
        ("CLM-DEMO-001", "success", 4, 4, 0),
        ("CLM-SYN-001", "success", 2, 2, 0),
        ("CLM-SYN-002", "success", 1, 1, 0),
        ("CLM-SYN-003", "success", 2, 2, 0),
        ("CLM-SYN-004", "success", 1, 1, 0),
    ]
    assert sum(row[2] for row in observed) == 10
    assert sum(row[3] for row in observed) == 10
    demo_paths = {item.source_ref: item.resolved_path for item in results["CLM-DEMO-001"].attachments}
    synthetic_paths = {item.source_ref: item.resolved_path for item in results["CLM-SYN-001"].attachments}
    assert demo_paths["damage-left-side.svg"] == synthetic_paths["../sample-claim/damage-left-side.svg"]
    assert demo_paths["repair-estimate.txt"] == synthetic_paths["../sample-claim/repair-estimate.txt"]


def test_actual_dataset_keeps_txt_pdf_compatibility_and_svg_classification() -> None:
    demo_path = DATA_ROOT / "sample-claim" / "claim.json"
    raw = load_claim(demo_path)
    result = ingest_claim(raw, demo_path.parent, DATA_ROOT)
    assert result.status == "success"
    assert result.claim is not None
    assert result.claim.policy == raw["policy"]
    by_ref = {item.source_ref: item for item in result.attachments}
    repair = by_ref["repair-estimate.txt"]
    assert repair.declared_type == "pdf"
    assert (repair.classification.file_format, repair.classification.mime_type, repair.classification.category) == (
        "txt",
        "text/plain",
        "document",
    )
    assert all(item.classification.file_format == "svg" for item in result.attachments if item.source_ref.endswith(".svg"))


def test_error_source_reference_does_not_leak_internal_absolute_paths(tmp_path: Path) -> None:
    outside_root = tmp_path / "trusted"
    outside_root.mkdir()
    outside_file = tmp_path / "private.txt"
    _write_text(outside_file)
    result = ingest_claim(
        _valid_claim([{"type": "pdf", "path": str(outside_file)}]), outside_root, outside_root
    )
    assert result.status == "partial"
    assert result.errors[0].source_ref is None
    assert str(outside_file) not in json.dumps(result.errors[0].__dict__)
