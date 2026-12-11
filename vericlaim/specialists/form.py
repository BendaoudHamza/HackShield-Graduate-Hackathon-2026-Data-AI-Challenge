"""Form agent: claim form fields and the policy record become evidence."""

from __future__ import annotations

from vericlaim.models import ClaimFile, Evidence, Policy, StageResult
from vericlaim.textnorm import severity_of, zone_tokens

from .base import AGENT_VERSION, SpecialistOutput

AGENT = f"form_agent@{AGENT_VERSION}"


def _ev(eid: str, ref: str, claim: str, attrs: dict, method: str = "form_field", conf: float = 1.0) -> Evidence:
    return Evidence(evidence_id=eid, source_type="form", source_ref=ref, claim=claim, confidence=conf,
                    attributes=attrs, produced_by=AGENT, method=method)


def run_form(claim: ClaimFile, policies: dict[str, Policy]) -> SpecialistOutput:
    src = "claim.json"
    inc = claim.incident
    evs = [
        _ev("ev-form-incident-date", f"{src}#/incident/date",
            f"The declared incident date is {inc.date.isoformat()}.", {"incident_date": inc.date.isoformat()}),
        _ev("ev-form-incident-type", f"{src}#/incident/type",
            f"The declared incident type is '{inc.type}'.", {"incident_type": inc.type}),
        _ev("ev-form-description", f"{src}#/incident/description",
            f"The claimant describes the incident as: \"{inc.description}\".",
            {"description": inc.description, "zones": sorted(zone_tokens(inc.description)),
             "severity": severity_of(inc.description), "has_description": bool(inc.description.strip())}),
        _ev("ev-form-attachments", f"{src}#/attachments",
            f"The claim lists {len(claim.attachments)} attachment(s).",
            {"attachments": [{"attachment_id": a.attachment_id, "path": a.path, "detected_type": a.detected_type,
                              "exists": a.exists, "readable": a.readable, "sha256": a.sha256}
                             for a in claim.attachments]}),
    ]
    if claim.estimated_amount_eur is not None:
        evs.append(_ev("ev-form-estimated-amount", f"{src}#/estimated_amount_eur",
                       f"The claimant estimates the loss at {claim.estimated_amount_eur:g} EUR.",
                       {"amount_eur": claim.estimated_amount_eur}))
    if claim.declared_at is not None:
        evs.append(_ev("ev-form-declared-at", f"{src}#/declared_at",
                       f"The claim was declared on {claim.declared_at.date().isoformat()}.",
                       {"declared_at": claim.declared_at.isoformat()}))

    policy = policies.get(claim.policy_id)
    if policy is None:
        evs.append(_ev("ev-policy-not-found", f"policies.json#{claim.policy_id}",
                       f"Policy {claim.policy_id} was not found in the policy registry.",
                       {"policy_id": claim.policy_id, "found": False}, method="policy_record"))
        stage = StageResult(stage="form_agent", status="degraded", error_state="invalid_input",
                            message=f"policy {claim.policy_id} not found")
        return SpecialistOutput(stage, evs)

    pref = f"policies.json#{policy.policy_id}"
    evs += [
        _ev("ev-policy-period", f"{pref}/effective_from..effective_to",
            f"Policy {policy.policy_id} is effective from {policy.effective_from} to {policy.effective_to}.",
            {"policy_id": policy.policy_id, "effective_from": policy.effective_from.isoformat(),
             "effective_to": policy.effective_to.isoformat()}, method="policy_record"),
        _ev("ev-policy-coverage", f"{pref}/coverage",
            f"Policy {policy.policy_id} ({policy.product}) covers: {', '.join(policy.coverage) or 'nothing'}.",
            {"policy_id": policy.policy_id, "coverage": list(policy.coverage), "product": policy.product},
            method="policy_record"),
        _ev("ev-policy-deductible", f"{pref}/deductible_eur",
            f"The policy deductible is {policy.deductible_eur:g} EUR.",
            {"policy_id": policy.policy_id, "deductible_eur": policy.deductible_eur}, method="policy_record"),
    ]
    return SpecialistOutput(StageResult(stage="form_agent", status="ok", message="form and policy read"), evs)
