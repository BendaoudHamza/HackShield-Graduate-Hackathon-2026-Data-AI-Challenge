"""Decide from structured evidence and validate the resulting citations."""

import re

from .image_consistency import assess_image_consistency


EVIDENCE_ID = re.compile(r"ev-[a-z0-9-]+")
FRAUD_REVIEW_THRESHOLD = 0.5


def decide(store):
    facts = {}
    clauses = {}
    for fact in store["evidences"]:
        identifier = fact["evidence_id"]
        if not EVIDENCE_ID.fullmatch(identifier) or identifier in facts:
            raise ValueError(f"Duplicate or invalid evidence identifier: {identifier}")
        facts[identifier] = fact
        clause = fact["attributes"].get("clause_id")
        if clause:
            clauses[clause] = identifier

    incident = facts.get("ev-form-incident", {}).get("attributes", {})
    policy = facts.get("ev-policy-terms", {}).get("attributes")
    incident_type = incident.get("incident_type")
    problem = None
    net_amount = None

    if "ev-input-invalid" in facts:
        problem = "ev-input-invalid"
    elif policy is None:
        problem = "ev-policy-missing"

    # Image cross-checks only ever lead to a human review, never to a fraud signal.
    images = None if problem else assess_image_consistency(store["evidences"])
    image_reviews = [
        anomaly for anomaly in (images["anomalies"] if images else [])
        if anomaly["severity"] == "review" and anomaly["code"] != "estimate_unavailable"
    ]
    image_ids = [i for anomaly in image_reviews for i in anomaly["evidence_ids"]]
    image_reasons = " ".join(anomaly["reason"] for anomaly in image_reviews)

    if problem:
        coverage, route = "undetermined", "human_review"
        identifiers = [problem]
        explanation = facts[problem]["claim"]
    elif incident_type == "mechanical_failure":
        coverage, route = "not_covered", "automatic"
        identifiers = ["ev-form-incident", clauses["C-02"]]
        explanation = "La déclaration indique une panne mécanique sans collision assurée. La clause C-02 exclut ce sinistre."
    elif incident_type != "collision":
        coverage, route = "undetermined", "human_review"
        identifiers = ["ev-form-incident", "ev-policy-terms"]
        explanation = "Ce type de sinistre demande une analyse manuelle."
    elif "ev-estimate-status" in facts:
        coverage, route = "undetermined", "human_review"
        identifiers = _unique(["ev-estimate-status", clauses["C-03"], *image_ids])
        explanation = facts["ev-estimate-status"]["claim"] + " La clause C-03 exige une preuve suffisante."
        if image_reasons:
            explanation += " " + image_reasons
    elif store["fraud"]["score"] >= FRAUD_REVIEW_THRESHOLD:
        coverage, route = "undetermined", "fraud_review"
        identifiers = [
            "ev-form-incident", "ev-form-estimated-amount", "ev-doc-repair-estimate",
            clauses["C-01"], clauses["C-04"],
        ]
        explanation = " ".join(store["fraud"]["signals"]) + " La clause C-04 prévoit une revue."
    elif not policy["active_on_incident_date"] or "collision_damage" not in policy["coverage"]:
        coverage, route = "not_covered", "automatic"
        identifiers = ["ev-form-incident", "ev-policy-terms", clauses["C-01"]]
        explanation = "Les conditions de garantie collision de la police et de la clause C-01 ne sont pas remplies."
    elif not str(incident.get("description") or "").strip():
        coverage, route = "undetermined", "human_review"
        identifiers = _unique(["ev-form-incident", clauses["C-03"], *image_ids])
        explanation = "La déclaration ne contient pas de description du sinistre. La clause C-03 exige une description de l'incident."
        if image_reasons:
            explanation += " " + image_reasons
    elif image_reviews:
        coverage, route = "undetermined", "human_review"
        identifiers = _unique(image_ids)
        explanation = image_reasons + " Un gestionnaire doit vérifier les images avant de statuer."
    else:
        coverage, route = "covered", "automatic"
        identifiers = [
            "ev-form-incident", "ev-policy-terms", "ev-doc-repair-estimate",
            clauses["C-01"], clauses["C-05"],
        ]
        amount = facts["ev-doc-repair-estimate"]["attributes"]["amount_eur"]
        deductible = policy["deductible_eur"]
        net_amount = max(0, round(amount - deductible, 2))
        explanation = f"Collision couverte selon C-01. Après la franchise de {_eur(deductible)} prévue par C-05, le montant éligible est de {_eur(net_amount)}."

    validate_citations(identifiers, facts)
    risk = store["fraud"]["score"]
    risk_unassessed = problem or (route == "human_review" and "ev-estimate-status" in facts)
    risk_level = "unknown" if risk_unassessed else "high" if risk >= FRAUD_REVIEW_THRESHOLD else "low"
    return {
        "claim_id": store["claim_id"],
        "decision": coverage,
        "route": route,
        "fraud_score": None if risk_unassessed else risk,
        "fraud_risk": risk_level,
        "fraud_signals": store["fraud"]["signals"],
        "eligible_amount_eur": net_amount,
        "citations": identifiers,
        "clause_ids": [facts[i]["attributes"]["clause_id"] for i in identifiers if i in clauses.values()],
        "confidence": min(facts[i]["confidence"] for i in identifiers) if route == "automatic" else None,
        "needs_human_review": route != "automatic",
        "image_consistency": images["status"] if images else None,
        "image_anomalies": [anomaly["code"] for anomaly in images["anomalies"]] if images else [],
        "explanation": explanation,
    }


def _unique(identifiers):
    return list(dict.fromkeys(identifiers))


def _eur(amount):
    """Keep the historical "1550 EUR" wording for whole amounts; show cents as 1550,50 EUR."""
    if float(amount).is_integer():
        return f"{int(amount)} EUR"
    return f"{amount:.2f}".replace(".", ",") + " EUR"


def validate_citations(identifiers, facts):
    if not identifiers or any(not EVIDENCE_ID.fullmatch(i) or i not in facts for i in identifiers):
        raise ValueError("citation_invalid: The decision cites missing or invalid evidence.")
