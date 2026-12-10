"""Template-based draft letter for each outcome: neutral wording, cites clauses, never accuses."""

from vericlaim import APP_NAME
from vericlaim.models import Clause, Decision

HEADER = (
    "# Claim {claim_id}: draft decision letter\n\n"
    "> DRAFT generated automatically by " + APP_NAME + ". It must be reviewed before it is sent.\n\n"
    "Dear policyholder,\n\n"
)
FOOTER = (
    "\n\n## References\n\n{references}\n\n"
    "Supporting evidence: {evidence}.\n\n"
    "If you disagree with this assessment or can provide additional documents, please reply to this "
    "letter quoting the claim reference {claim_id}.\n\nKind regards,\nClaims department\n"
)

BODIES = {
    "covered": (
        "We have reviewed your claim and confirm that the declared damage is covered under your policy "
        "({clauses}). The eligible amount is **{amount} EUR**, after the deductible stated in your "
        "policy has been applied."
    ),
    "not_covered": (
        "We have reviewed your claim. Based on the information provided, the incident is not covered by "
        "your policy ({clauses}). The reason is set out below."
    ),
    "human_review": (
        "We have received your claim. Before a decision can be made, a claims handler needs to review "
        "it ({clauses}). This does not imply anything about your claim; some information could not be "
        "confirmed automatically. We may contact you for additional documents."
    ),
    "fraud_review": (
        "We have received your claim. Some details need additional verification by a specialist team "
        "before a decision can be made ({clauses}). This is a standard check: it is not a conclusion "
        "about you or your claim. We may contact you for clarification or further documents."
    ),
}


def render(decision: Decision, clauses: dict[str, Clause]) -> str:
    """Render the draft letter in Markdown."""
    clause_ids = [c for c in decision.citations if c.startswith("C-")]
    evidence = [c for c in decision.citations if c.startswith("ev-") and not c.startswith("ev-contract-")]
    if decision.route == "automatic":
        key = "covered" if decision.decision == "covered" else "not_covered"
    else:
        key = decision.route
    amount = f"{decision.eligible_amount_eur:g}" if decision.eligible_amount_eur is not None else "n/a"
    body = BODIES[key].format(clauses=", ".join(clause_ids) or "see references", amount=amount)
    references = "\n".join(
        f"- **{c}** ({clauses[c].title}): {clauses[c].summary()}" if c in clauses else f"- **{c}**"
        for c in clause_ids
    )
    return (
        HEADER.format(claim_id=decision.claim_id)
        + body
        + f"\n\n**Assessment summary:** {decision.explanation}"
        + FOOTER.format(
            references=references or "- none",
            evidence=", ".join(f"`{e}`" for e in evidence) or "none",
            claim_id=decision.claim_id,
        )
    )
