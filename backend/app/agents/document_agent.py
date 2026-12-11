"""Deterministic-first document extraction with one bounded Gemini fallback."""

from decimal import Decimal
import hashlib
import math
import re
import time
from typing import Any, Literal

from pydantic import ValidationError

from app.clients.gemini import GeminiClient, GeminiClientError
from app.core.config import get_settings
from app.ingestion.models import PreparedAttachment
from app.processing.attachment_preparation import (
    AttachmentPreparationError,
    PreparedContent,
    prepare_attachment,
)
from app.processing.documents.deterministic_extractor import extract_deterministic_fields, monetary_values_in_excerpt
from app.processing.documents.gemini_extractor import extract_document_fields_with_gemini
from app.processing.documents.text_extractor import DocumentText, PageText, extract_document_text
from app.schemas.classification import ClassificationResult, SemanticCategory
from app.schemas.document import (
    DocumentExtractionResult,
    DocumentFields,
    DocumentProcessingError,
    FieldSource,
    ProviderUsage,
    RepairOperation,
)
from app.schemas.evidence import Evidence

_CORE_FIELDS = ("document_reference", "document_date", "total_amount", "currency", "amount_semantics")
_FIELD_NAMES = (
    "document_reference",
    "document_date",
    "total_amount",
    "currency",
    "amount_semantics",
    "supplier",
    "vehicle_information",
)
_NON_FALLBACK_PDF_ERRORS = {"invalid_pdf", "encrypted_pdf", "empty_pdf", "pdf_page_limit_exceeded", "text_limit_exceeded"}
_WHITESPACE_RE = re.compile(r"\s+")


