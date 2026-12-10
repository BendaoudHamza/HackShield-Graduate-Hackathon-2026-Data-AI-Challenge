"""Deterministic, citation-preserving decision letters."""

from backend.evidence.models import Decision, DecisionResult, LetterDraft


def build_letter(decision: DecisionResult) -> LetterDraft:
    if decision.decision is Decision.COVERED:
        letter_type = "acceptance"
        amount = f" The eligible amount is {decision.eligible_amount_eur:.2f} EUR." if decision.eligible_amount_eur is not None else ""
        body = f"Your claim is covered.{amount} {decision.explanation}"
    elif decision.decision is Decision.NOT_COVERED:
        letter_type = "denial"
        body = f"Your claim is not covered under the cited policy clauses. {decision.explanation}"
    else:
        letter_type = "human_review"
        body = f"Your claim requires human review before a final decision. {decision.explanation}"
    return LetterDraft(
        claim_id=decision.claim_id,
        letter_type=letter_type,
        subject="Claim decision" if letter_type != "human_review" else "Claim requires review",
        body=body,
        decision_citations=decision.citations,
    )
