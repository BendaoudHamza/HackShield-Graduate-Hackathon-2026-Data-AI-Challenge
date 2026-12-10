"""Deterministic EvidenceStore and citation validation gates."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError

from backend.evidence.models import (
    CitationValidationResult,
    DecisionResult,
    Evidence,
    EvidenceStore,
    SourceDescriptor,
    SourceType,
)


OFFICIAL_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "contracts" / "evidence-store.schema.json"
)
CLAUSE_ID_PATTERN = re.compile(r"\bC-\d{2}\b")


def validate_against_official_schema(
    evidence_store: EvidenceStore,
    schema_path: Path = OFFICIAL_SCHEMA_PATH,
) -> None:
    """Raise ``JsonSchemaValidationError`` when the official schema is violated."""

    with schema_path.open(encoding="utf-8") as schema_file:
        schema = json.load(schema_file)
    validator = Draft202012Validator(schema)
    validator.validate(evidence_store.model_dump(mode="json", exclude_none=True))


def _contract_clause_ids(evidence_store: EvidenceStore) -> set[str]:
    clause_ids: set[str] = set()
    for evidence in evidence_store.evidences:
        if evidence.source_type is not SourceType.CONTRACT:
            continue
        attribute_clause = evidence.attributes.get("clause_id")
        if isinstance(attribute_clause, str):
            clause_ids.update(CLAUSE_ID_PATTERN.findall(attribute_clause))
        attribute_clauses = evidence.attributes.get("clause_ids")
        if isinstance(attribute_clauses, list):
            for value in attribute_clauses:
                if isinstance(value, str):
                    clause_ids.update(CLAUSE_ID_PATTERN.findall(value))
        if evidence.source_ref:
            clause_ids.update(CLAUSE_ID_PATTERN.findall(evidence.source_ref))
    return clause_ids


def validate_citations(
    citations: Sequence[str],
    evidence_store: EvidenceStore,
    relevance_checks: Mapping[str, bool] | None = None,
    source_registry: Mapping[str, SourceDescriptor] | None = None,
) -> CitationValidationResult:
    """Validate citation existence, provenance and optional relevance.

    Contract clause IDs are accepted only when a contract evidence explicitly
    references that clause. Semantic relevance is intentionally optional until
    a measured validator is integrated; callers cannot silently claim that the
    third level ran when ``relevance_valid`` is ``None``.
    """

    evidence_by_id = {item.evidence_id: item for item in evidence_store.evidences}
    clause_ids = _contract_clause_ids(evidence_store)
    known_ids = set(evidence_by_id) | clause_ids
    invalid = sorted({citation for citation in citations if citation not in known_ids})

    provenance_failures: list[str] = []

    def provenance_is_valid(evidence: Evidence) -> bool:
        if source_registry is None or not evidence.source_ref:
            return False
        base, separator, locator = evidence.source_ref.partition("#")
        if not separator or not base or not locator:
            return False
        source_id = evidence.attributes.get("source_id")
        descriptor = None
        if isinstance(source_id, str):
            descriptor = source_registry.get(source_id)
        descriptor = descriptor or source_registry.get(base)
        if descriptor is None:
            return False
        if descriptor.source_type is not evidence.source_type:
            return False
        if descriptor.source_ref_base != base:
            return False
        if not descriptor.allowed_locators or locator not in descriptor.allowed_locators:
            return False
        evidence_hash = evidence.attributes.get("source_sha256")
        if descriptor.sha256 is not None and evidence_hash != descriptor.sha256:
            return False
        if evidence.source_type is SourceType.CONTRACT:
            trusted_text = descriptor.trusted_content.get(locator)
            if trusted_text is None or " ".join(evidence.claim.split()) != " ".join(trusted_text.split()):
                return False
        return True

    for citation in citations:
        evidence = evidence_by_id.get(citation)
        if evidence is not None and not provenance_is_valid(evidence):
            provenance_failures.append(citation)
        elif citation in clause_ids:
            backing = [
                item
                for item in evidence_store.evidences
                if item.source_type is SourceType.CONTRACT
                and citation in _contract_clause_ids(
                    evidence_store.model_copy(update={"evidences": [item]})
                )
            ]
            if not backing or not any(provenance_is_valid(item) for item in backing):
                provenance_failures.append(citation)

    relevance_failures: list[str] = []
    relevance_valid: bool | None = None
    if relevance_checks is not None:
        relevance_failures = sorted(
            citation
            for citation in citations
            if citation not in relevance_checks or not relevance_checks[citation]
        )
        relevance_valid = not relevance_failures

    existence_valid = not invalid
    provenance_valid = not provenance_failures
    messages: list[str] = []
    if invalid:
        messages.append(f"Unknown citations: {', '.join(invalid)}")
    if provenance_failures:
        messages.append(
            "Citations with unverified source identity or locator: "
            + ", ".join(sorted(provenance_failures))
        )
    if relevance_failures:
        messages.append(
            "Citations failing relevance validation: "
            + ", ".join(relevance_failures)
        )

    return CitationValidationResult(
        valid=existence_valid
        and provenance_valid
        and (relevance_valid is not False),
        existence_valid=existence_valid,
        provenance_valid=provenance_valid,
        relevance_valid=relevance_valid,
        invalid_citations=sorted(
            set(invalid) | set(provenance_failures) | set(relevance_failures)
        ),
        messages=messages,
    )


def validate_decision_citations(
    decision: DecisionResult,
    evidence_store: EvidenceStore,
    source_registry: Mapping[str, SourceDescriptor],
) -> CitationValidationResult:
    """Apply the Citation Firewall to one structured decision.

    Relevance is accepted only for citations explicitly attached to an atomic
    assertion produced by the deterministic decision rule.  This is a
    structural relevance check, not a claim that a semantic model ran.
    """

    asserted_citations = {
        citation
        for assertion in decision.assertions
        for citation in [*assertion.evidence_ids, *assertion.clause_ids]
    }
    relevance_checks = {
        citation: citation in asserted_citations for citation in decision.citations
    }
    return validate_citations(
        decision.citations,
        evidence_store,
        relevance_checks=relevance_checks,
        source_registry=source_registry,
    )


__all__ = [
    "JsonSchemaValidationError",
    "validate_against_official_schema",
    "validate_citations",
    "validate_decision_citations",
]
