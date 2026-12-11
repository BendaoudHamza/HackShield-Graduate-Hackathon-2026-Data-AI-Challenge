"""Deterministic extraction of claimant-declared facts from a validated claim."""

import math
from typing import Any

from app.schemas.claim import Claim
from app.schemas.evidence import Evidence


def extract_form_evidence(claim: Claim) -> list[Evidence]:
    """Return form evidence for relevant declarations in the canonical Claim DTO.

    References point to canonical DTO fields, not necessarily to their locations
    in the original source JSON. Confidence describes extraction fidelity only.
    """
    evidence: list[Evidence] = []

    def add(field: str, identifier: str, statement: str, attributes: dict[str, Any]) -> None:
        evidence.append(
            Evidence(
                evidence_id=f"ev-form-{identifier}",
                source_type="form",
                source_ref=f"claim:{claim.claim_id}#/{field}",
                claim=statement,
                confidence=1.0,
                attributes=attributes,
            )
        )

    incident_prefix = "incident/"
    incident_date = claim.incident.date.isoformat()
    add(
        f"{incident_prefix}date",
        "incident-date",
        f"The claimant declares that the incident occurred on {incident_date}.",
        {"incident_date": incident_date},
    )

    optional_incident = (
        (
            "type",
            "incident-type",
            "incident_type",
            "The claimant declares the incident type",
        ),
        (
            "description",
            "incident-description",
            "incident_description",
            "The claimant describes the incident as",
        ),
        (
            "location",
            "incident-location",
            "incident_location",
            "The claimant declares the incident location",
        ),
    )
    for field, identifier, attribute, wording in optional_incident:
        value = getattr(claim.incident, field)
        if value is not None and value.strip():
            add(
                f"{incident_prefix}{field}",
                identifier,
                f'{wording} "{value}".',
                {attribute: value},
            )

    amount = claim.estimated_amount_eur
    amount_text = str(amount)
    if amount_text.endswith(".0"):
        amount_text = amount_text[:-2]
    add(
        "estimated_amount_eur",
        "estimated-amount",
        f"The claimant declares an estimated damage amount of {amount_text} EUR.",
        {"amount_eur": amount, "currency": "EUR"},
    )
    add(
        "policy_id",
        "policy-id",
        f"The claimant references policy {claim.policy_id}.",
        {"policy_id": claim.policy_id},
    )

    if claim.declared_at is not None:
        declared_at = claim.declared_at.isoformat()
        add(
            "declared_at",
            "declared-at",
            f"The claim form records a declaration timestamp of {declared_at}.",
            {"declared_at": declared_at},
        )
    if claim.reported_by is not None and claim.reported_by.strip():
        add(
            "reported_by",
            "reported-by",
            f'The claim form identifies the reporter as "{claim.reported_by}".',
            {"reported_by": claim.reported_by},
        )

    policy = claim.policy or {}
    coverage = policy.get("coverage")
    if isinstance(coverage, str) and coverage.strip():
        add(
            "policy/coverage",
            "policy-coverage",
            f'The claim form declares the coverage as "{coverage}".',
            {"coverage": coverage},
        )

    deductible = policy.get("deductible_eur")
    if (
        isinstance(deductible, (int, float))
        and not isinstance(deductible, bool)
        and (not isinstance(deductible, float) or math.isfinite(deductible))
    ):
        add(
            "policy/deductible_eur",
            "policy-deductible",
            f"The claim form declares a policy deductible of {deductible} EUR.",
            {"deductible_eur": deductible, "currency": "EUR"},
        )

    return evidence
