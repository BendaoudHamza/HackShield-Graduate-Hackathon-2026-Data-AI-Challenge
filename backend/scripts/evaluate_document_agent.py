"""Evaluate the document agent against the versioned synthetic corpus.

The default strategy is deterministic and never contacts a provider. Live
Gemini evaluation requires an explicit flag and a request cap.
"""

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import statistics
import sys
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.agents.document_agent import DocumentAgent  # noqa: E402
from app.ingestion.classifier import classify_file  # noqa: E402
from app.ingestion.models import PreparedAttachment  # noqa: E402
from app.schemas.classification import ClassificationResult, SemanticCategory  # noqa: E402

DATASET_ROOT = BACKEND_ROOT / "evaluation" / "document_agent" / "v1"
RESULTS_ROOT = DATASET_ROOT / "results"
SCORED_FIELDS = (
    "document_reference",
    "document_date",
    "total_amount",
    "currency",
    "amount_semantics",
    "supplier",
    "vehicle_information",
)
CRITICAL_FIELDS = ("total_amount", "currency", "document_date", "document_reference")


def evaluate(
    strategy: str,
    split: str,
    *,
    allow_live: bool,
    max_live_requests: int,
    document_ids: set[str] | None = None,
    replay_json: Path | None = None,
) -> dict[str, Any]:
    manifest = json.loads((DATASET_ROOT / "manifest.json").read_text(encoding="utf-8"))
    annotations = json.loads((DATASET_ROOT / "annotations.json").read_text(encoding="utf-8"))
    expected_by_id = {row["document_id"]: row for row in annotations["annotations"]}
    for annotation in annotations["annotations"]:
        expected_fields = set(annotation["expected_fields"])
        expected_ambiguities = set(annotation["expected_ambiguities"])
        expected_missing = set(annotation.get("expected_missing_fields", []))
        if expected_fields & expected_ambiguities or expected_fields & expected_missing or expected_ambiguities & expected_missing:
            raise SystemExit(f"Conflicting ground-truth states for {annotation['document_id']}.")
    cases = [
        row for row in manifest["documents"]
        if (split == "all" or row["split"] == split) and (document_ids is None or row["document_id"] in document_ids)
    ]
    if document_ids and {row["document_id"] for row in cases} != document_ids:
        raise SystemExit("One or more requested document IDs are absent from the chosen evaluation split.")
    dataset_fingerprint = _dataset_fingerprint(cases, expected_by_id, manifest["dataset_version"])
    if strategy not in {"gemini", "hybrid"} and replay_json is not None:
        raise SystemExit("--replay-json is supported only for Gemini or hybrid strategy.")
    replay_rows = None
    if replay_json is not None:
        replay_data = json.loads(replay_json.read_text(encoding="utf-8"))
        if replay_data.get("strategy") != "gemini" or replay_data.get("evaluation_mode") != "live":
            raise SystemExit("Hybrid replay requires results from a live Gemini-only evaluation.")
        source_rows = replay_data.get("documents", [])
        source_ids = {row.get("document_id") for row in source_rows}
        source_cases = [row for row in manifest["documents"] if row["document_id"] in source_ids]
        if replay_data.get("dataset_fingerprint") != _dataset_fingerprint(
            source_cases, expected_by_id, manifest["dataset_version"]
        ):
            raise SystemExit("Replay results do not match their frozen documents and annotations.")
        from app.core.config import get_settings

        if replay_data.get("model") != get_settings().gemini_model:
            raise SystemExit("Replay model differs from the configured Gemini model.")
        replay_rows = {row["document_id"]: row for row in replay_data["documents"]}
        missing_replay = {row["document_id"] for row in cases} - set(replay_rows)
        if missing_replay:
            raise SystemExit(f"Replay results are missing document IDs: {', '.join(sorted(missing_replay))}")
        for case in cases:
            document_id = case["document_id"]
            row = replay_rows[document_id]
            expected = expected_by_id[document_id]
            input_hash = hashlib.sha256((DATASET_ROOT / case["path"]).read_bytes()).hexdigest()
            if row.get("input_sha256") != input_hash:
                raise SystemExit(f"Replay input differs for {document_id}.")
            if row.get("expected_fields") != expected["expected_fields"]:
                raise SystemExit(f"Replay ground truth differs for {document_id}.")
            if set(row.get("expected_ambiguities", [])) != set(expected["expected_ambiguities"]):
                raise SystemExit(f"Replay ambiguity annotations differ for {document_id}.")
            if set(row.get("expected_missing_fields", [])) != set(expected.get("expected_missing_fields", [])):
                raise SystemExit(f"Replay missing-field annotations differ for {document_id}.")
    live_mode = strategy in {"gemini", "hybrid"} and replay_json is None
    if live_mode and not allow_live:
        raise SystemExit("Gemini evaluation requires --allow-live after user approval.")
    if live_mode and max_live_requests <= 0:
        raise SystemExit("Live evaluation requires a positive --max-live-requests cap.")
    if not live_mode and max_live_requests:
        raise SystemExit("--max-live-requests applies only to live strategies.")

    client = _CachedGeminiClient() if replay_rows is not None else None
    recorder = None
    if live_mode:
        from app.clients.gemini import GeminiClient
        from app.core.config import get_settings

        # Evaluation caps generation attempts exactly; never let the client's
        # regular bounded retry policy multiply the approved request budget.
        sdk_client = GeminiClient(
            settings=get_settings().model_copy(
                update={"gemini_timeout_seconds": 30.0, "gemini_max_retries": 0}
            )
        )
        recorder = _RecordingGeminiClient(sdk_client)
        client = recorder
    agent = DocumentAgent(gemini_client=client, strategy=strategy)
    rows: list[dict[str, Any]] = []
    requests_made = 0
    stopped_early = False
    for case in cases:
        document_id = case["document_id"]
        expected = expected_by_id[document_id]
        path = (DATASET_ROOT / case["path"]).resolve()
        category = SemanticCategory(case["category"].upper())
        attachment = PreparedAttachment(
            source_ref=f"synthetic-eval:{document_id}",
            declared_type=case["format"],
            resolved_path=path,
            classification=classify_file(path),
        )
        classification = ClassificationResult(
            source_ref=attachment.source_ref,
            status="success",
            category=category,
            confidence=1.0,
            reason="Synthetic evaluation manifest label.",
        )
        supported_category = category in {SemanticCategory.REPAIR_ESTIMATE, SemanticCategory.INVOICE}
        will_call = (strategy == "gemini" and supported_category) or (
            strategy == "hybrid" and supported_category
        )
        if live_mode and will_call and requests_made >= max_live_requests:
            raise SystemExit(
                f"Live request cap ({max_live_requests}) reached before {document_id}; "
                "reduce split size or raise the cap after approval."
            )
        if replay_rows is not None:
            client.set_cached_result(replay_rows[document_id])
        if recorder is not None:
            recorder.begin_document()
        result = agent.extract(attachment, classification)
        if replay_rows is not None:
            pass
        elif result.model is not None and (result.method == "gemini" or result.gemini_fallback_used):
            requests_made += 1
        actual_fields = result.fields.model_dump(mode="json", exclude_none=True)
        expected_ambiguities = set(expected["expected_ambiguities"])
        expected_missing = set(expected.get("expected_missing_fields", []))
        actual_ambiguities = set(result.ambiguous_fields) | set(result.fields.ambiguities)
        field_checks = {
            name: _equal(actual_fields.get(name), expected["expected_fields"][name], numeric=name == "total_amount")
            if name in expected["expected_fields"]
            else actual_fields.get(name) is None
            for name in SCORED_FIELDS
        }
        false_positives = [
            name
            for name in SCORED_FIELDS
            if actual_fields.get(name) is not None and not field_checks[name]
        ]
        false_negatives = [
            name
            for name, value in expected["expected_fields"].items()
            if not field_checks[name]
        ]
        correct_fields = sorted(
            name
            for name in expected["expected_fields"]
            if field_checks[name]
        )
        safe_abstentions = sorted(
            name for name in expected_ambiguities | expected_missing if actual_fields.get(name) is None
        )
        expected_operations = expected.get("expected_operations", [])
        actual_operations = [operation["description"] for operation in actual_fields.get("operations", [])]
        expected_operation_set = set(expected_operations)
        actual_operation_set = set(actual_operations)
        extraction_latency = result.latency_ms
        replay_not_evaluated = replay_rows is not None and any(
            error.stage == "gemini" and error.code in {"replay_mismatch", "replay_unavailable"}
            for error in result.errors
        )
        replay_status = None
        if replay_rows is not None:
            replay_status = client.last_replay_status
            if replay_status is None:
                replay_status = "not_needed_deterministic" if result.method == "deterministic" else "not_needed_fallback_guard"
        rows.append(
            {
                "evaluation_status": "not_evaluated" if replay_not_evaluated else "evaluated",
                "replay_status": replay_status,
                "document_id": document_id,
                "split": case["split"],
                "category": case["category"],
                "format": case["format"],
                "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "expected_fields": expected["expected_fields"],
                "extracted_fields": actual_fields,
                "expected_operations": expected_operations,
                "extracted_operations": actual_operations,
                "operation_matches": sorted(expected_operation_set & actual_operation_set),
                "unsupported_operations": sorted(actual_operation_set - expected_operation_set),
                "missing_operations": sorted(expected_operation_set - actual_operation_set),
                "operations_match": expected_operation_set == actual_operation_set,
                "field_checks": field_checks,
                "correct_fields": correct_fields,
                "incorrect_fields": sorted(set(false_positives + false_negatives)),
                "false_positive_fields": false_positives,
                "false_negative_fields": false_negatives,
                "unsupported_fields": false_positives,
                "safe_abstentions": safe_abstentions,
                "expected_missing_fields": sorted(expected_missing),
                "expected_ambiguities": sorted(expected_ambiguities),
                "actual_ambiguities": sorted(actual_ambiguities),
                "ambiguities_match": expected_ambiguities == actual_ambiguities,
                "expected_status": expected["expected_status"],
                "actual_status": result.status,
                "status_match": result.status == expected["expected_status"],
                "method": result.method,
                "model": result.model,
                "gemini_fallback_used": result.gemini_fallback_used,
                "latency_ms": round(extraction_latency, 3),
                "provider_response_latency_ms": round(result.timings_ms["gemini_request"], 3) if live_mode and "gemini_request" in result.timings_ms else None,
                "gemini_stage_latency_ms": round(result.timings_ms.get("gemini_request", 0), 3),
                "stage_latencies_ms": {key: round(value, 3) for key, value in result.timings_ms.items()},
                "provider_usage": result.provider_usage.model_dump(mode="json") if result.provider_usage else None,
                "provider_response": recorder.response if recorder is not None else None,
                "request_fingerprint": (
                    recorder.request_fingerprint if recorder is not None
                    else replay_rows[document_id].get("request_fingerprint") if replay_rows is not None
                    else None
                ),
                "missing_fields": result.missing_fields,
                "provider_errors": [error.model_dump(mode="json") for error in result.errors if error.stage == "gemini"],
                "validation_errors": [error.model_dump(mode="json") for error in result.errors if error.stage in {"grounding", "validation"}],
                "errors": [error.model_dump(mode="json") for error in result.errors],
            }
        )
        if live_mode and any(error.get("stage") == "gemini" for error in rows[-1]["errors"]):
            stopped_early = True
            break

    if recorder is not None:
        recorder.close()

    scored_rows = [row for row in rows if row["evaluation_status"] == "evaluated"]

    true_positives = sum(
        _equal(row["extracted_fields"].get(name), expected_value, numeric=name == "total_amount")
        for row in scored_rows
        for name, expected_value in row["expected_fields"].items()
    )
    false_positives = sum(len(row["false_positive_fields"]) for row in scored_rows)
    false_negatives = sum(len(row["false_negative_fields"]) for row in scored_rows)
    operation_true_positives = sum(len(row["operation_matches"]) for row in scored_rows)
    operation_false_positives = sum(len(row["unsupported_operations"]) for row in scored_rows)
    operation_false_negatives = sum(len(row["missing_operations"]) for row in scored_rows)
    predicted_count = sum(
        row["extracted_fields"].get(name) is not None for row in scored_rows for name in SCORED_FIELDS
    )
    precision = true_positives / predicted_count if predicted_count else 0.0
    recall = true_positives / len([1 for row in scored_rows for _ in row["expected_fields"]]) if any(
        row["expected_fields"] for row in scored_rows
    ) else 0.0
    operation_precision = operation_true_positives / (
        operation_true_positives + operation_false_positives
    ) if operation_true_positives + operation_false_positives else 1.0
    operation_recall = operation_true_positives / (
        operation_true_positives + operation_false_negatives
    ) if operation_true_positives + operation_false_negatives else 1.0
    unambiguous_total_rows = [
        row
        for row in scored_rows
        if "total_amount" in row["expected_fields"] and "total_amount" not in row["expected_ambiguities"]
    ]
    unambiguous_total_correct = sum(
        _equal(row["extracted_fields"].get("total_amount"), row["expected_fields"]["total_amount"], numeric=True)
        for row in unambiguous_total_rows
    )
    latencies = [row["latency_ms"] for row in scored_rows]
    expected_abstention_count = sum(
        len(set(row["expected_ambiguities"]) | set(row["expected_missing_fields"])) for row in scored_rows
    )
    successful_abstentions = sum(len(row["safe_abstentions"]) for row in scored_rows)
    critical_accuracy = {
        name: {
            "correct": sum(row["field_checks"][name] for row in scored_rows),
            "evaluated": len(scored_rows),
            "accuracy": sum(row["field_checks"][name] for row in scored_rows) / len(scored_rows) if scored_rows else None,
        }
        for name in CRITICAL_FIELDS
    }
    eligible_documents = sum(row["category"] in {"repair_estimate", "invoice"} for row in scored_rows)
    status_counts = {status: sum(row["actual_status"] == status for row in scored_rows) for status in ("success", "partial", "failed")}
    token_totals = _token_totals(scored_rows)
    input_price_per_million = 1.50
    output_price_per_million = 9.00
    estimated_cost = None
    if token_totals["input_tokens"] is not None and token_totals["output_tokens"] is not None:
        billable_output_tokens = token_totals["output_tokens"] + (token_totals["thinking_tokens"] or 0)
        estimated_cost = (
            token_totals["input_tokens"] * input_price_per_million
            + billable_output_tokens * output_price_per_million
        ) / 1_000_000
    fallback_count = sum(row["gemini_fallback_used"] for row in scored_rows)
    logical_request_count = (
        fallback_count if strategy == "hybrid"
        else client.replay_count if replay_rows is not None and strategy == "gemini"
        else requests_made
    )
    avoided_requests = max(0, eligible_documents - logical_request_count)
    request_reduction = avoided_requests / eligible_documents if eligible_documents else None
    provider_failure_count = sum(bool(row["provider_errors"]) for row in scored_rows)
    replayed_valid_responses = sum(row.get("replay_status") == "validated_response_replayed" for row in scored_rows)
    live_valid_responses = sum(row.get("provider_response") is not None for row in scored_rows) if live_mode else 0
    summary = {
        "dataset_version": manifest["dataset_version"],
        "dataset_fingerprint": dataset_fingerprint,
        "strategy": strategy,
        "evaluation_mode": "offline_gemini_replay" if replay_rows is not None else "live" if live_mode else "offline",
        "latency_kind": "offline_cached_replay_processing" if replay_rows is not None else "live_end_to_end_processing" if live_mode else "local_offline_processing",
        "split": split,
        "model": next((row["model"] for row in rows if row["model"]), None),
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "document_count": len(scored_rows),
        "selected_document_count": len(rows),
        "not_evaluated_document_count": len(rows) - len(scored_rows),
        "true_positive_fields": true_positives,
        "false_positive_fields": false_positives,
        "false_negative_fields": false_negatives,
        "evaluated_expected_fields": sum(len(row["expected_fields"]) for row in scored_rows),
        "extracted_field_count": predicted_count,
        "field_precision": precision,
        "field_recall": recall,
        "field_f1": _f1(precision, recall),
        "unsupported_field_rate": false_positives / predicted_count if predicted_count else 0.0,
        "operation_true_positives": operation_true_positives,
        "operation_false_positives": operation_false_positives,
        "operation_false_negatives": operation_false_negatives,
        "operation_precision": operation_precision,
        "operation_recall": operation_recall,
        "operation_f1": _f1(operation_precision, operation_recall),
        "critical_field_accuracy": critical_accuracy,
        "unambiguous_total_accuracy": {
            "correct": unambiguous_total_correct,
            "evaluated": len(unambiguous_total_rows),
            "accuracy": unambiguous_total_correct / len(unambiguous_total_rows) if unambiguous_total_rows else None,
        },
        "safe_abstentions": successful_abstentions,
        "expected_ambiguous_or_missing_fields": expected_abstention_count,
        "safe_abstention_when_expected_ambiguous_or_missing_rate": successful_abstentions / expected_abstention_count if expected_abstention_count else None,
        "exact_field_documents": sum(
            all(row["field_checks"].values())
            and not row["false_positive_fields"]
            and row["operations_match"]
            for row in scored_rows
        ),
        "status_matches": sum(row["status_match"] for row in scored_rows),
        "exact_ambiguity_set_match_documents": sum(row["ambiguities_match"] for row in scored_rows),
        "explicit_ambiguity_detection": _ambiguity_metrics(scored_rows),
        "coverage_status_counts": status_counts,
        "latency_ms": _latency_metrics(latencies),
        "actual_live_api_request_attempts": requests_made,
        "live_validated_structured_responses": live_valid_responses,
        "offline_replayed_provider_calls": client.replay_count if replay_rows is not None else 0,
        "offline_replayed_validated_responses": replayed_valid_responses,
        "provider_failure_count": provider_failure_count,
        "stopped_early_on_provider_error": stopped_early,
        "deterministic_only_execution_documents": len(scored_rows) if strategy == "deterministic" else None,
        "hybrid_deterministic_gate_acceptances": sum(row["method"] == "deterministic" for row in scored_rows) if strategy == "hybrid" else None,
        "hybrid_logical_fallback_requests": fallback_count if strategy == "hybrid" else None,
        "eligible_documents": eligible_documents,
        "requests_avoided_vs_gemini_only": avoided_requests if strategy in {"deterministic", "hybrid"} else None,
        "extraction_request_reduction_vs_gemini_only": request_reduction if strategy in {"deterministic", "hybrid"} else None,
        "token_usage": token_totals,
        "pricing_assumption_usd_per_million": {
            "input": input_price_per_million,
            "output_including_thinking": output_price_per_million,
            "model": "gemini-3.5-flash",
            "tier": "Standard, 2026-12-11",
        },
        "estimated_paid_tier_cost_usd": estimated_cost,
        "actual_billed_cost_usd": None,
        "token_usage_basis": "replayed_gemini_only_responses" if replay_rows is not None else "live_provider_metadata",
        "provider_usage_available": any(row["provider_usage"] is not None for row in scored_rows),
        "deterministic_only_execution_documents": len(scored_rows) if strategy == "deterministic" else None,
        "hybrid_deterministic_gate_acceptances": sum(row["method"] == "deterministic" for row in scored_rows) if strategy == "hybrid" else None,
        "hybrid_logical_fallback_requests": fallback_count if strategy == "hybrid" else None,
        "live_api_request_attempts": requests_made,
        "documents": rows,
    }
    return summary


