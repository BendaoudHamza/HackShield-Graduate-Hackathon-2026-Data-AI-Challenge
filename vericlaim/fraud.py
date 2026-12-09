"""Explainable fraud-risk rules computed from structured evidences only.

    assess_fraud(facts: list[dict]) -> dict

The score is ``min(0.95, 0.1 + sum of the weights of the fired rules)``.
Each fired rule gives a sentence a claims handler can check and the
evidence ids behind it. Clause C-04 applies: a signal is never, by itself,
proof of fraud; a score above the review threshold only sends the claim to
a fraud review.

Rules and weights
-----------------
=========================  ======  ===========================================
rule                       weight  fires when
=========================  ======  ===========================================
estimate_before_incident   0.4     the repair estimate predates the incident
amount_gap                 0.4     declared amount and estimate differ by more
                                   than 500 EUR and more than 25 % (a declared
                                   amount of 0 means "not given" and never fires)
zone_mismatch              0.4     the estimate repairs a zone incompatible
                                   with the declared description
recent_policy              0.2     the policy started less than 30 days before
                                   the incident (weak: never enough alone)
=========================  ======  ===========================================

The weights are fixed by hand so that any single contradiction reaches the
review threshold of 0.5 and the weak signal does not. The threshold itself is
checked on a separate tuning set by ``tools/fraud_benchmark.py``.
Image anomalies are deliberately not fraud signals (see image_consistency).
"""

from datetime import date

from .image_consistency import zone_of, zones_compatible


BASE_SCORE = 0.1
MAX_SCORE = 0.95
RECENT_POLICY_DAYS = 30
WEIGHTS = {
    "estimate_before_incident": 0.4,
    "amount_gap": 0.4,
    "zone_mismatch": 0.4,
    "recent_policy": 0.2,
}
CONTRADICTIONS = {"estimate_before_incident", "amount_gap", "zone_mismatch"}


def assess_fraud(facts):
    """Return score, signals, rule details and consistency issues.

    Expects ev-form-incident, ev-form-estimated-amount and ev-doc-repair-estimate;
    ev-policy-terms is optional. Signals only count for collision claims.
    """
    by_id = {fact["evidence_id"]: fact["attributes"] for fact in facts}
    incident = by_id["ev-form-incident"]
    estimate = by_id["ev-doc-repair-estimate"]
    declared_amount = by_id["ev-form-estimated-amount"]["amount_eur"]
    policy = by_id.get("ev-policy-terms", {})

    rules = []

    def rule(rule_id, fired, reason, evidence_ids):
        rules.append({
            "rule_id": rule_id,
            "weight": WEIGHTS[rule_id],
            "fired": bool(fired),
            "reason": reason if fired else None,
            "evidence_ids": evidence_ids,
        })

    rule(
        "estimate_before_incident",
        estimate["estimate_date"] < incident["incident_date"],
        "Le devis est antérieur au sinistre déclaré "
        f"(devis du {_day(estimate['estimate_date'])}, sinistre du {_day(incident['incident_date'])}).",
        ["ev-doc-repair-estimate", "ev-form-incident"],
    )

    # A declared amount of 0 means "not given yet", not a contradiction with the estimate.
    gap = abs(declared_amount - estimate["amount_eur"])
    rule(
        "amount_gap",
        declared_amount > 0 and gap > max(500, estimate["amount_eur"] * 0.25),
        "Le montant déclaré présente un écart important avec le devis "
        f"({_eur(declared_amount)} déclarés, {_eur(estimate['amount_eur'])} au devis).",
        ["ev-form-estimated-amount", "ev-doc-repair-estimate"],
    )

    description = incident.get("description")
    estimate_zone = estimate.get("damage_zone")
    declared_areas = zone_of(description) if description else set()
    estimate_areas = zone_of(estimate_zone) if estimate_zone else set()
    rule(
        "zone_mismatch",
        declared_areas and estimate_areas and not zones_compatible(declared_areas, estimate_areas),
        f"La zone réparée sur le devis (« {estimate_zone} ») ne correspond pas à la "
        f"description du sinistre (« {description} »).",
        ["ev-doc-repair-estimate", "ev-form-incident"],
    )

    start = policy.get("effective_from")
    days = None
    if start:
        days = (date.fromisoformat(incident["incident_date"]) - date.fromisoformat(start)).days
    rule(
        "recent_policy",
        days is not None and 0 <= days < RECENT_POLICY_DAYS,
        f"La police a commencé {days} jours avant le sinistre.",
        ["ev-policy-terms", "ev-form-incident"],
    )

    fired = [r for r in rules if r["fired"]]
    counted = fired if incident.get("incident_type") == "collision" else []
    score = min(MAX_SCORE, BASE_SCORE + sum(r["weight"] for r in counted))
    return {
        "score": round(score, 2),
        "signals": [r["reason"] for r in counted],
        "rules": rules,
        "issues": [r["reason"] for r in fired if r["rule_id"] in CONTRADICTIONS],
    }


def _day(iso):
    """2026-11-18 -> 18/11/2026."""
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def _eur(amount):
    if float(amount).is_integer():
        return f"{int(amount):,}".replace(",", " ") + " EUR"
    return f"{amount:,.2f}".replace(",", " ").replace(".", ",") + " EUR"