class DocumentAgent:
    """Extract one semantically classified repair estimate or invoice."""

    def __init__(
        self,
        gemini_client: GeminiClient | None = None,
        *,
        strategy: Literal["hybrid", "deterministic", "gemini"] = "hybrid",
    ) -> None:
        self._gemini_client = gemini_client
        self._strategy = strategy

    def extract(
        self,
        attachment: PreparedAttachment,
        classification: ClassificationResult,
        *,
        prepared_content: PreparedContent | None = None,
    ) -> DocumentExtractionResult:
        started = time.perf_counter()
        timings: dict[str, float] = {}
        errors: list[DocumentProcessingError] = []
        empty_fields = DocumentFields()
        category = classification.category or SemanticCategory.UNKNOWN
        source_type = _source_type(attachment.classification.file_format)

        def finish(
            fields: DocumentFields,
            *,
            method: str = "deterministic",
            fallback_used: bool = False,
            grounding: dict[str, str] | None = None,
            ambiguous_fields: list[str] | None = None,
            force_failed: bool = False,
            model: str | None = None,
            provider_usage: ProviderUsage | None = None,
        ) -> DocumentExtractionResult:
            evidence_start = time.perf_counter()
            evidence = _build_evidence(attachment, source_type, category, fields, method, grounding or {})
            timings["evidence_construction"] = (time.perf_counter() - evidence_start) * 1000
            missing = _missing_core_fields(fields)
            unresolved = sorted(set(ambiguous_fields or []))
            complete = not missing and not unresolved and not fields.ambiguities and all(
                (grounding or {}).get(name) == "verified" for name in _CORE_FIELDS
            )
            has_facts = bool(fields.operations) or any(getattr(fields, name) is not None for name in _FIELD_NAMES)
            status = "failed" if force_failed or not has_facts else "success" if complete else "partial"
            timings["total"] = (time.perf_counter() - started) * 1000
            return DocumentExtractionResult(
                source_ref=attachment.source_ref,
                source_type=source_type,
                original_format=attachment.classification.file_format,
                category=category,
                fields=fields,
                status=status,
                method=method,
                missing_fields=missing,
                ambiguous_fields=unresolved,
                grounding=grounding or {},
                errors=errors,
                latency_ms=timings["total"],
                timings_ms=timings,
                gemini_fallback_used=fallback_used,
                model=model,
                provider_usage=provider_usage,
                evidence=evidence,
            )

        if classification.source_ref != attachment.source_ref:
            errors.append(_error("classification", "source_reference_mismatch", "Classification does not match the prepared source."))
            return finish(empty_fields, force_failed=True)
        if classification.status != "success" or category not in {
            SemanticCategory.REPAIR_ESTIMATE,
            SemanticCategory.INVOICE,
        }:
            code = "classification_failed" if classification.status != "success" else "unsupported_category"
            errors.append(_error("routing", code, "Attachment is not a supported repair estimate or invoice."))
            return finish(empty_fields, force_failed=True)

        preparation_start = time.perf_counter()
        try:
            prepared = prepared_content if prepared_content is not None else prepare_attachment(attachment)
            if prepared.source_ref != attachment.source_ref:
                raise AttachmentPreparationError(
                    "source_reference_mismatch", "Prepared content does not match the attachment.",
                )
        except (AttachmentPreparationError, OSError, ValueError) as exc:
            code = exc.code if isinstance(exc, AttachmentPreparationError) else "attachment_preparation_failed"
            errors.append(_error("preparation", code, "Attachment content could not be prepared."))
            timings["preparation"] = (time.perf_counter() - preparation_start) * 1000
            return finish(empty_fields, force_failed=True)
        timings["preparation"] = (time.perf_counter() - preparation_start) * 1000

        text_start = time.perf_counter()
        document_text = extract_document_text(prepared)
        timings["text_extraction"] = (time.perf_counter() - text_start) * 1000
        if prepared.source_format in {"pdf", "txt"}:
            errors.extend(_error("text_extraction", item.code, item.message) for item in document_text.issues)

        deterministic = DocumentFields()
        deterministic_start = time.perf_counter()
        if self._strategy != "gemini" and document_text.text.strip():
            try:
                deterministic = extract_deterministic_fields(document_text)
            except (ValidationError, ValueError):
                errors.append(_error("deterministic_extraction", "invalid_deterministic_output", "Deterministic fields failed contract validation."))
        timings["deterministic_extraction"] = (time.perf_counter() - deterministic_start) * 1000
        gate_start = time.perf_counter()
        deterministic_sufficient = _deterministic_is_sufficient(deterministic, document_text)
        timings["quality_gate"] = (time.perf_counter() - gate_start) * 1000

        should_call_gemini = self._strategy == "gemini" or (
            self._strategy == "hybrid" and not deterministic_sufficient
        )
        if self._strategy == "deterministic" or (self._strategy == "hybrid" and not should_call_gemini):
            return finish(
                deterministic,
                method="deterministic",
                grounding=_deterministic_grounding(deterministic),
                ambiguous_fields=list(deterministic.ambiguities),
            )

        if not _fallback_allowed(prepared, document_text):
            errors.append(_error("gemini", "fallback_unsafe", "Gemini fallback was skipped because the source exceeds safe processing limits."))
            return finish(
                deterministic,
                method="deterministic",
                grounding=_deterministic_grounding(deterministic),
                ambiguous_fields=list(deterministic.ambiguities),
            )
        if self._gemini_client is None:
            errors.append(_error("gemini", "configuration_error", "Gemini fallback is required but no Gemini client is configured."))
            return finish(
                deterministic,
                method="deterministic",
                grounding=_deterministic_grounding(deterministic),
                ambiguous_fields=list(deterministic.ambiguities),
            )

        model_name = get_settings().gemini_model
        provider_usage: ProviderUsage | None = None
        gemini_start = time.perf_counter()
        try:
            gemini_response = extract_document_fields_with_gemini(
                self._gemini_client,
                prepared,
                category,
                extracted_text=document_text.text if document_text.text.strip() else None,
                include_usage=True,
            )
            if isinstance(gemini_response, tuple):
                provider_fields, usage_metadata = gemini_response
                if usage_metadata is not None:
                    provider_usage = ProviderUsage.model_validate(usage_metadata)
            else:
                provider_fields = gemini_response
            provider_payload = (
                provider_fields.model_dump()
                if isinstance(provider_fields, DocumentFields)
                else provider_fields
            )
            provider_fields = DocumentFields.model_validate(provider_payload)
        except GeminiClientError as exc:
            timings["gemini_request"] = (time.perf_counter() - gemini_start) * 1000
            errors.append(_error("gemini", exc.code, str(exc)))
            return finish(
                deterministic,
                method="hybrid" if self._strategy == "hybrid" else "gemini",
                fallback_used=True,
                grounding=_deterministic_grounding(deterministic),
                ambiguous_fields=list(deterministic.ambiguities),
                model=model_name,
                provider_usage=provider_usage,
            )
        except (ValidationError, TypeError, ValueError):
            timings["gemini_request"] = (time.perf_counter() - gemini_start) * 1000
            errors.append(_error("gemini", "invalid_output", "Gemini output failed document contract validation."))
            return finish(
                deterministic,
                method="hybrid" if self._strategy == "hybrid" else "gemini",
                fallback_used=True,
                grounding=_deterministic_grounding(deterministic),
                ambiguous_fields=list(deterministic.ambiguities),
                model=model_name,
                provider_usage=provider_usage,
            )
        except Exception:
            timings["gemini_request"] = (time.perf_counter() - gemini_start) * 1000
            errors.append(_error("gemini", "provider_error", "Gemini document extraction failed."))
            return finish(
                deterministic,
                method="hybrid" if self._strategy == "hybrid" else "gemini",
                fallback_used=True,
                grounding=_deterministic_grounding(deterministic),
                ambiguous_fields=list(deterministic.ambiguities),
                model=model_name,
                provider_usage=provider_usage,
            )
        timings["gemini_request"] = (time.perf_counter() - gemini_start) * 1000

        accepted, model_grounding, rejected = _validate_provider_fields(
            provider_fields,
            document_text,
            deterministic.ambiguities,
        )
        errors.extend(rejected)
        merged, grounding, conflicts, operation_conflict = _merge_fields(deterministic, accepted, model_grounding)
        if conflicts:
            errors.extend(
                _error("grounding", "field_conflict", f"Gemini output conflicts with deterministic {name} evidence.")
                for name in conflicts
            )
        if operation_conflict:
            errors.append(_error("grounding", "operation_conflict", "Gemini operation output conflicts with deterministic evidence; the deterministic operation was retained."))
        merged = merged.model_copy(update={"ambiguities": sorted(set(merged.ambiguities + provider_fields.ambiguities + conflicts))})
        ambiguous_fields = sorted(set(deterministic.ambiguities + conflicts + (["operations"] if operation_conflict else [])))
        if self._strategy == "hybrid":
            method = "hybrid"
        else:
            method = "gemini"
        return finish(
            merged,
            method=method,
            fallback_used=self._strategy == "hybrid",
            grounding=grounding,
            ambiguous_fields=ambiguous_fields,
            model=model_name,
            provider_usage=provider_usage,
        )


