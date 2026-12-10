"""Arbiter: decides from the EvidenceStore only (never the raw files), with clause and evidence citations.

Rules, in order:
1. mechanical failure            -> not_covered, automatic (C-02)
2. fraud score >= REVIEW_SCORE   -> undetermined, fraud_review (C-01, C-04)
3. missing evidence / agent error -> undetermined, human_review (C-03)
4. collision covered in period    -> covered, automatic, eligible = min(declared, estimate) - deductible (C-01, C-05);
                                     confident image findings are cited as supporting evidence
5. otherwise                      -> not_covered, automatic (C-01)
"""
from __future__ import annotations

from vericlaim.models import Decision, EvidenceStore

IMAGE_CITE_CONF = 0.8  # chosen on the VehiDE dev set; cartoons and unsure photos are not cited


def clauses(store: EvidenceStore) -> dict[str, str]:
    """Resolve clause citations from the retrieved evidence in this claim."""
    return {
        e.attributes["clause_id"]: e.attributes["title"]
        for e in store.evidences
        if e.source_type == "contract" and e.attributes.get("clause_id")
        and e.attributes.get("title") and e.claim.strip()
    }


def invalid_citations(decision: Decision, store: EvidenceStore) -> list[str]:
    """Reject even a real clause ID if it was never retrieved for this claim."""
    known = {e.evidence_id for e in store.evidences} | set(clauses(store))
    return [c for c in decision.citations if c not in known]


def arbitrate(store: EvidenceStore) -> Decision:
    ev = {e.evidence_id: e for e in store.evidences}
    titles = clauses(store)

    def a(ev_id: str, key: str):
        return ev[ev_id].attributes[key] if ev_id in ev else None

    estimates = [e for e in store.evidences if e.source_type == "pdf" and "amount_eur" in e.attributes]
    # Confident image findings support a covered decision; they never trigger one on their own.
    seen = [e for e in store.evidences if "damage_type" in e.attributes and e.confidence >= IMAGE_CITE_CONF]

    def decide(decision: str, route: str, cites: list[str], why: str, eligible: float | None = None) -> Decision:
        conf = min([ev[c].confidence for c in cites if c in ev], default=0.5)
        references = [f"{c} {titles[c]}" for c in cites if c in titles]
        if references:
            why += " Clauses: " + "; ".join(references) + "."
        return Decision(claim_id=store.claim_id, decision=decision, route=route,
                        fraud_score=store.fraud.score if store.fraud.assessed else None,
                        fraud_signals=store.fraud.signals, eligible_amount_eur=eligible, citations=cites,
                        confidence=round(conf, 2), needs_human_review=route != "automatic", explanation=why)

    if a("ev-form-incident-type", "incident_type") == "mechanical_failure":
        return decide("not_covered", "automatic", ["ev-form-incident-type", "ev-form-description", "C-02"],
                      "Mechanical failure without an insured collision is excluded.")
    if store.fraud.risk == "high":
        return decide("undetermined", "fraud_review", [*store.fraud.evidence_ids, "C-01", "C-04"],
                      f"Material contradictions found ({len(store.fraud.signals)} signal(s)); "
                      "sent to fraud review. A signal is not proof of fraud.")
    if store.consistency.status != "consistent" or not store.fraud.assessed:
        return decide("undetermined", "human_review", ["ev-form-description", "ev-form-incident-type", "C-03"],
                      "Evidence is missing or unusable: " + " ".join(store.consistency.issues))  # each issue ends with "."

    period = ev.get("ev-policy-period")
    day = a("ev-form-incident-date", "incident_date")
    in_period = period is not None and day is not None and \
        period.attributes["effective_from"] <= day <= period.attributes["effective_to"]
    if "collision_damage" in (a("ev-policy-coverage", "coverage") or []) and in_period:
        amounts = [a("ev-form-declared-amount", "amount_eur"), *(e.attributes["amount_eur"] for e in estimates)]
        base = min(x for x in amounts if x is not None)
        deductible = a("ev-policy-deductible", "deductible_eur") or 0
        eligible = max(base - deductible, 0)
        return decide("covered", "automatic",
                      ["ev-form-incident-date", "ev-policy-period", "ev-policy-coverage", "ev-form-declared-amount",
                       *(e.evidence_id for e in estimates), *(e.evidence_id for e in seen), "ev-policy-deductible",
                       "C-01", "C-05"],
                      f"Collision within the policy period. Eligible amount: {base:g} EUR (lower of declared and "
                      f"estimate) minus {deductible} EUR deductible = {eligible:g} EUR."
                      + "".join(f" Image shows {e.attributes['damage_type'].replace('_', ' ')} "
                                f"(confidence {e.confidence:.2f})." for e in seen), eligible)
    return decide("not_covered", "automatic", ["ev-policy-coverage", "ev-form-incident-date", "C-01"],
                  "The policy does not cover collision damage for this incident.")
