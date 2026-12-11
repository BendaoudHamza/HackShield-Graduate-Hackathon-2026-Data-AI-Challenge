"""French claimant drafts. Only use the checked decision and structured evidence."""
from __future__ import annotations

from vericlaim import arbiter, fraud
from vericlaim.models import Decision, EvidenceStore

REQUESTS = {
    "description": "une description des circonstances du sinistre",
    "estimate": "un devis de réparation lisible indiquant le montant des travaux",
    "image": "une photo nette des dommages",
}


def generate_letter(decision: Decision, store: EvidenceStore) -> str | None:
    """Return a draft for review, or no draft if its references cannot be verified."""
    if decision.claim_id != store.claim_id or arbiter.invalid_citations(decision, store):
        return None

    clauses = arbiter.clauses(store)
    refs = [c for c in decision.citations if c in clauses]
    if decision.route == "fraud_review" and "C-04" in refs:
        subject = "Examen complémentaire de votre dossier"
        body = ("Certains éléments de votre dossier nécessitent des vérifications complémentaires. "
                "Aucune décision de prise en charge n’a encore été prise.")
    elif decision.route == "human_review" and "C-03" in refs:
        items = fraud.missing_items(store.evidences)
        subject = "Examen de votre dossier"
        body = "Votre dossier nécessite un examen complémentaire."
        if items:
            subject = "Pièces à fournir pour votre dossier"
            body = "Pour poursuivre l’examen de votre dossier, merci de nous transmettre :\n"
            body += "\n".join(f"- {REQUESTS[item]}" for item in items)
    elif decision.route == "automatic" and not decision.needs_human_review:
        if decision.decision == "covered" and {"C-01", "C-05"}.issubset(refs):
            amount = decision.eligible_amount_eur
            if amount is None:
                return None
            euros = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
            subject = "Prise en charge de votre sinistre"
            body = ("Les dommages liés à la collision sont couverts par votre contrat. "
                    f"Après déduction de la franchise, le montant pris en charge est de {euros} €.")
        elif decision.decision == "not_covered" and "C-02" in refs:
            subject = "Refus de prise en charge"
            body = ("La panne mécanique déclarée est survenue sans collision assurée. "
                    "Votre garantie collision ne couvre donc pas cette panne.")
        elif decision.decision == "not_covered" and "C-01" in refs:
            subject = "Refus de prise en charge"
            body = "Votre contrat ne couvre pas les dommages liés à cette collision."
        else:
            return None
    else:
        return None

    return (
        f"PROJET À VALIDER — Dossier {decision.claim_id}\n"
        f"Objet : {subject}\n\n"
        f"Madame, Monsieur,\n\n{body}\n\n"
        f"Références contractuelles : {', '.join(refs)}.\n\n"
        "Cordialement,\nLe service des sinistres"
    )
