"""Blind Arbiter: adjudicates claims strictly from a validated EvidenceStore."""

from __future__ import annotations

import json
import re
import time
from typing import Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from backend.reasoning.citation_validator import validate_citations
from backend.reasoning.consistency_and_fraud import FRAUD_REVIEW_THRESHOLD
from backend.reasoning.llm_client import OllamaClient, OllamaUnavailableError
from backend.schemas import (
    DecisionResult,
    DecisionType,
    ErrorState,
    EvidenceItem,
    EvidenceStore,
    LetterSource,
    RouteType,
    validate_against_contract,
)
from backend.utils import is_finite_number

_NEGATED_MECHANICAL_RE = re.compile(
    r"\b(?:not|no|neither|sans)\s+(?:a\s+|an\s+)?mechanical[\s_-]+failure\b"
)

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

_ROUTE_BY_DECISION: dict[DecisionType, RouteType] = {
    "covered": "automatic",
    "not_covered": "automatic",
    "human_review": "human_review",
    "fraud_review": "fraud_review",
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
    if _NEGATED_MECHANICAL_RE.search(claim_lower):
        return False
    return "mechanical failure" in claim_lower or "mechanical_failure" in claim_lower


def _clause_id(item: EvidenceItem) -> str:
    return str(item.attributes.get("clause_id", "")).upper()


def _is_policy_item(item: EvidenceItem) -> bool:
    return item.source_type == "contract" and item.evidence_id.startswith("ev-policy-")


def _has_missing_evidence(store: EvidenceStore) -> bool:
    if store.consistency.status == "ambiguous":
        return True
    if any(item.attributes.get("missing_evidence") for item in store.evidences):
        return True
    if any("missing" in issue.lower() for issue in store.consistency.issues):
        return True
    source_types = {item.source_type for item in store.evidences}
    return "pdf" not in source_types or "image" not in source_types


def _select_citations(
    store: EvidenceStore,
    decision: DecisionType,
    *,
    excluded_items: list[EvidenceItem],
    policy_items: list[EvidenceItem],
) -> list[str]:
    fact_ids = [
        item.evidence_id
        for item in store.evidences
        if item.source_type in ("form", "image", "pdf", "audio")
    ]
    policy_ids = [item.evidence_id for item in policy_items]
    contract_clauses = [
        item
        for item in store.evidences
        if item.source_type == "contract" and not _is_policy_item(item)
    ]

    if decision == "covered":
        allowed_clauses = {"C-01", "C-05"}
        clause_ids = [
            c.evidence_id for c in contract_clauses if _clause_id(c) in allowed_clauses
        ]
        selected = [*fact_ids, *policy_ids, *clause_ids]
    elif decision == "fraud_review":
        allowed_clauses = {"C-01", "C-04"}
        clause_ids = [
            c.evidence_id for c in contract_clauses if _clause_id(c) in allowed_clauses
        ]
        selected = [*fact_ids, *policy_ids, *clause_ids]
    elif decision == "human_review":
        allowed_clauses = {"C-03"}
        if store.fraud.signals:
            allowed_clauses.add("C-04")
        clause_ids = [
            c.evidence_id for c in contract_clauses if _clause_id(c) in allowed_clauses
        ]
        selected = [*fact_ids, *policy_ids, *clause_ids]
    else:  # not_covered
        form_ids = [
            item.evidence_id for item in store.evidences if item.source_type == "form"
        ]
        excl_ids = [item.evidence_id for item in excluded_items]
        target_clause = "C-02" if excluded_items else "C-01"
        clause_ids = [
            c.evidence_id for c in contract_clauses if _clause_id(c) == target_clause
        ]
        selected = [*form_ids, *excl_ids, *policy_ids, *clause_ids]

    return list(dict.fromkeys(selected))


def _compute_eligible_amount(
    store: EvidenceStore,
    policy_items: list[EvidenceItem],
) -> Optional[float]:
    pdf_amounts = [
        float(item.attributes["amount_eur"])
        for item in store.evidences
        if item.source_type == "pdf"
        and is_finite_number(item.attributes.get("amount_eur"))
    ]
    if not pdf_amounts:
        return None
    estimate_eur = pdf_amounts[0]
    deductible_eur = 0.0
    if policy_items:
        raw_ded = policy_items[0].attributes.get("deductible_eur")
        if is_finite_number(raw_ded) and float(raw_ded) >= 0.0:
            deductible_eur = float(raw_ded)
    return round(max(0.0, estimate_eur - deductible_eur), 2)


def _compute_confidence(
    store: EvidenceStore,
    cited_ids: list[str],
    decision: DecisionType,
) -> float:
    by_id = {item.evidence_id: item.confidence for item in store.evidences}
    confs = [by_id[cid] for cid in cited_ids if cid in by_id]
    base = sum(confs) / len(confs) if confs else 0.0
    if decision == "human_review":
        base = min(base, 0.65)
    elif decision == "fraud_review":
        base = min(base, 0.75)
    return round(min(max(base, 0.0), 1.0), 4)


def _decide_route(
    store: EvidenceStore,
) -> tuple[DecisionType, Optional[ErrorState], list[str], str, Optional[float]]:
    excluded_items = [item for item in store.evidences if _is_excluded_damage(item)]
    policy_items = [item for item in store.evidences if _is_policy_item(item)]

    if (
        store.fraud.score >= FRAUD_REVIEW_THRESHOLD
        or store.consistency.status == "inconsistent"
    ):
        details = store.consistency.issues or store.fraud.signals
        detail_text = "; ".join(details) if details else "elevated risk threshold"
        cited = _select_citations(
            store, "fraud_review", excluded_items=excluded_items, policy_items=policy_items
        )
        return (
            "fraud_review",
            "needs_human_review",
            cited,
            (
                f"Routed to fraud review (fraud_score={store.fraud.score:.2f}, "
                f"consistency={store.consistency.status}): {detail_text}."
            ),
            None,
        )

    if excluded_items:
        cited = _select_citations(
            store, "not_covered", excluded_items=excluded_items, policy_items=policy_items
        )
        return (
            "not_covered",
            None,
            cited,
            "Claim declined due to excluded mechanical failure / non-covered cause (C-02).",
            None,
        )

    for pol in policy_items:
        attrs = pol.attributes
        if attrs.get("is_found") is False:
            cited = _select_citations(
                store, "human_review", excluded_items=[], policy_items=policy_items
            )
            return (
                "human_review",
                "needs_human_review",
                cited,
                f"Policy {attrs.get('policy_id') or 'unspecified'} not found; routed to human review.",
                None,
            )
        if attrs.get("is_active") is False:
            cited = _select_citations(
                store, "not_covered", excluded_items=[], policy_items=policy_items
            )
            return (
                "not_covered",
                None,
                cited,
                f"Claim declined: policy {attrs.get('policy_id')} was not active on incident date (C-01).",
                None,
            )
        if attrs.get("covers_damage_type") is None:
            cited = _select_citations(
                store, "human_review", excluded_items=[], policy_items=policy_items
            )
            return (
                "human_review",
                "needs_human_review",
                cited,
                f"Policy {attrs.get('policy_id')} coverage for this damage type is indeterminate; routed to human review.",
                None,
            )
        if attrs.get("covers_damage_type") is False:
            cited = _select_citations(
                store, "not_covered", excluded_items=[], policy_items=policy_items
            )
            return (
                "not_covered",
                None,
                cited,
                f"Claim declined: policy {attrs.get('policy_id')} does not cover this damage type (C-01).",
                None,
            )

    if _has_missing_evidence(store):
        issues_text = (
            "; ".join(store.consistency.issues)
            if store.consistency.issues
            else "missing required repair estimate or visual evidence"
        )
        cited = _select_citations(
            store, "human_review", excluded_items=[], policy_items=policy_items
        )
        return (
            "human_review",
            "needs_human_review",
            cited,
            f"Routed to human review under evidence requirements (C-03): {issues_text}.",
            None,
        )

    cited = _select_citations(
        store, "covered", excluded_items=[], policy_items=policy_items
    )
    eligible_amount = _compute_eligible_amount(store, policy_items)
    amount_note = (
        f" Eligible payout after deductible: {eligible_amount:.2f} EUR."
        if eligible_amount is not None
        else ""
    )
    return (
        "covered",
        None,
        cited,
        (
            f"Claim covered with consistent evidence across {len(cited)} "
            f"evidence item(s) and low fraud risk (score={store.fraud.score:.2f}).{amount_note}"
        ),
        eligible_amount,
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
) -> tuple[str, LetterSource]:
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
        return payload.draft_letter, "llm"
    except (OllamaUnavailableError, ValidationError):
        return (
            _render_template_letter(store.claim_id, decision, cited_ids, rationale),
            "template_fallback",
        )


def enforce_citation_gate(
    result: DecisionResult,
    store: EvidenceStore,
) -> DecisionResult:
    """Reject empty or fabricated citations in citations or draft_letter."""
    ok, invalid_ids = validate_citations(
        result.cited_evidence_ids, store, draft_letter=result.draft_letter
    )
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
            "route": "human_review",
            "needs_human_review": True,
            "eligible_amount_eur": None,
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

    decision, error_state, cited_ids, rationale, eligible_amount = _decide_route(store)
    client = llm_client or OllamaClient()
    draft_letter, letter_source = await _draft_customer_letter(
        store, decision, cited_ids, rationale, client
    )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    route = _ROUTE_BY_DECISION[decision]
    confidence = _compute_confidence(store, cited_ids, decision)

    result = DecisionResult(
        claim_id=store.claim_id,
        decision=decision,
        route=route,
        confidence=confidence,
        fraud_score=store.fraud.score,
        fraud_signals=list(store.fraud.signals),
        eligible_amount_eur=eligible_amount,
        needs_human_review=decision in ("human_review", "fraud_review"),
        cited_evidence_ids=cited_ids,
        rationale=rationale,
        draft_letter=draft_letter,
        letter_source=letter_source,
        error_state=error_state,
        latency_ms=elapsed_ms,
    )
    return enforce_citation_gate(result, store)
