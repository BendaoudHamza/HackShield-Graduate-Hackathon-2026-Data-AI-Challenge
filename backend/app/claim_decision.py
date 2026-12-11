from datetime import date
from decimal import Decimal

from .claim_consistency import compare
from .policy_repository import CLAUSES, POLICIES


def evidence(identifier, source_type, reference, statement, attributes, confidence=1.0):
    return dict(evidence_id=identifier, source_type=source_type, source_ref=reference,
                claim=statement, confidence=confidence, attributes=attributes)


def build_store(claim, estimate):
    incident = claim.incident
    policy = POLICIES.get(claim.policy_id)
    claim_facts = [
        evidence("ev-form-incident", "form", "claim#/incident", incident.description,
                 {"date": incident.date.isoformat(), "type": incident.type}),
        evidence("ev-form-amount", "form", "claim#/estimated_amount_eur",
                 f"Declared estimate: EUR {claim.estimated_amount_eur:.2f}.",
                 {"amount": str(claim.estimated_amount_eur)}),
    ]
    if policy:
        claim_facts.append(evidence(
            "ev-policy", "contract", f"policies.json#{claim.policy_id}",
            f"Policy {claim.policy_id} applies from {policy['effective_from']} to {policy['effective_to']}.",
            {key: str(value) if isinstance(value, (date, Decimal)) else value for key, value in policy.items()},
        ))
    for kind, fact in (estimate.facts.items() if estimate else []):
        line = fact.line
        claim_facts.append(evidence(
            "ev-estimate-" + kind.replace("_", "-"), "pdf",
            f"{estimate.filename}#page={line.page}&line={line.number}", line.text,
            {"value": str(fact.value), "filename": estimate.filename, "page": line.page,
             "line": line.number, "text": line.text, "method": fact.method},
            1.0 if fact.method == "python" else 0.5,
        ))
    issues = dict(estimate.issues) if estimate else {"estimate_missing": "No repair estimate was uploaded."}
    comparison, signals = compare(claim, estimate)
    if incident.type != "collision":
        issues = {}
    issues.update(comparison)
    if incident.type == "collision" and any(fact.method == "ollama" for fact in (estimate.facts.values() if estimate else [])):
        issues["llm_estimate_needs_verification"] = "A reviewer must verify fields recovered by the optional model."
    if not policy:
        issues["policy_unknown"] = "The submitted policy ID was not found."
    signal_data = [dict(code=code, description=description, evidence_ids=refs) for code, description, refs in signals]
    score = min(len(signal_data) * .5, 1)
    return {
        "claim_id": claim.claim_id, "domain": "auto", "evidences": claim_facts,
        "fraud": {"score": score, "signals": [s["description"] for s in signal_data], "details": signal_data},
        "consistency": {"status": "inconsistent" if signals or comparison else "ambiguous" if issues else "consistent",
                        "issues": list(issues.values()), "details": issues},
    }


def decide(store):
    facts = {item["evidence_id"]: item["attributes"] for item in store["evidences"]}
    incident = facts["ev-form-incident"]
    policy = facts.get("ev-policy")
    issued_on = incident["date"]
    issues = store["consistency"]["details"]
    signals = store["fraud"]["details"]
    score = store["fraud"]["score"]
    decision, route, clauses, eligible = "HUMAN_REVIEW", "human_review", ["C-03"], None
    reason = "A reviewer needs to verify the supporting evidence."
    cited = ["ev-form-incident"]
    if policy:
        cited.append("ev-policy")
    if not policy:
        reason = issues["policy_unknown"]
    elif incident["type"] == "mechanical_failure":
        decision, route, clauses, score = "NOT_COVERED", "automatic", ["C-02"], 0
        reason = "Mechanical failure without an insured collision is excluded."
    elif incident["type"] != "collision":
        reason = "The incident type requires review under the synthetic policy."
    elif not policy["effective_from"] <= issued_on <= policy["effective_to"] or "collision_damage" not in policy["coverage"]:
        decision, route, clauses = "NOT_COVERED", "automatic", ["C-01"]
        reason = "The policy does not provide collision coverage on the incident date."
    elif signals:
        route, clauses = "fraud_review", ["C-01", "C-04"]
        reason = "Material contradictions require review. " + " ".join(item["description"] for item in signals)
        cited.extend(ref for item in signals for ref in item["evidence_ids"])
    elif "repair_area_mismatch" in issues or "collision_denied" in issues or "estimate_disputes_collision" in issues:
        clauses = ["C-01", "C-03"]
        cited.extend(ref for ref in ("ev-estimate-repair-area", "ev-estimate-collision-context") if ref in facts)
        reason = next(issues[key] for key in ("repair_area_mismatch", "collision_denied", "estimate_disputes_collision") if key in issues)
    elif not issues:
        amount = Decimal(facts["ev-estimate-total"]["value"])
        eligible = max(amount - Decimal(policy["deductible_eur"]), Decimal(0))
        decision, route, clauses = "COVERED", "automatic", ["C-01", "C-05"]
        reason = f"Collision coverage applies. EUR {eligible:.2f} is eligible after the policy deductible."
        cited.extend(["ev-estimate-total", "ev-estimate-issue-date"])
        if "ev-estimate-repair-area" in facts:
            cited.append("ev-estimate-repair-area")
    if decision == "HUMAN_REVIEW" and not signals and any(
        key in issues for key in ("estimate_missing", "estimate_unreadable", "total_missing", "total_ambiguous",
                                 "issue_date_missing", "issue_date_ambiguous", "policy_unknown")
    ):
        score = None

    matched = []
    for clause in clauses:
        identifier = f"ev-contract-{clause.lower()}"
        matched.append({"clause_id": clause, "evidence_id": identifier})
        store["evidences"].append(evidence(identifier, "contract", f"auto-policy-synthetic.md#{clause}",
                                            CLAUSES[clause], {"clause_id": clause}))
        cited.append(identifier)
    citations = list(dict.fromkeys(cited))
    available = {item["evidence_id"] for item in store["evidences"]}
    if not set(citations + [ref for signal in signals for ref in signal["evidence_ids"]]) <= available:
        raise ValueError("Decision contains a citation absent from the EvidenceStore.")
    return dict(claim_id=store["claim_id"], decision=decision, route=route,
                confidence=None, fraud_risk_score=score, eligible_amount_eur=float(eligible) if eligible is not None else None,
                issues=[dict(code=code, description=description) for code, description in issues.items()],
                explanation=reason, matched_clauses=matched, citations=citations,
                fraud_signals=signals, evidence_store=store)
