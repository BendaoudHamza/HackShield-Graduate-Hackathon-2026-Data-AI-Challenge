"""Blind Arbiter: reasons EXCLUSIVELY over EvidenceStore + retrieved clauses (never raw files)."""

from __future__ import annotations

from vericlaim.fraud.fraud_aggregator import FraudAssessment
from vericlaim.schemas import (
    ClauseMatch,
    DecisionResult,
    ErrorState,
    EvidenceStore,
)


def arbitrate(
    evidence_store: EvidenceStore,
    retrieved_clauses: list[ClauseMatch],
    fraud_assessment: FraudAssessment,
    error_states: list[ErrorState],
) -> DecisionResult:
    """Produce a grounded DecisionResult using ONLY the typed EvidenceStore and contract clauses.

    Notice: This function has NO access to ClaimInput, file paths, or raw attachment bytes.
    """
    incident_type = ""
    declared_amt: float | None = None
    est_amt: float | None = None
    deductible = 0.0
    has_collision_cov = False
    within_dates = True

    form_ev_ids: list[str] = []
    pdf_ev_ids: list[str] = []
    img_ev_ids: list[str] = []
    policy_ev_ids: list[str] = []

    for ev in evidence_store.evidences:
        if ev.source_type == "form":
            form_ev_ids.append(ev.evidence_id)
            if "incident_type" in ev.attributes:
                incident_type = str(ev.attributes["incident_type"]).lower()
            if "declared_amount_eur" in ev.attributes:
                declared_amt = float(ev.attributes["declared_amount_eur"])
        elif ev.source_type == "pdf":
            pdf_ev_ids.append(ev.evidence_id)
            if "amount_eur" in ev.attributes:
                est_amt = float(ev.attributes["amount_eur"])
        elif ev.source_type == "image":
            img_ev_ids.append(ev.evidence_id)
        elif ev.source_type == "contract":
            if ev.evidence_id.startswith("ev-policy-"):
                policy_ev_ids.append(ev.evidence_id)
            if "has_collision_coverage" in ev.attributes:
                has_collision_cov = bool(ev.attributes["has_collision_coverage"])
            if "within_effective_dates" in ev.attributes:
                within_dates = bool(ev.attributes["within_effective_dates"])
            if "deductible_eur" in ev.attributes:
                deductible = float(ev.attributes["deductible_eur"])

    fraud_score = fraud_assessment.summary.score
    fraud_risk = fraud_assessment.risk_level  # low | medium | high | unknown
    consistency_status = evidence_store.consistency.status

    errors = list(dict.fromkeys(error_states))
    base_evs = list(dict.fromkeys(form_ev_ids + pdf_ev_ids + img_ev_ids + policy_ev_ids))

    # 1. Early invalid input / out-of-domain guard
    if ErrorState.INVALID_INPUT in errors:
        if ErrorState.NEEDS_HUMAN_REVIEW not in errors:
            errors.append(ErrorState.NEEDS_HUMAN_REVIEW)
        return DecisionResult(
            claim_id=evidence_store.claim_id,
            decision="undetermined",
            route="human_review",
            fraud_score=fraud_score,
            fraud_risk="unknown",
            fraud_signals=fraud_assessment.summary.signals,
            fraud_signal_details=fraud_assessment.signal_details,
            eligible_amount_eur=None,
            citations=base_evs[:3] or ["ev-form-incident-date"],
            confidence=0.90,
            needs_human_review=True,
            explanation=(
                "Claim failed intake validation or belongs to an unsupported domain; "
                "routed to human review without automated settlement."
            ),
            error_states=errors,
            retrieved_clauses=retrieved_clauses,
            evidence_store=evidence_store,
        )

    # 2. Explicit exclusion (e.g., mechanical failure or absent collision coverage) -> not_covered (C-02)
    #    unless a security/prompt-injection anomaly was flagged.
    has_injection = any(
        ev.source_type == "pdf" and ev.attributes.get("prompt_injection_detected")
        for ev in evidence_store.evidences
    )
    if ("mechanical" in incident_type or not has_collision_cov) and not has_injection:
        citations = list(dict.fromkeys(form_ev_ids[:2] + policy_ev_ids[:1] + ["C-02"]))
        return DecisionResult(
            claim_id=evidence_store.claim_id,
            decision="not_covered",
            route="automatic",
            fraud_score=fraud_score,
            fraud_risk=fraud_risk if fraud_risk != "unknown" else "low",
            fraud_signals=fraud_assessment.summary.signals,
            fraud_signal_details=fraud_assessment.signal_details,
            eligible_amount_eur=0.0,
            citations=citations,
            confidence=0.95,
            needs_human_review=False,
            explanation=(
                f"Claim declined: incident type '{incident_type}' without an insured collision "
                "or lacking collision_damage coverage is excluded under Clause C-02."
            ),
            error_states=errors,
            retrieved_clauses=retrieved_clauses,
            evidence_store=evidence_store,
        )

    # 3. High fraud risk / material inconsistency -> fraud_review (C-01, C-04)
    if fraud_risk == "high" or consistency_status == "inconsistent":
        if ErrorState.NEEDS_HUMAN_REVIEW not in errors:
            errors.append(ErrorState.NEEDS_HUMAN_REVIEW)
        signal_evs: list[str] = []
        for s in fraud_assessment.signal_details:
            signal_evs.extend(s.supporting_evidence_ids)
        citations = list(dict.fromkeys(signal_evs + form_ev_ids[:1] + pdf_ev_ids[:2] + ["C-01", "C-04"]))
        return DecisionResult(
            claim_id=evidence_store.claim_id,
            decision="undetermined",
            route="fraud_review",
            fraud_score=fraud_score,
            fraud_risk="high" if fraud_risk == "high" else "medium",
            fraud_signals=fraud_assessment.summary.signals,
            fraud_signal_details=fraud_assessment.signal_details,
            eligible_amount_eur=None,
            citations=citations,
            confidence=0.88,
            needs_human_review=True,
            explanation=(
                "Material contradictions detected across evidence items "
                f"({'; '.join(evidence_store.consistency.issues)}). "
                "Per Clause C-04, fraud indicators require specialized human fraud review and are not proof of fraud."
            ),
            error_states=errors,
            retrieved_clauses=retrieved_clauses,
            evidence_store=evidence_store,
        )

    # 4. Outside policy effective window -> not_covered (C-01)
    if not within_dates:
        citations = list(dict.fromkeys(["ev-form-incident-date", "ev-policy-validity", "C-01"]))
        citations = [c for c in citations if c.startswith("C-") or evidence_store.get_evidence(c) is not None]
        return DecisionResult(
            claim_id=evidence_store.claim_id,
            decision="not_covered",
            route="automatic",
            fraud_score=fraud_score,
            fraud_risk=fraud_risk if fraud_risk != "unknown" else "low",
            fraud_signals=fraud_assessment.summary.signals,
            fraud_signal_details=fraud_assessment.signal_details,
            eligible_amount_eur=0.0,
            citations=citations,
            confidence=0.96,
            needs_human_review=False,
            explanation=(
                "Claim declined under Clause C-01: declared incident date lies outside the policy effective period."
            ),
            error_states=errors,
            retrieved_clauses=retrieved_clauses,
            evidence_store=evidence_store,
        )

    # 5. Missing evidence, low quality, extraction error, or medium fraud risk -> human_review (C-03 / C-04)
    if (
        consistency_status == "ambiguous"
        or est_amt is None
        or ErrorState.LOW_QUALITY in errors
        or ErrorState.EXTRACTION_FAILED in errors
        or fraud_risk == "medium"
    ):
        if ErrorState.NEEDS_HUMAN_REVIEW not in errors:
            errors.append(ErrorState.NEEDS_HUMAN_REVIEW)
        clause_cites = ["C-03"] if consistency_status == "ambiguous" or est_amt is None else ["C-03", "C-04"]
        if fraud_risk == "medium" and "C-04" not in clause_cites:
            clause_cites.append("C-04")
        citations = list(dict.fromkeys(base_evs + clause_cites))
        return DecisionResult(
            claim_id=evidence_store.claim_id,
            decision="undetermined",
            route="human_review",
            fraud_score=fraud_score,
            fraud_risk=fraud_risk,
            fraud_signals=fraud_assessment.summary.signals,
            fraud_signal_details=fraud_assessment.signal_details,
            eligible_amount_eur=None,
            citations=citations,
            confidence=0.76,
            needs_human_review=True,
            explanation=(
                "Claim requires human adjuster review: "
                + (
                    "; ".join(evidence_store.consistency.issues)
                    if evidence_store.consistency.issues
                    else "elevated uncertainty or moderate risk signals."
                )
                + " Per Clause C-03, missing or inconclusive evidence does not establish fraud."
            ),
            error_states=errors,
            retrieved_clauses=retrieved_clauses,
            evidence_store=evidence_store,
        )

    # 6. Covered collision with complete consistent evidence and low fraud risk -> automatic (C-01, C-05)
    base_amount = est_amt if est_amt is not None else (declared_amt or 0.0)
    eligible_amt = round(max(0.0, base_amount - deductible), 2)
    citations = list(dict.fromkeys(form_ev_ids + pdf_ev_ids + img_ev_ids + policy_ev_ids + ["C-01", "C-05"]))

    avg_conf = sum(e.confidence for e in evidence_store.evidences) / max(1, len(evidence_store.evidences))
    decision_conf = round(min(0.97, max(0.82, avg_conf - 0.04)), 4)

    return DecisionResult(
        claim_id=evidence_store.claim_id,
        decision="covered",
        route="automatic",
        fraud_score=fraud_score,
        fraud_risk="low",
        fraud_signals=fraud_assessment.summary.signals,
        fraud_signal_details=fraud_assessment.signal_details,
        eligible_amount_eur=eligible_amt,
        citations=citations,
        confidence=decision_conf,
        needs_human_review=False,
        explanation=(
            f"Collision damage covered under Clause C-01. Repair estimate of {base_amount:.2f} EUR "
            f"minus policy deductible of {deductible:.2f} EUR yields an eligible settlement of "
            f"{eligible_amt:.2f} EUR under Clause C-05."
        ),
        error_states=errors,
        retrieved_clauses=retrieved_clauses,
        evidence_store=evidence_store,
    )