def _source_type(file_format: str) -> Literal["pdf", "image"]:
    return "image" if file_format in {"jpeg", "png", "svg"} else "pdf"


def _deterministic_grounding(fields: DocumentFields) -> dict[str, str]:
    grounding = {source.field: "verified" for source in fields.field_sources}
    if fields.operations:
        grounding["operations"] = "verified"
    return grounding


def _error(stage: str, code: str, message: str) -> DocumentProcessingError:
    return DocumentProcessingError(stage=stage, code=code, message=message)


def _fallback_allowed(prepared: PreparedContent, text: DocumentText) -> bool:
    if prepared.source_format != "pdf":
        return True
    return not any(issue.code in _NON_FALLBACK_PDF_ERRORS for issue in text.issues)


def _deterministic_is_sufficient(fields: DocumentFields, text: DocumentText) -> bool:
    if not text.complete or fields.ambiguities:
        return False
    if any(getattr(fields, name) is None for name in _CORE_FIELDS):
        return False
    return all(
        any(source.field == name and _source_in_document(source, text) for source in fields.field_sources)
        for name in _CORE_FIELDS
    )


def _missing_core_fields(fields: DocumentFields) -> list[str]:
    missing = [name for name in _CORE_FIELDS if getattr(fields, name) is None]
    if fields.amount_semantics == "unspecified":
        missing.append("amount_semantics")
    return missing


