"""Form/Policy agent: turn the normalised claim form and policy record into evidences.

One fact per evidence, deterministic ids (``docs/contracts.md``). The agent only
states facts and absences; it never decides coverage (e.g. "policy active on
the incident date" is a coverage rule, not a form fact).
"""

from __future__ import annotations

from typing import Any

from vericlaim.agents.common import CONFIDENCE_FORM, CONFIDENCE_MISSING, require_processable, slug
from vericlaim.models.claim import Claim, ClaimPolicyRef, Policy
from vericlaim.models.evidence import Evidence, EvidenceStatus, SourceType
from vericlaim.models.intake import IntakeResult

POLICY_REGISTRY_REF = "policy-registry"  # source_ref prefix for facts from policies.json


def _pointer(intake: IntakeResult, *candidates: tuple[str, ...]) -> str:
    """Source reference to the field in the *original* claim JSON (layouts differ).

    Picks the first candidate path that exists in ``intake.raw``.
    """
    raw: Any = intake.raw
    chosen = candidates[0]
    for path in candidates:
        node = raw
        try:
            for key in path:
                node = node[key]
        except (KeyError, TypeError):
            continue
        chosen = path
        break
    base = intake.source_ref
    sep = "/" if "#" in base else "#/"
    return base + sep + "/".join(chosen)


def _form(evidence_id: str, claim_text: str, source_ref: str, **attributes: Any) -> Evidence:
    return Evidence(evidence_id=evidence_id, source_type=SourceType.FORM, source_ref=source_ref,
                    claim=claim_text, confidence=CONFIDENCE_FORM, attributes=attributes)


def _missing(evidence_id: str, claim_text: str, source_ref: str, missing: str) -> Evidence:
    return Evidence(evidence_id=evidence_id, source_type=SourceType.FORM, source_ref=source_ref,
                    claim=claim_text, confidence=CONFIDENCE_MISSING,
                    attributes={"status": EvidenceStatus.MISSING.value, "missing": missing})


def _claim_facts(intake: IntakeResult, claim: Claim) -> list[Evidence]:
    incident = claim.incident
    facts = [
        _form("ev-form-incident-date", f"The declared incident date is {incident.date.isoformat()}.",
              _pointer(intake, ("incident", "date")), incident_date=incident.date.isoformat()),
    ]
    if incident.type is not None:
        facts.append(_form("ev-form-incident-type", f"The declared incident type is '{incident.type}'.",
                           _pointer(intake, ("incident", "type")), incident_type=incident.type))
    else:
        facts.append(_missing("ev-form-missing-incident-type", "The claim form does not state an incident type.",
                              _pointer(intake, ("incident", "type")), "incident_type"))
    if incident.description.strip():
        facts.append(_form("ev-form-description", f"The declared incident description is: \"{incident.description}\"",
                           _pointer(intake, ("incident", "description")), description=incident.description))
    facts.append(_form("ev-form-declared-amount",
                       f"The declared estimated damage amount is {claim.estimated_amount_eur:g} EUR.",
                       _pointer(intake, ("estimated_amount_eur",), ("incident", "estimated_amount_eur")),
                       amount_eur=claim.estimated_amount_eur))
    if incident.location:
        facts.append(_form("ev-form-incident-location", f"The declared incident location is '{incident.location}'.",
                           _pointer(intake, ("incident", "location")), location=incident.location))
    if claim.declared_at is not None:
        facts.append(_form("ev-form-declared-at", f"The claim was declared at {claim.declared_at.isoformat()}.",
                           _pointer(intake, ("declared_at",)), declared_at=claim.declared_at.isoformat()))
    if claim.reported_by:
        facts.append(_form("ev-form-reported-by", f"The claim was reported by '{claim.reported_by}'.",
                           _pointer(intake, ("reported_by",)), reported_by=claim.reported_by))
    return facts


def _missing_items(intake: IntakeResult) -> list[Evidence]:
    """One explicit record per required item intake found missing (clause C-03)."""
    labels = {"description": "incident description", "damage_photo": "damage photo", "repair_estimate": "repair estimate"}
    return [
        _missing(f"ev-form-missing-{slug(item.value)}",
                 f"No usable {labels.get(item.value, item.value.replace('_', ' '))} was provided with the claim.",
                 _pointer(intake, ("attachments",)) if item.value != "description"
                 else _pointer(intake, ("incident", "description")),
                 item.value)
        for item in intake.missing
    ]


