"""Deterministic, citation-preserving decision letters."""

from backend.evidence.models import Decision, DecisionResult, LetterDraft


def build_letter(decision: DecisionResult) -> LetterDraft:
    if decision.decision is Decision.COVERED:
        letter_type = "acceptance"
        amount = f" Le montant indemnisable est de {decision.eligible_amount_eur:.2f} EUR." if decision.eligible_amount_eur is not None else ""
        body = f"Votre sinistre est couvert.{amount} {decision.explanation}"
    elif decision.decision is Decision.NOT_COVERED:
        letter_type = "denial"
        body = f"Votre sinistre n'est pas couvert au regard des clauses citées. {decision.explanation}"
    else:
        letter_type = "human_review"
        body = f"Votre dossier nécessite une revue humaine avant toute décision définitive. {decision.explanation}"
    return LetterDraft(
        claim_id=decision.claim_id,
        letter_type=letter_type,
        subject="Décision relative à votre sinistre" if letter_type != "human_review" else "Votre dossier nécessite une revue",
        body=body,
        decision_citations=decision.citations,
    )
