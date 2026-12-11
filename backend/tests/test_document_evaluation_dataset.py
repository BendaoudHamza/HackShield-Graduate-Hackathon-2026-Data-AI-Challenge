import json
from collections import Counter
from pathlib import Path

from pypdf import PdfReader
import pytest

from app.clients.gemini import GeminiAttachment, GeminiClientError
from app.schemas.document import DocumentFields
from scripts.evaluate_document_agent import _CachedGeminiClient, _ambiguity_metrics, _request_fingerprint

DATASET_ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "document_agent" / "v1"


def test_synthetic_evaluation_corpus_has_requested_groups_and_splits() -> None:
    manifest = json.loads((DATASET_ROOT / "manifest.json").read_text(encoding="utf-8"))
    annotations = json.loads((DATASET_ROOT / "annotations.json").read_text(encoding="utf-8"))
    assert all("expected_missing_fields" in row and "expected_operations" in row for row in annotations["annotations"])
    documents = manifest["documents"]
    groups = Counter(
        "ambiguous" if row["document_id"].startswith("eval-ambiguous-")
        else "invalid_or_unrelated" if row["document_id"].startswith(("eval-invalid-", "eval-unrelated-"))
        else row["format"]
        for row in documents
    )
    splits = Counter(row["split"] for row in documents)

    assert manifest["dataset_version"] == annotations["dataset_version"] == "document-eval-v1"
    assert len(documents) == len(annotations["annotations"]) == 30
    for annotation in annotations["annotations"]:
        expected = set(annotation["expected_fields"])
        ambiguous = set(annotation["expected_ambiguities"])
        missing = set(annotation["expected_missing_fields"])
        assert not expected & ambiguous
        assert not expected & missing
        assert not ambiguous & missing
    assert groups == {
        "txt": 10,
        "pdf": 6,
        "scanned_pdf": 3,
        "png": 4,
        "ambiguous": 4,
        "invalid_or_unrelated": 3,
    }
    assert splits == {"development": 6, "heldout": 24}


def test_scanned_pdf_evaluation_fixtures_are_image_only() -> None:
    rows = json.loads((DATASET_ROOT / "manifest.json").read_text(encoding="utf-8"))["documents"]
    scanned_rows = [row for row in rows if row["format"] == "scanned_pdf"]
    assert len(scanned_rows) == 3
    for row in scanned_rows:
        reader = PdfReader(str(DATASET_ROOT / row["path"]))
        assert len(reader.pages) == 1
        assert (reader.pages[0].extract_text() or "").strip() == ""
        assert len(reader.pages[0].images) >= 1


def test_request_fingerprint_covers_model_prompt_schema_and_all_inputs() -> None:
    base = _request_fingerprint(
        "extract",
        DocumentFields,
        {"text_content": ["invoice"], "attachments": [GeminiAttachment(b"pdf", "application/pdf")]},
        "gemini-3.5-flash",
    )
    assert base != _request_fingerprint("other prompt", DocumentFields, {"text_content": ["invoice"], "attachments": [GeminiAttachment(b"pdf", "application/pdf")]}, "gemini-3.5-flash")
    assert base != _request_fingerprint("extract", DocumentFields, {"text_content": ["different"], "attachments": [GeminiAttachment(b"pdf", "application/pdf")]}, "gemini-3.5-flash")
    assert base != _request_fingerprint("extract", DocumentFields, {"text_content": ["invoice"], "attachments": [GeminiAttachment(b"other", "application/pdf")]}, "gemini-3.5-flash")
    assert base != _request_fingerprint("extract", DocumentFields, {"text_content": ["invoice"], "attachments": [GeminiAttachment(b"pdf", "application/pdf")]}, "different-model")


def test_cached_replay_rejects_a_request_that_does_not_match_recorded_fingerprint() -> None:
    client = _CachedGeminiClient()
    kwargs = {"text_content": ["invoice"], "attachments": [GeminiAttachment(b"pdf", "application/pdf")]}
    client.set_cached_result({
        "model": "gemini-3.5-flash",
        "request_fingerprint": _request_fingerprint("extract", DocumentFields, kwargs, "gemini-3.5-flash"),
        "provider_response": {},
        "provider_usage": None,
        "errors": [],
    })

    with pytest.raises(GeminiClientError, match="does not match"):
        client.generate_structured("changed", DocumentFields, **kwargs)
    assert client.replay_count == 0
    assert client.last_replay_status == "not_evaluated_request_mismatch"


def test_cached_replay_accepts_only_exact_fingerprinted_structured_responses() -> None:
    client = _CachedGeminiClient()
    kwargs = {"text_content": ["invoice"], "attachments": [GeminiAttachment(b"pdf", "application/pdf")]}
    client.set_cached_result({
        "model": "gemini-3.5-flash",
        "request_fingerprint": _request_fingerprint("extract", DocumentFields, kwargs, "gemini-3.5-flash"),
        "provider_response": {
            "total_amount": "1850",
            "field_sources": [{"field": "total_amount", "excerpt": "Total: 1850"}],
        },
        "provider_usage": {"input_tokens": 5, "output_tokens": 2, "thinking_tokens": 1},
        "errors": [],
    })

    response, usage = client.generate_structured_with_usage("extract", DocumentFields, **kwargs)
    assert response.total_amount == 1850
    assert usage["input_tokens"] == 5
    assert client.replay_count == 1
    assert client.last_replay_status == "validated_response_replayed"


def test_explicit_ambiguity_detection_is_distinct_from_safe_abstention() -> None:
    metrics = _ambiguity_metrics([
        {"expected_ambiguities": ["total_amount"], "actual_ambiguities": []},
        {"expected_ambiguities": [], "actual_ambiguities": []},
    ])
    assert metrics == {
        "detected_expected_fields": 0,
        "expected_ambiguous_fields": 1,
        "predicted_ambiguous_fields": 0,
        "precision": None,
        "recall": 0.0,
        "f1": None,
    }
