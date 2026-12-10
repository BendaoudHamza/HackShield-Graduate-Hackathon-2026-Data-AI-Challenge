"""Claim-form specialist: declarative fields become evidence.

Form values are entered by the claimant and taken at face value (confidence 1.0);
questioning them is the job of the consistency auditor and the fraud stage. Policy
facts resolved from the policy book are recorded as contract evidence with the
clause-independent coverage data the router needs.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.common import format_amount, json_number, unique_evidence_id
from vericlaim.contracts.claim import ClaimFolder
from vericlaim.contracts.evidence import Evidence, SourceType
from vericlaim.contracts.errors import ValidationIssue


class FormResult(BaseModel):
    """Evidence produced from the claim form."""

    model_config = ConfigDict(extra="forbid")

    evidence: list[Evidence] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)


def process_form(folder: ClaimFolder, taken: set[str]) -> FormResult:
    """Turn the claim form fields into evidence entries."""
    form = folder.form
    incident = form.incident
    items: list[Evidence] = []

    def add(
        base: str,
        claim: str,
        attributes: dict[str, object],
        source_ref: str,
        source_type: SourceType = SourceType.FORM,
        confidence: float = 1.0,
    ) -> None:
        evidence_id = unique_evidence_id(base, taken)
        taken.add(evidence_id)
        items.append(
            Evidence(
                evidence_id=evidence_id,
                source_type=source_type,
                source_ref=source_ref,
                claim=claim,
                confidence=confidence,
                attributes=attributes,
            )
        )

    add(
        "ev-form-incident-date",
        f"La date du sinistre declaree est le {incident.date.isoformat()}.",
        {"incident_date": incident.date.isoformat()},
        "claim.json#/incident/date",
    )
    if incident.type:
        add(
            "ev-form-incident-type",
            f"Le type de sinistre declare est {incident.type}.",
            {"incident_type": incident.type},
            "claim.json#/incident/type",
        )
    if incident.location:
        add(
            "ev-form-incident-location",
            f"Le lieu declare du sinistre est : {incident.location}.",
            {"location": incident.location},
            "claim.json#/incident/location",
        )
    if incident.description:
        add(
            "ev-form-incident-description",
            f"Description declaree du sinistre : {incident.description}",
            {"description": incident.description},
            "claim.json#/incident/description",
        )

    amount = form.amount_eur
    if amount is not None:
        add(
            "ev-form-estimated-amount",
            f"Le montant estime declare est de {format_amount(amount)} EUR.",
            {"amount_eur": json_number(amount)},
            "claim.json#/estimated_amount_eur",
        )

    if form.declared_at is not None:
        add(
            "ev-form-declared-at",
            f"Le sinistre a ete declare le {form.declared_at.isoformat()}.",
            {"declared_at": form.declared_at.isoformat()},
            "claim.json#/declared_at",
        )

    policy_id = form.effective_policy_id
    if policy_id:
        add(
            "ev-form-policy-reference",
            f"Le dossier refere la police {policy_id}.",
            {"policy_id": policy_id},
            "claim.json#/policy/policy_id",
        )

    policy = folder.policy
    if policy is not None:
        add(
            "ev-policy-effective-dates",
            (
                f"La police {policy.policy_id} est active du "
                f"{policy.effective_from.isoformat()} au "
                f"{policy.effective_to.isoformat()}."
            ),
            {
                "effective_from": policy.effective_from.isoformat(),
                "effective_to": policy.effective_to.isoformat(),
            },
            f"policies.json#{policy.policy_id}",
            source_type=SourceType.CONTRACT,
            confidence=0.99,
        )
        add(
            "ev-policy-coverage",
            (
                f"La police {policy.policy_id} couvre les garanties : "
                f"{', '.join(policy.coverage)}."
            ),
            {"coverage": list(policy.coverage)},
            f"policies.json#{policy.policy_id}#coverage",
            source_type=SourceType.CONTRACT,
            confidence=0.99,
        )
        add(
            "ev-policy-deductible",
            (
                "La franchise applicable est de "
                f"{format_amount(policy.deductible_eur)} EUR."
            ),
            {"deductible_eur": json_number(policy.deductible_eur)},
            f"policies.json#{policy.policy_id}#deductible",
            source_type=SourceType.CONTRACT,
            confidence=0.99,
        )
    elif form.policy is not None:
        inline = form.policy
        if inline.deductible_eur is not None:
            add(
                "ev-policy-deductible",
                (
                    "La franchise declaree dans le dossier est de "
                    f"{format_amount(inline.deductible_eur)} EUR."
                ),
                {"deductible_eur": json_number(inline.deductible_eur)},
                "claim.json#/policy/deductible_eur",
                source_type=SourceType.CONTRACT,
                confidence=0.9,
            )
        if inline.coverage:
            add(
                "ev-policy-coverage",
                (
                    "La garantie declaree dans le dossier est : "
                    f"{inline.coverage}."
                ),
                {"coverage": [inline.coverage]},
                "claim.json#/policy/coverage",
                source_type=SourceType.CONTRACT,
                confidence=0.9,
            )

    return FormResult(evidence=items)