def _validate_provider_fields(
    provider: DocumentFields,
    document: DocumentText,
    deterministic_ambiguities: list[str],
) -> tuple[DocumentFields, dict[str, str], list[DocumentProcessingError]]:
    accepted_values: dict[str, Any] = {}
    accepted_sources: list[FieldSource] = []
    grounding: dict[str, str] = {}
    errors: list[DocumentProcessingError] = []
    sources = {source.field: source for source in provider.field_sources}
    for name in _FIELD_NAMES:
        value = getattr(provider, name)
        if value is None:
            continue
        if name in provider.ambiguities:
            errors.append(_error("grounding", "ambiguous_provider_field", f"Gemini reported {name} as ambiguous."))
            continue
        source = sources.get(name)
        if source is None:
            errors.append(_error("grounding", "missing_source_excerpt", f"Gemini output for {name} has no source excerpt."))
            continue
        if name in deterministic_ambiguities:
            errors.append(_error("grounding", "ambiguous_source", f"Gemini output for ambiguous {name} was not accepted."))
            continue
        if any(page.page is not None for page in document.pages) and source.page is None:
            errors.append(_error("grounding", "missing_source_page", f"Gemini output for {name} has no PDF page reference."))
            continue
        value_supported = _field_matches_excerpt(name, value, source.excerpt)
        verified = _source_in_document(source, document) and value_supported
        if not value_supported:
            errors.append(_error("grounding", "unsupported_field_value", f"Gemini output for {name} does not match its source excerpt."))
            continue
        if not verified and document.complete:
            errors.append(_error("grounding", "unsupported_source_excerpt", f"Gemini source excerpt for {name} is not supported by the document text."))
            continue
        accepted_values[name] = value
        accepted_sources.append(source)
        grounding[name] = "verified" if verified else "model_reported"

    operations: list[RepairOperation] = []
    for operation in provider.operations:
        verified = _operation_source_in_document(operation, document)
        description_supported = _contains_normalized(operation.source_excerpt, operation.description)
        values_supported = _operation_values_match_excerpt(operation)
        if not description_supported:
            errors.append(_error("grounding", "unsupported_operation_excerpt", "Gemini operation description does not match its source excerpt."))
            continue
        if document.complete and not (verified and values_supported):
            errors.append(_error("grounding", "unsupported_operation_excerpt", "Gemini operation excerpt is unsupported."))
            continue
        if not values_supported:
            errors.append(_error("grounding", "unsupported_operation_values", "Gemini operation amount or currency is unsupported by its excerpt."))
            continue
        if any(page.page is not None for page in document.pages) and operation.page is None:
            errors.append(_error("grounding", "missing_source_page", "Gemini operation has no PDF page reference."))
            continue
        operations.append(operation)
        grounding["operations"] = "verified" if verified else "model_reported"
    accepted_values["operations"] = operations
    accepted_values["field_sources"] = accepted_sources
    accepted_values["ambiguities"] = provider.ambiguities
    return DocumentFields.model_validate(accepted_values), grounding, errors