def _registry_policy_facts(policy: Policy) -> list[Evidence]:
    ref = f"{POLICY_REGISTRY_REF}#{policy.policy_id}"

    def fact(subject: str, text: str, field: str, **attributes: Any) -> Evidence:
        return Evidence(evidence_id=f"ev-policy-{subject}", source_type=SourceType.CONTRACT,
                        source_ref=f"{ref}/{field}", claim=text, confidence=CONFIDENCE_FORM,
                        attributes={"policy_id": policy.policy_id, **attributes})

    facts = [fact("reference", f"The claim is attached to policy {policy.policy_id}.", "policy_id")]
    if policy.product:
        facts.append(fact("product", f"Policy {policy.policy_id} is product '{policy.product}'.", "product",
                          product=policy.product))
    facts += [
        fact("effective-from", f"Policy {policy.policy_id} is effective from {policy.effective_from.isoformat()}.",
             "effective_from", effective_from=policy.effective_from.isoformat()),
        fact("effective-to", f"Policy {policy.policy_id} is effective until {policy.effective_to.isoformat()}.",
             "effective_to", effective_to=policy.effective_to.isoformat()),
        fact("coverage", f"Policy {policy.policy_id} lists the guarantees: {', '.join(policy.coverage) or 'none'}.",
             "coverage", coverage=list(policy.coverage)),
        fact("deductible", f"Policy {policy.policy_id} has a deductible of {policy.deductible_eur:g} EUR.",
             "deductible_eur", deductible_eur=policy.deductible_eur),
    ]
    return facts


def _embedded_policy_facts(intake: IntakeResult, embedded: ClaimPolicyRef) -> list[Evidence]:
    """Policy facts stated in the claim form itself (sample layout). Effective dates are never invented."""
    facts = [_form("ev-policy-reference", f"The claim form names policy {embedded.policy_id}.",
                   _pointer(intake, ("policy", "policy_id")), policy_id=embedded.policy_id)]
    if embedded.coverage:
        facts.append(_form("ev-policy-coverage",
                           f"The claim form states the guarantees: {', '.join(embedded.coverage)}.",
                           _pointer(intake, ("policy", "coverage")), policy_id=embedded.policy_id,
                           coverage=list(embedded.coverage)))
    if embedded.deductible_eur is not None:
        facts.append(_form("ev-policy-deductible",
                           f"The claim form states a deductible of {embedded.deductible_eur:g} EUR.",
                           _pointer(intake, ("policy", "deductible_eur")), policy_id=embedded.policy_id,
                           deductible_eur=embedded.deductible_eur))
    facts.append(_missing("ev-policy-missing-effective-period",
                          f"The effective dates of policy {embedded.policy_id} are not available "
                          "(policy not found in the registry).",
                          _pointer(intake, ("policy",)), "policy_effective_period"))
    return facts


def _policy_facts(intake: IntakeResult, claim: Claim) -> list[Evidence]:
    if intake.policy is not None:
        facts = _registry_policy_facts(intake.policy)
        embedded = claim.policy
        # Keep a contradicting claimant-stated deductible as its own fact; do not resolve it here.
        if embedded and embedded.deductible_eur is not None and embedded.deductible_eur != intake.policy.deductible_eur:
            facts.append(_form("ev-form-policy-deductible",
                               f"The claim form states a deductible of {embedded.deductible_eur:g} EUR.",
                               _pointer(intake, ("policy", "deductible_eur")),
                               policy_id=embedded.policy_id, deductible_eur=embedded.deductible_eur))
        return facts
    if claim.policy is not None:
        return _embedded_policy_facts(intake, claim.policy)
    return []  # unreachable for a processable intake: intake rejects an unknown policy


def run(intake: IntakeResult) -> list[Evidence]:
    """Extract claim-form facts, policy facts and explicit missing-item records.

    Raises ``IntakeNotProcessableError`` if ``intake.can_proceed`` is false.
    """
    require_processable(intake)
    claim = intake.claim
    return _claim_facts(intake, claim) + _missing_items(intake) + _policy_facts(intake, claim)
