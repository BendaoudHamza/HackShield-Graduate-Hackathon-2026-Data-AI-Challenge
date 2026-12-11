"""Form + policy extractor (owner: AI). Turns structured inputs into evidences."""
from __future__ import annotations

from ..schemas import ClaimInput, Evidence, Policy


def extract_form(claim: ClaimInput, policy: Policy) -> list[Evidence]:
    ref = f"claims.json#{claim.claim_id}"
    pref = f"policies.json#{policy.policy_id}"
    return [
        Evidence(evidence_id="ev-form-incident-date", source_type="form", source_ref=f"{ref}/incident/date",
                 claim=f"La date du sinistre declaree est le {claim.incident.date.isoformat()}.",
                 confidence=1.0, attributes={"incident_date": claim.incident.date.isoformat()}),
        Evidence(evidence_id="ev-form-incident-type", source_type="form", source_ref=f"{ref}/incident/type",
                 claim=f"Le type de sinistre declare est '{claim.incident.type}'.",
                 confidence=1.0, attributes={"incident_type": claim.incident.type}),
        Evidence(evidence_id="ev-form-declared-amount", source_type="form", source_ref=f"{ref}/estimated_amount_eur",
                 claim=f"Le montant estime declare est de {claim.estimated_amount_eur:g} EUR.",
                 confidence=1.0, attributes={"amount_eur": claim.estimated_amount_eur}),
        Evidence(evidence_id="ev-form-description", source_type="form", source_ref=f"{ref}/incident/description",
                 claim=f"Description declaree : {claim.incident.description or '(vide)'}",
                 confidence=1.0, attributes={"description": claim.incident.description}),
        Evidence(evidence_id="ev-policy-period", source_type="contract", source_ref=f"{pref}/effective",
                 claim=f"La police est active du {policy.effective_from} au {policy.effective_to}.",
                 confidence=1.0, attributes={"effective_from": policy.effective_from.isoformat(),
                                             "effective_to": policy.effective_to.isoformat()}),
        Evidence(evidence_id="ev-policy-coverage", source_type="contract", source_ref=f"{pref}/coverage",
                 claim=f"Garanties de la police : {', '.join(policy.coverage)}.",
                 confidence=1.0, attributes={"coverage": list(policy.coverage), "product": policy.product}),
        Evidence(evidence_id="ev-policy-deductible", source_type="contract", source_ref=f"{pref}/deductible_eur",
                 claim=f"La franchise de la police est de {policy.deductible_eur:g} EUR.",
                 confidence=1.0, attributes={"deductible_eur": policy.deductible_eur}),
    ]