def _merge_fields(
    deterministic: DocumentFields,
    provider: DocumentFields,
    provider_grounding: dict[str, str],
) -> tuple[DocumentFields, dict[str, str], list[str], bool]:
    values: dict[str, Any] = {}
    sources: dict[str, FieldSource] = {source.field: source for source in deterministic.field_sources}
    grounding = {source.field: "verified" for source in deterministic.field_sources}
    conflicts: list[str] = []
    for name in _FIELD_NAMES:
        deterministic_value = getattr(deterministic, name)
        provider_value = getattr(provider, name)
        if deterministic_value is not None:
            values[name] = deterministic_value
            if provider_value is not None and provider_value != deterministic_value:
                conflicts.append(name)
            continue
        if provider_value is not None:
            values[name] = provider_value
            provider_source = next(source for source in provider.field_sources if source.field == name)
            sources[name] = provider_source
            grounding[name] = provider_grounding[name]

    operations = list(deterministic.operations)
    operation_conflict = False
    for provider_operation in provider.operations:
        matching_excerpt = next(
            (
                operation
                for operation in operations
                if _normalize_space(operation.source_excerpt).casefold()
                == _normalize_space(provider_operation.source_excerpt).casefold()
            ),
            None,
        )
        if matching_excerpt is not None:
            if (
                matching_excerpt.description != provider_operation.description
                or matching_excerpt.amount != provider_operation.amount
                or matching_excerpt.currency != provider_operation.currency
            ):
                operation_conflict = True
            continue
        if not any(
            operation.description.casefold() == provider_operation.description.casefold()
            and operation.amount == provider_operation.amount
            and operation.currency == provider_operation.currency
            for operation in operations
        ):
            operations.append(provider_operation)
    values["operations"] = operations
    values["field_sources"] = list(sources.values())
    values["ambiguities"] = sorted(set(deterministic.ambiguities + provider.ambiguities + conflicts))
    return DocumentFields.model_validate(values), grounding, conflicts, operation_conflict


def _build_evidence(
    attachment: PreparedAttachment,
    source_type: Literal["pdf", "image"],
    category: SemanticCategory,
    fields: DocumentFields,
    method: str,
    grounding: dict[str, str],
) -> list[Evidence]:
    source_hash = hashlib.sha256(attachment.source_ref.encode("utf-8")).hexdigest()[:12]
    label = "repair estimate" if category == SemanticCategory.REPAIR_ESTIMATE else "invoice"
    sources = {source.field: source for source in fields.field_sources}
    values: list[tuple[str, Any]] = [(name, getattr(fields, name)) for name in _FIELD_NAMES]
    evidence: list[Evidence] = []
    for name, value in values:
        if value is None:
            continue
        source = sources.get(name)
        if source is None:
            continue
        claim, attributes = _evidence_content(name, value, fields, label)
        amount_value = attributes.get("amount")
        if isinstance(amount_value, Decimal):
            number = _json_number(amount_value)
            if number is None:
                continue
            attributes["amount"] = number
        attributes.update(
            {
                "source_excerpt": source.excerpt,
                "page": source.page,
                "document_format": attachment.classification.file_format,
                "extraction_method": method,
                "grounding": grounding.get(name, "model_reported"),
            }
        )
        evidence.append(
            Evidence(
                evidence_id=f"ev-{source_type}-{source_hash}-{name.replace('_', '-')}",
                source_type=source_type,
                source_ref=f"{attachment.source_ref}#{name}",
                claim=claim,
                confidence=_confidence(method, grounding.get(name)),
                attributes=attributes,
            )
        )
    for index, operation in enumerate(fields.operations, start=1):
        attributes: dict[str, Any] = {
            "description": operation.description,
            "source_excerpt": operation.source_excerpt,
            "page": operation.page,
            "document_format": attachment.classification.file_format,
            "extraction_method": method,
            "grounding": grounding.get("operations", "model_reported"),
        }
        if operation.amount is not None:
            number = _json_number(operation.amount)
            if number is not None:
                attributes["amount"] = number
                if operation.currency is not None:
                    attributes["currency"] = operation.currency
        evidence.append(
            Evidence(
                evidence_id=f"ev-{source_type}-{source_hash}-operation-{index:02d}",
                source_type=source_type,
                source_ref=f"{attachment.source_ref}#operation-{index}",
                claim=f"The {label} lists the repair operation: {operation.description}.",
                confidence=_confidence(method, grounding.get("operations")),
                attributes=attributes,
            )
        )
    return evidence


