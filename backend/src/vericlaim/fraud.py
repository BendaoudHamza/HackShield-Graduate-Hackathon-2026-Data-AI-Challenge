"""The fraud aggregator: cheap rules on the EvidenceStore (plan section 5). A signal is never proof (clause C-04),
and missing or low-quality evidence is never a signal (clause C-03): no rule here reads ev-missing-* or a quality.

    score = 1 - product(1 - weight) over the signals that fire; < 0.3 low, < 0.5 medium, else high
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import date

from vericlaim.consistency import DESCRIPTION_SIDE, opposite, zone_sources
from vericlaim.evidence import Evidence
from vericlaim.models import REVIEW_THRESHOLD, Fraud

WEIGHTS = {
    "estimate_before_incident": 0.6,
    "amount_far_above_estimate": 0.5,
    "attachment_reused": 0.4,
    "damage_story_mismatch": 0.3,
    "policy_started_recently": 0.2,
}
NOT_CHECKED: list[str] = []  # every signal of the plan is checked
RECENT_POLICY_DAYS = 30


def estimates(evidences: Iterable[Evidence], field: str) -> list[Evidence]:
    """The repair estimate records that carry `field` ("date" or "amount_eur"), read by the document agent."""
    return [e for e in evidences if e.source_type == "pdf" and e.attributes.get("document_type") == "repair_estimate"
            and e.attributes.get(field) is not None]


def fraud_label(score: float) -> str:
    return "low" if score < 0.3 else "medium" if score < REVIEW_THRESHOLD else "high"


def assess_fraud(evidences: list[Evidence]) -> Fraud:
    """Check every signal on the claim's records. Returns the score, one sentence per signal and the records used."""
    by_id = {e.evidence_id: e for e in evidences}
    fired: list[tuple[str, str, list[str]]] = []  # (signal, sentence, evidence ids)
    incident = by_id.get("ev-form-incident-date")
    incident_day = date.fromisoformat(incident.attributes["date"]) if incident else None

    if incident_day:
        early = [e for e in estimates(evidences, "date") if date.fromisoformat(e.attributes["date"]) < incident_day]
        if early:
            fired.append(("estimate_before_incident",
                          f"the repair estimate is dated {early[0].attributes['date']}, before the declared incident "
                          f"date {incident_day.isoformat()}", [e.evidence_id for e in early] + [incident.evidence_id]))

    claimed = by_id.get("ev-form-claimed-amount")
    amounts = [e for e in estimates(evidences, "amount_eur")]
    if claimed and amounts:
        highest = max(amounts, key=lambda e: e.attributes["amount_eur"])
        claimed_eur, estimate_eur = claimed.attributes["amount_eur"], highest.attributes["amount_eur"]
        if claimed_eur > 2 * estimate_eur:
            fired.append(("amount_far_above_estimate",
                          f"the claimed amount {claimed_eur:,.2f} EUR is {claimed_eur / estimate_eur:.1f} times the "
                          f"repair estimate ({estimate_eur:,.2f} EUR)", [claimed.evidence_id, highest.evidence_id]))

    reused = [e for e in evidences if e.evidence_id.endswith("-reused") and e.attributes.get("other_claim_id")]
    if reused:
        others = sorted({c for e in reused
                         for c in e.attributes.get("other_claim_ids") or [e.attributes["other_claim_id"]]})
        fired.append(("attachment_reused", f"{len(reused)} file(s) were already sent with claim {', '.join(others)}",
                      [e.evidence_id for e in reused]))

    zones = zone_sources(evidences)
    story = next(((e, said, side) for e, said, side in zones
                  if e.evidence_id in ("ev-form-description", DESCRIPTION_SIDE)), None)
    shown = [(e, said) for e, said, side in zones if story and e is not story[0] and opposite(story[2], side)]
    if story and shown:
        fired.append(("damage_story_mismatch",
                      f"the description puts the damage on the {' '.join(story[2].values())} of the car, while "
                      + ", ".join(f"{e.evidence_id} says '{said}'" for e, said in shown),
                      [story[0].evidence_id] + [e.evidence_id for e, _ in shown]))

    dates = by_id.get("ev-policy-dates")
    if dates and incident_day:
        days = (incident_day - date.fromisoformat(dates.attributes["from"])).days
        if 0 <= days < RECENT_POLICY_DAYS:
            fired.append(("policy_started_recently",
                          f"the incident is {days} day(s) after the policy started ({dates.attributes['from']})",
                          [dates.evidence_id, incident.evidence_id]))

    score = round(1 - math.prod(1 - WEIGHTS[name] for name, _, _ in fired), 2)
    return Fraud(score=score,
                 signals=[f"{name} ({WEIGHTS[name]}): {text} ({', '.join(ids)})" for name, text, ids in fired],
                 evidence_ids=list(dict.fromkeys(i for _, _, ids in fired for i in ids)),
                 not_checked=NOT_CHECKED)
