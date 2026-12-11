"""Adapt extracted observations to the reasoning contracts without changing their provenance."""

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from app.schemas.claim import Claim
from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.classification import SemanticCategory
from app.schemas.evidence import Evidence
from app.services.evidence_facts import parse_date, parse_money


class DuplicateEvidenceError(ValueError):
    """Two different observations reuse one identifier in a claim."""


_NO_COLLISION = re.compile(
    r"(?:(?:engine|mechanical|motor|transmission|gearbox) failure without (?:a )?collision"
    r"|no collision(?: was reported)?|(?:panne mécanique|panne moteur) sans collision)[.!]?",
    re.IGNORECASE,
)
_STATED_SIDE = re.compile(
    r"(?:a )?(front|rear|left|right|lateral)(?:[- ]side)? (?:impact|collision)"
    r"(?: while parking| at (?:low|high) speed)?[.!]?",
    re.IGNORECASE,
)


def adapt_evidence(
    claim: Claim,
    evidence: Iterable[Evidence],
    *,
    document_categories: Mapping[str, SemanticCategory] | None = None,
) -> ClaimEvidenceInput:
    """Return validated, unique observations in their original extraction order.

    Evidence identifiers are scoped by claim. Repeated identical observations
    are idempotent. Different observations sharing an identifier invalidate the
    handoff because a citation could no longer identify its source uniquely.
    """
    categories = document_categories or {}
    seen: dict[str, str] = {}
    adapted: list[dict[str, Any]] = []
    for item in evidence:
        payload = item.model_dump(mode="python")
        # Revalidate at the handoff, including the strict JSON attribute rules.
        item = Evidence.model_validate(payload)
        fingerprint = json.dumps(payload, sort_keys=True, allow_nan=False, ensure_ascii=True)
        if item.evidence_id in seen:
            if seen[item.evidence_id] != fingerprint:
                raise DuplicateEvidenceError("Different observations share an evidence identifier")
            continue
        seen[item.evidence_id] = fingerprint

        attributes = payload.get("attributes")
        if attributes is not None:
            if item.source_type == "form":
                _adapt_form(attributes)
            elif item.source_type in {"pdf", "image"} and item.source_ref:
                source, _, anchor = item.source_ref.rpartition("#")
                if categories.get(source) == SemanticCategory.REPAIR_ESTIMATE:
                    _adapt_estimate(attributes, anchor)
        adapted.append(payload)

    return ClaimEvidenceInput.model_validate({
        "claim_id": claim.claim_id,
        "domain": claim.domain,
        "evidences": adapted,
    })


def _add_alias(attributes: dict[str, Any], key: str, value: Any) -> None:
    if key not in attributes:
        attributes[key] = value
        return
    existing = attributes[key]
    if existing != value or isinstance(existing, bool) != isinstance(value, bool):
        raise ValueError(f"A reasoning field conflicts with the original {key} attribute")


def _adapt_form(attributes: dict[str, Any]) -> None:
    if "amount_eur" in attributes and attributes.get("currency", "EUR") == "EUR":
        _add_alias(attributes, "estimated_amount_eur", attributes["amount_eur"])
    if attributes.get("incident_type") == "collision":
        _add_alias(attributes, "collision_reported", True)
    description = attributes.get("incident_description")
    if not isinstance(description, str):
        return
    description = " ".join(description.split())
    if _NO_COLLISION.fullmatch(description):
        _add_alias(attributes, "collision_reported", False)
    side = _STATED_SIDE.fullmatch(description)
    if side:
        _add_alias(attributes, "damage_side", side[1].lower())


def _adapt_estimate(attributes: dict[str, Any], anchor: str) -> None:
    if attributes.get("grounding") != "verified":
        return
    if anchor == "document_date" and parse_date(attributes.get("document_date")) is not None:
        _add_alias(attributes, "estimate_date", attributes["document_date"])
    if (
        anchor == "total_amount"
        and attributes.get("currency") == "EUR"
        and attributes.get("amount_semantics") == "including_tax"
        and parse_money(attributes.get("amount")) is not None
    ):
        _add_alias(attributes, "amount_eur", attributes["amount"])
