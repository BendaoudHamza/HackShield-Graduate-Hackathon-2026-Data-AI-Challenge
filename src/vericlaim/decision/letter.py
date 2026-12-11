"""Settlement letter drafts derived from a final decision."""

from __future__ import annotations

from vericlaim.contracts.decision import ClaimDecision, DecisionKind, Route

_HEADER = "Projet de lettre - a valider par un gestionnaire"

_COVERED_BODY = (
    "Votre dossier est couvert par le contrat. Le montant eligible s'eleve a "
    "{amount:.2f} EUR, apres application de la franchise prevue au contrat."
)

_NOT_COVERED_BODY = (
    "Votre dossier n'entre pas dans le perimetre de garantie du contrat "
    "({clauses}). Aucune indemnisation n'est prevue a ce stade."
)

_HUMAN_REVIEW_BODY = (
    "Votre dossier est en cours d'examen par un gestionnaire. Des elements "
    "complementaires peuvent vous etre demandes avant toute decision."
)

_FRAUD_REVIEW_BODY = (
    "Votre dossier fait l'objet d'un controle approfondi en raison "
    "d'informations contradictoires ou d'indices necessitant une verification. "
    "Cette etape ne constitue pas une accusation de fraude."
)


def draft_letter(decision: ClaimDecision) -> str:
    """Render the letter draft matching the decision and its route."""
    if decision.route is Route.FRAUD_REVIEW:
        body = _FRAUD_REVIEW_BODY
    elif decision.route is Route.HUMAN_REVIEW:
        body = _HUMAN_REVIEW_BODY
    elif decision.decision is DecisionKind.NOT_COVERED:
        clauses = ", ".join(
            citation for citation in decision.citations if citation.startswith("C-")
        )
        body = _NOT_COVERED_BODY.format(clauses=clauses or "clause d'exclusion")
    else:
        body = _COVERED_BODY.format(amount=decision.eligible_amount_eur or 0.0)

    lines = [
        _HEADER,
        "",
        f"Dossier: {decision.claim_id}",
        f"Decision: {decision.decision.value}",
        body,
        "",
        "Les clauses et les preuves citees figurent dans la decision jointe.",
    ]
    return "\n".join(lines)
