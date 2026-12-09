"""Blind Arbiter: adjudicates claims strictly from a validated EvidenceStore."""

from __future__ import annotations

import json
import time
from typing import Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from backend.reasoning.citation_validator import validate_citations
from backend.reasoning.llm_client import OllamaClient, OllamaUnavailableError
from backend.schemas import (
    DecisionResult,
    DecisionType,
    ErrorState,
    EvidenceItem,
    EvidenceStore,
    validate_against_contract,
)

FRAUD_REVIEW_THRESHOLD = 0.6

_LETTER_SYSTEM_PROMPT = (
    "You are an insurance claims correspondence assistant. "
    "Write a concise, neutral customer letter strictly grounded in the provided "
    "EvidenceStore facts, decision, and cited evidence IDs. "
    "Never accuse the customer of fraud and never invent facts or evidence IDs."
)

_TEMPLATE_OPENINGS: dict[DecisionType, str] = {
    "covered": "Your auto claim has been approved under your collision coverage.",
    "not_covered": "Your auto claim is not covered under the applicable policy terms.",
    "human_review": (
        "Your auto claim requires additional human review before a final decision "
        "can be issued."
    ),
    "fraud_review": (
        "Your auto claim has been routed for specialist verification due to "
        "inconsistencies identified in the file."
    ),
}


class _DraftLetterPayload(BaseModel):
    draft_letter: str = Field(..., min_length=1)

    @field_validator("draft_letter")
    @classmethod
    def _must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("draft_letter must not be blank")
        return stripped


def _is_excluded_damage(item: EvidenceItem) -> bool:
    if item.source_type == "contract":
        return False
    attrs = item.attributes
    if attrs.get("excluded") is True or attrs.get("coverage_eligible") is False:
        return True
    if str(attrs.get("clause_id", "")).upper() == "C-02":
        return True
    if str(attrs.get("incident_type", "")).lower() == "mechanical_failure":
        return True
    if str(attrs.get("damage_type", "")).lower() == "mechanical_failure":
        return True
    claim_lower = item.claim.lower()
    return "mechanical failure" in claim_lower or "mechanical_failure" in claim_lower


def _has_missing_evidence(store: EvidenceStore) -> bool:
    if store.consistency.status == "ambiguous":
        return True
    if any(item.attributes.get("missing_evidence") for item in store.evidences):
        return True
    if any("missing" in issue.lower() for issue in store.consistency.issues):
        return True
    source_types = {item.source_type for item in store.evidences}
    return "pdf" not in source_types


def _decide_route(
    store: EvidenceStore,
) -> tuple[DecisionType, Optional[ErrorState], list[str], str]:
    all_ids = [item.evidence_id for item in store.evidences]

    if (
        store.fraud.score >= FRAUD_REVIEW_THRESHOLD
        or store.consistency.status == "inconsistent"
    ):
        details = store.consistency.issues or store.fraud.signals
        detail_text = "; ".join(details) if details else "elevated risk threshold"
        return (
            "fraud_review",
            "needs_human_review",
            all_ids,
            (
                f"Routed to fraud review (fraud_score={store.fraud.score:.2f}, "
                f"consistency={store.consistency.status}): {detail_text}."
            ),
        )

    excluded_items = [item for item in store.evidences if _is_excluded_damage(item)]
    if excluded_items:
        c02_contract_ids = [
            item.evidence_id
            for item in store.evidences
            if item.source_type == "contract"
            and str(item.attributes.get("clause_id", "")).upper() == "C-02"
        ]
        excluded_ids = list(
            dict.fromkeys([*(item.evidence_id for item in excluded_items), *c02_contract_ids])
        )
        return (
            "not_covered",
            None,
            excluded_ids,
            "Claim declined due to excluded mechanical failure / non-covered cause (C-02).",
        )

    if _has_missing_evidence(store):
        issues_text = (
            "; ".join(store.consistency.issues)
            if store.consistency.issues
            else "missing required repair estimate or ambiguous evidence"
        )
        return (
            "human_review",
            "needs_human_review",
            all_ids,
            f"Routed to human review under evidence requirements (C-03): {issues_text}.",
        )

    return (
        "covered",
        None,
        all_ids,
        (
            f"Claim covered with consistent evidence across {len(all_ids)} "
            f"evidence item(s) and low fraud risk (score={store.fraud.score:.2f})."
        ),
    )


def _render_template_letter(
    claim_id: str,
    decision: DecisionType,
    cited_ids: list[str],
    rationale: str,
) -> str:
    citations_str = ", ".join(cited_ids) if cited_ids else "none"
    return (
        f"Subject: Claim {claim_id} - Status Update\n\n"
        f"{_TEMPLATE_OPENINGS[decision]}\n"
        f"Summary: {rationale}\n"
        f"Referenced evidence: {citations_str}."
    )


async def _draft_customer_letter(
    store: EvidenceStore,
    decision: DecisionType,
    cited_ids: list[str],
    rationale: str,
    llm_client: OllamaClient,
) -> str:
    prompt = json.dumps(
        {
            "claim_id": store.claim_id,
            "decision": decision,
            "cited_evidence_ids": cited_ids,
            "rationale": rationale,
            "evidence_store": store.model_dump(exclude_none=True),
        },
        ensure_ascii=False,
    )
    try:
        parsed = await llm_client.chat_json(
            prompt,
            system=_LETTER_SYSTEM_PROMPT,
            format_schema=_DraftLetterPayload.model_json_schema(),
        )
        payload = _DraftLetterPayload.model_validate(parsed)
        return payload.draft_letter.strip()
    except (OllamaUnavailableError, ValidationError):
        return _render_template_letter(store.claim_id, decision, cited_ids, rationale)


def enforce_citation_gate(
    result: DecisionResult,
    store: EvidenceStore,
) -> DecisionResult:
    """Reject empty or fabricated citations by forcing human_review + citation_invalid."""
    ok, invalid_ids = validate_citations(result.cited_evidence_ids, store)
    if ok:
        return result

    invalid_note = (
        f"Invalid or missing citations: {invalid_ids}"
        if invalid_ids
        else "No evidence citations provided."
    )
    return result.model_copy(
        update={
            "decision": "human_review",
            "error_state": "citation_invalid",
            "rationale": f"{result.rationale} [Citation gate failed: {invalid_note}]",
        }
    )


async def adjudicate(
    store: EvidenceStore,
    llm_client: Optional[OllamaClient] = None,
) -> DecisionResult:
    """Adjudicate a claim using ONLY a validated EvidenceStore (Blind Arbiter)."""
    start = time.perf_counter()
    validate_against_contract(store)

    decision, error_state, cited_ids, rationale = _decide_route(store)
    client = llm_client or OllamaClient()
    draft_letter = await _draft_customer_letter(
        store, decision, cited_ids, rationale, client
    )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    result = DecisionResult(
        claim_id=store.claim_id,
        decision=decision,
        cited_evidence_ids=cited_ids,
        rationale=rationale,
        draft_letter=draft_letter,
        error_state=error_state,
        latency_ms=elapsed_ms,
    )
    return enforce_citation_gate(result, store)
