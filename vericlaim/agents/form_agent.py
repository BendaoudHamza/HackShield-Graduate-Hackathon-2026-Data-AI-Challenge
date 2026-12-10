"""Form agent: turns the claim form and the policy record into Evidence (deterministic, no model)."""
from __future__ import annotations

from vericlaim.models import Evidence

# Checked in order: "portiere avant gauche" must give left_side, not front.
ZONE_WORDS = [("left_side", ("gauche", "left")), ("right_side", ("droit", "right")),
              ("rear", ("arriere", "rear", "back")), ("front", ("avant", "front"))]


def zone_of(text: str) -> str:
    """Map a free-text damage location (French or English) to a canonical zone."""
    t = text.lower()
    return next((zone for zone, words in ZONE_WORDS if any(w in t for w in words)), "unknown")


def run(claim: dict, policy: dict) -> list[Evidence]:
    inc, pid = claim["incident"], policy["policy_id"]
    desc = (inc.get("description") or "").strip()
    form = [
        ("incident-date", "incident/date", f"The declared incident date is {inc['date']}.",
         {"incident_date": inc["date"]}),
        ("incident-type", "incident/type", f"The declared incident type is {inc['type']}.",
         {"incident_type": inc["type"]}),
        ("description", "incident/description",
         f"The incident description says: \"{desc}\"" if desc else "No incident description was provided.",
         {"description": desc, "damaged_area": zone_of(desc)}),
        ("declared-amount", "estimated_amount_eur", f"The declared amount is {claim['estimated_amount_eur']} EUR.",
         {"amount_eur": claim["estimated_amount_eur"]}),
    ]
    policy_ev = [
        ("period", f"The policy runs from {policy['effective_from']} to {policy['effective_to']}.",
         {"effective_from": policy["effective_from"], "effective_to": policy["effective_to"]}),
        ("coverage", f"The policy covers: {', '.join(policy['coverage'])}.", {"coverage": policy["coverage"]}),
        ("deductible", f"The policy deductible is {policy['deductible_eur']} EUR.",
         {"deductible_eur": policy["deductible_eur"]}),
    ]
    return [Evidence(evidence_id=f"ev-form-{k}", source_type="form", source_ref=f"claims.json#{claim['claim_id']}/{ref}",
                     claim=text, confidence=1.0, attributes=attrs) for k, ref, text, attrs in form] + \
           [Evidence(evidence_id=f"ev-policy-{k}", source_type="contract", source_ref=f"policies.json#{pid}",
                     claim=text, confidence=1.0, attributes=attrs) for k, text, attrs in policy_ev]