def _dataset_fingerprint(
    cases: list[dict[str, Any]],
    annotations: dict[str, dict[str, Any]],
    dataset_version: str,
) -> str:
    payload = {
        "dataset_version": dataset_version,
        "documents": [
            {
                "document_id": case["document_id"],
                "input_sha256": hashlib.sha256((DATASET_ROOT / case["path"]).read_bytes()).hexdigest(),
                "annotation": annotations[case["document_id"]],
            }
            for case in sorted(cases, key=lambda item: item["document_id"])
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _request_fingerprint(prompt: str, response_model: type, kwargs: dict[str, Any], model: str | None) -> str:
    payload = {
        "prompt": prompt,
        "model": model,
        "response_schema": response_model.model_json_schema(),
        "text_content": list(kwargs.get("text_content", ())),
        "attachments": [
            {
                "mime_type": attachment.mime_type,
                "sha256": hashlib.sha256(attachment.data).hexdigest(),
            }
            for attachment in kwargs.get("attachments", ())
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class _CachedGeminiClient:
    """Replay already validated Gemini-only outputs without network access."""

    def __init__(self) -> None:
        self._row: dict[str, Any] | None = None
        self.replay_count = 0
        self.last_replay_status: str | None = None

    def set_cached_result(self, row: dict[str, Any]) -> None:
        self._row = row
        self.last_replay_status = None

    def generate_structured(self, prompt: str, response_model: type, **kwargs: Any) -> Any:
        response, _usage = self.generate_structured_with_usage(prompt, response_model, **kwargs)
        return response

    def generate_structured_with_usage(self, prompt: str, response_model: type, **kwargs: Any) -> Any:
        from app.clients.gemini import GeminiClientError

        row = self._row
        self._row = None
        if row is None or row.get("model") is None:
            self.last_replay_status = "not_evaluated_response_unavailable"
            raise GeminiClientError("replay_unavailable", "No cached provider response is available.")
        request_fingerprint = _request_fingerprint(prompt, response_model, kwargs, row["model"])
        if request_fingerprint != row.get("request_fingerprint"):
            self.last_replay_status = "not_evaluated_request_mismatch"
            raise GeminiClientError("replay_mismatch", "Cached Gemini response does not match the current request.")
        provider_error = next((error for error in row.get("errors", []) if error.get("stage") == "gemini"), None)
        if provider_error is not None:
            self.replay_count += 1
            self.last_replay_status = "matched_provider_failure_replayed"
            raise GeminiClientError(provider_error["code"], provider_error["message"])
        if row.get("provider_response") is None:
            self.last_replay_status = "not_evaluated_response_unavailable"
            raise GeminiClientError("replay_unavailable", "No validated structured response was recorded.")
        validated = response_model.model_validate(row["provider_response"])
        self.replay_count += 1
        self.last_replay_status = "validated_response_replayed"
        return validated, row.get("provider_usage")


class _RecordingGeminiClient:
    """Capture the validated structured response for an exact offline replay."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self.response: dict[str, Any] | None = None
        self.request_fingerprint: str | None = None
        self.model: str | None = None

    def begin_document(self) -> None:
        self.response = None
        from app.core.config import get_settings

        self.model = get_settings().gemini_model

    def generate_structured_with_usage(self, prompt: str, response_model: type, **kwargs: Any) -> Any:
        self.request_fingerprint = _request_fingerprint(prompt, response_model, kwargs, self.model)
        response, usage = self._client.generate_structured_with_usage(prompt, response_model, **kwargs)
        self.response = response.model_dump(mode="json")
        return response, usage

    def generate_structured(self, prompt: str, response_model: type, **kwargs: Any) -> Any:
        response, _usage = self.generate_structured_with_usage(prompt, response_model, **kwargs)
        return response

    def close(self) -> None:
        self._client.close()


def _equal(actual: Any, expected: Any, *, numeric: bool = False) -> bool:
    if numeric:
        try:
            return Decimal(str(actual)) == Decimal(str(expected))
        except (InvalidOperation, ValueError):
            return False
    if isinstance(actual, list) and isinstance(expected, list):
        return actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return abs(float(actual) - float(expected)) < 1e-9
    return actual == expected


def _token_totals(rows: list[dict[str, Any]]) -> dict[str, int | None]:
    totals: dict[str, int | None] = {}
    for name in ("input_tokens", "output_tokens", "thinking_tokens"):
        values = [
            row["provider_usage"].get(name)
            for row in rows
            if row["provider_usage"] is not None and row["provider_usage"].get(name) is not None
        ]
        totals[name] = sum(values) if values else None
    return totals


def _ambiguity_metrics(rows: list[dict[str, Any]]) -> dict[str, int | float | None]:
    expected_count = sum(len(row["expected_ambiguities"]) for row in rows)
    actual_count = sum(len(row["actual_ambiguities"]) for row in rows)
    detected_count = sum(
        len(set(row["expected_ambiguities"]) & set(row["actual_ambiguities"]))
        for row in rows
    )
    precision = detected_count / actual_count if actual_count else None
    recall = detected_count / expected_count if expected_count else None
    f1 = _f1(precision, recall) if precision is not None and recall is not None else None
    return {
        "detected_expected_fields": detected_count,
        "expected_ambiguous_fields": expected_count,
        "predicted_ambiguous_fields": actual_count,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _latency_metrics(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {key: None for key in ("mean", "median", "p95", "max")}
    ordered = sorted(values)
    p95_index = min(len(ordered) - 1, max(0, int(0.95 * len(ordered) + 0.999999) - 1))
    return {
        "mean": sum(values) / len(values),
        "median": statistics.median(values),
        "p95": ordered[p95_index],
        "max": max(values),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=("deterministic", "gemini", "hybrid"), default="deterministic")
    parser.add_argument("--split", choices=("development", "heldout", "all"), default="heldout")
    parser.add_argument("--allow-live", action="store_true", help="Required for provider-backed strategies after approval.")
    parser.add_argument("--max-live-requests", type=int, default=0)
    parser.add_argument("--document-ids", default=None, help="Comma-separated evaluation IDs for an identical comparison subset.")
    parser.add_argument("--replay-json", type=Path, default=None, help="Replay Gemini-only results offline for hybrid comparison.")
    parser.add_argument("--output-prefix", default=None)
    args = parser.parse_args()
    result = evaluate(
        args.strategy,
        args.split,
        allow_live=args.allow_live,
        max_live_requests=args.max_live_requests,
        document_ids={value.strip() for value in args.document_ids.split(",") if value.strip()} if args.document_ids else None,
        replay_json=args.replay_json,
    )
    RESULTS_ROOT.mkdir(parents=True, exist_ok=True)
    prefix = args.output_prefix or f"{result['dataset_version']}-{args.strategy}-{args.split}"
    json_path = RESULTS_ROOT / f"{prefix}.json"
    csv_path = RESULTS_ROOT / f"{prefix}.csv"
    json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(
            output,
            fieldnames=["evaluation_status", "replay_status", "document_id", "split", "category", "format", "input_sha256", "expected_fields", "extracted_fields", "expected_operations", "extracted_operations", "operation_matches", "unsupported_operations", "missing_operations", "operations_match", "field_checks", "correct_fields", "incorrect_fields", "false_positive_fields", "false_negative_fields", "unsupported_fields", "safe_abstentions", "expected_missing_fields", "expected_ambiguities", "actual_ambiguities", "ambiguities_match", "expected_status", "actual_status", "status_match", "method", "model", "gemini_fallback_used", "latency_ms", "provider_response_latency_ms", "gemini_stage_latency_ms", "stage_latencies_ms", "provider_usage", "provider_response", "request_fingerprint", "missing_fields", "provider_errors", "validation_errors", "errors"],
        )
        writer.writeheader()
        for row in result["documents"]:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value for key, value in row.items()})
    print(json.dumps({key: value for key, value in result.items() if key != "documents"}, indent=2))
    print(f"JSON: {json_path}")
    print(f"CSV: {csv_path}")


if __name__ == "__main__":
    main()