def _evidence_content(name: str, value: Any, fields: DocumentFields, label: str) -> tuple[str, dict[str, Any]]:
    if name == "document_reference":
        return f"The {label} states document reference {value}.", {"document_reference": value}
    if name == "document_date":
        return f"The {label} states a document date of {value.isoformat()}.", {"document_date": value.isoformat()}
    if name == "total_amount":
        semantics = {
            "including_tax": ", including tax",
            "excluding_tax": ", excluding tax",
            "unspecified": "",
        }.get(fields.amount_semantics, "")
        currency_text = fields.currency if fields.currency is not None else "with no currency specified"
        attributes = {"amount": value, "amount_semantics": fields.amount_semantics}
        if fields.currency is not None:
            attributes["currency"] = fields.currency
        return f"The {label} states a total amount of {value} {currency_text}{semantics}.", attributes
    if name == "currency":
        return f"The {label} states the currency as {value}.", {"currency": value}
    if name == "amount_semantics":
        return f"The {label} labels its total as {value.replace('_', ' ')}.", {"amount_semantics": value}
    if name == "supplier":
        return f"The {label} identifies the supplier as {value}.", {"supplier": value}
    if name == "vehicle_information":
        return f"The {label} identifies vehicle information as {value}.", {"vehicle_information": value}
    return f"The {label} states {name.replace('_', ' ')}: {value}.", {name: value}


def _confidence(method: str, grounding: str | None) -> float:
    if method == "deterministic":
        return 1.0
    return 0.7 if grounding == "verified" else 0.55


def _json_number(value: Decimal) -> int | float | None:
    if value == value.to_integral_value():
        return int(value)
    converted = float(value)
    return converted if math.isfinite(converted) else None


def _source_in_document(source: FieldSource, document: DocumentText) -> bool:
    if not _excerpt_occurs(source.excerpt, document.text):
        return False
    if source.page is not None:
        return any(page.page == source.page and _excerpt_occurs(source.excerpt, page.text) for page in document.pages)
    if any(page.page is not None for page in document.pages):
        return False
    return any(_excerpt_occurs(source.excerpt, page.text) for page in document.pages)


def _operation_source_in_document(operation: RepairOperation, document: DocumentText) -> bool:
    if not _excerpt_occurs(operation.source_excerpt, document.text):
        return False
    if operation.page is not None:
        return any(
            page.page == operation.page and _excerpt_occurs(operation.source_excerpt, page.text)
            for page in document.pages
        )
    return not any(page.page is not None for page in document.pages)


def _operation_values_match_excerpt(operation: RepairOperation) -> bool:
    values = monetary_values_in_excerpt(operation.source_excerpt)
    if operation.amount is not None and not any(
        amount == operation.amount and not ambiguous and (operation.currency is None or currency == operation.currency)
        for amount, currency, ambiguous in values
    ):
        return False
    if operation.currency is not None and not any(currency == operation.currency for _, currency, _ in values):
        return False
    return True


def _excerpt_occurs(excerpt: str, text: str) -> bool:
    return _normalize_space(excerpt) in _normalize_space(text) if text else False


def _contains_normalized(text: str, value: str) -> bool:
    return _normalize_space(value).casefold() in _normalize_space(text).casefold()


def _normalize_space(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value).strip()


def _field_matches_excerpt(name: str, value: Any, excerpt: str) -> bool:
    if name == "document_reference":
        return _contains_normalized(excerpt, str(value))
    if name == "document_date":
        fields = extract_deterministic_fields(DocumentText((PageText(None, excerpt),), True))
        return fields.document_date == value
    if name in {"total_amount", "currency", "amount_semantics"}:
        fields = extract_deterministic_fields(DocumentText((PageText(None, excerpt),), True))
        if name == "total_amount":
            return fields.total_amount == value and fields.total_amount is not None
        if name == "currency":
            return fields.currency == value
        return fields.amount_semantics == value
    return _contains_normalized(excerpt, str(value))
