"""Traceable Draft Decision & Settlement Letter Generator."""

from __future__ import annotations

from vericlaim.models.schemas import EvidenceStore


def generate_draft_letter(
    *,
    store: EvidenceStore,
    decision: str,
    route: str,
    gross_amount_eur: float,
    deductible_eur: float,
    eligible_amount_eur: float,
    clause_citations: list[str],
    evidence_citations: list[str],
    explanation: str,
) -> str:
    policy_id = "N/A"
    incident_date = "N/A"
    for ev in store.evidences:
        if ev.evidence_id == "ev-form-policy-coverage":
            policy_id = str(ev.attributes.get("policy_id") or "N/A")
        elif ev.evidence_id == "ev-form-incident-date":
            incident_date = str(ev.attributes.get("incident_date") or "N/A")

    clauses_str = ", ".join(clause_citations) if clause_citations else "Applicable Policy Terms"
    ev_str = ", ".join(evidence_citations)

    if decision == "covered" and route == "automatic":
        subject = f"Notice of Claim Approval & Settlement — Claim {store.claim_id}"
        body = (
            f"We have completed the review of your automobile claim {store.claim_id} "
            f"under Policy {policy_id} for the incident dated {incident_date}.\n\n"
            f"Outcome: COVERED (Automatic Settlement)\n"
            f"- Verified Repair Estimate: {gross_amount_eur:.2f} EUR\n"
            f"- Policy Deductible Applied: -{deductible_eur:.2f} EUR\n"
            f"- Net Eligible Payout: {eligible_amount_eur:.2f} EUR\n\n"
            f"Rationale: {explanation}\n"
            f"Applicable Policy Clauses: {clauses_str}\n"
            f"Verified Evidence References: {ev_str}"
        )
    elif decision == "not_covered":
        subject = f"Notice of Coverage Decline — Claim {store.claim_id}"
        body = (
            f"We have reviewed your automobile claim {store.claim_id} "
            f"under Policy {policy_id} for the incident dated {incident_date}.\n\n"
            f"Outcome: NOT COVERED (0.00 EUR Eligible)\n\n"
            f"Rationale: {explanation}\n"
            f"Applicable Policy Exclusion Clauses: {clauses_str}\n"
            f"Verified Evidence References: {ev_str}\n\n"
            f"If you have additional documentation establishing an insured collision event, "
            f"you may submit it for a human adjuster reassessment."
        )
    elif route == "fraud_review":
        subject = f"Notice of Specialist File Verification — Claim {store.claim_id}"
        body = (
            f"Thank you for submitting automobile claim {store.claim_id} under Policy {policy_id} "
            f"(declared incident date: {incident_date}).\n\n"
            f"Outcome: PENDING SPECIALIST VERIFICATION (Human Review Assigned)\n\n"
            f"During automated consistency verification, discrepancies requiring adjuster review "
            f"were noted across the submitted documentation ({explanation}). "
            f"A dedicated claims specialist will review your file and contact you if clarification is needed.\n"
            f"Policy Reference: {clauses_str} | Audit Trail: {ev_str}"
        )
    else:
        subject = f"Request for Additional Supporting Documentation — Claim {store.claim_id}"
        body = (
            f"We have received your automobile claim {store.claim_id} under Policy {policy_id} "
            f"for the incident dated {incident_date}.\n\n"
            f"Outcome: PENDING HUMAN ADJUSTER REVIEW (Additional Evidence Required)\n\n"
            f"Rationale: {explanation}\n"
            f"To complete the assessment under {clauses_str}, please provide a detailed repair estimate "
            f"and clear photographs of the damaged vehicle area.\n"
            f"Current File References: {ev_str}"
        )

    return (
        f"VeriClaim Mutual Insurance — Automated Claims Triage\n"
        f"Subject: {subject}\n"
        f"{'-' * 68}\n"
        f"Dear Policyholder,\n\n"
        f"{body}\n\n"
        f"Sincerely,\n"
        f"VeriClaim Claims Arbitration Unit"
    )
