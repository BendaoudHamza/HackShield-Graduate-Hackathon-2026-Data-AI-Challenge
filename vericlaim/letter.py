"""Draft the decision letter from the decision and the EvidenceStore only.

    python -m vericlaim.letter CLM-SYN-001

Like the arbiter, the letter never reads the raw claim files: every sentence
comes from the decision or from an evidence it cites. The draft always has to
be validated by a claims handler before it is sent. For a fraud review the
letter announces further checks without accusing the policyholder (clause C-04).
"""

import argparse
from pathlib import Path

from .decision import validate_citations


HEADER = "PROJET DE LETTRE — à valider par un gestionnaire avant envoi"


def draft_letter(result: dict) -> str:
    """Return a French letter for ``{"evidence_store": ..., "decision": ...}``."""
    store, decision = result["evidence_store"], result["decision"]
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}
    validate_citations(decision["citations"], facts)

    claim_id = decision["claim_id"]
    route, outcome = decision["route"], decision["decision"]
    clauses = _clause_labels(decision, facts)

    if route == "automatic" and outcome == "covered":
        policy = facts.get("ev-policy-terms", {}).get("attributes", {})
        estimate = facts.get("ev-doc-repair-estimate", {}).get("attributes", {})
        body = [
            "Nous avons le plaisir de vous informer que votre sinistre est pris en charge "
            f"au titre de la garantie dommages collision ({clauses}).",
            f"Le devis de réparation retenu s'élève à {_eur(estimate.get('amount_eur'))}. "
            f"Après déduction de la franchise de {_eur(policy.get('deductible_eur'))} prévue par votre contrat, "
            f"le montant pris en charge est de {_eur(decision['eligible_amount_eur'])}.",
            "Le règlement sera effectué selon les modalités prévues à votre contrat.",
        ]
    elif route == "automatic" and outcome == "not_covered":
        body = [
            "Après examen de votre déclaration, nous ne sommes pas en mesure de prendre en charge "
            f"ce sinistre ({clauses}).",
            f"Motif : {decision['explanation']}",
            "Si vous disposez d'éléments complémentaires, vous pouvez nous les transmettre "
            "en rappelant la référence de ce dossier : ils seront examinés par un gestionnaire.",
        ]
    elif route == "fraud_review":
        body = [
            "Votre déclaration a bien été enregistrée. Avant de pouvoir statuer, "
            "nous devons procéder à des vérifications complémentaires sur la cohérence "
            "entre la déclaration et les pièces transmises.",
            "Un gestionnaire examinera personnellement votre dossier et pourra vous contacter "
            "pour obtenir des précisions. Aucune décision n'a été prise à ce stade.",
        ]
    else:
        body = [
            "Votre déclaration a bien été enregistrée, mais votre dossier ne peut pas encore être "
            f"traité automatiquement{f' ({clauses})' if clauses else ''}.",
            f"Motif : {decision['explanation']}",
            "Un gestionnaire va examiner votre dossier. Merci de lui transmettre, si besoin, "
            "les pièces manquantes ou corrigées en rappelant la référence de ce dossier.",
        ]

    annex = [
        f"- {identifier} : {facts[identifier]['claim']}"
        for identifier in decision["citations"]
    ]
    return "\n".join([
        HEADER,
        "",
        f"Référence du dossier : {claim_id}",
        "Date : [date d'envoi]",
        "",
        "Madame, Monsieur,",
        "",
        *_paragraphs(body),
        "Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées.",
        "",
        "Le service sinistres",
        "",
        "---",
        "Annexe interne (à retirer avant envoi) — preuves citées par la décision :",
        f"Décision : {outcome} · Route : {route} · Risque : {decision['fraud_risk']}",
        *annex,
        "",
    ])


def _clause_labels(decision, facts):
    labels = []
    for identifier in decision["citations"]:
        attributes = facts[identifier]["attributes"]
        if "clause_id" in attributes:
            labels.append(f"clause {attributes['clause_id']}")
    return ", ".join(labels)


def _paragraphs(lines):
    out = []
    for line in lines:
        out += [line, ""]
    return out


def _eur(amount):
    if amount is None:
        return "un montant à confirmer"
    return format_eur(amount)


def format_eur(amount):
    """French amount: 1 550 EUR, or 1 550,50 EUR when there are cents."""
    if float(amount).is_integer():
        text = f"{int(amount):,}".replace(",", " ")
    else:
        text = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    return text + " EUR"


def main(argv=None):
    from .pipeline import analyze_claim

    parser = argparse.ArgumentParser(description="Draft the decision letter of a synthetic claim.")
    parser.add_argument("claim_id")
    parser.add_argument(
        "--dataset", type=Path,
        default=Path(__file__).resolve().parent.parent / "data" / "synthetic-dataset",
    )
    args = parser.parse_args(argv)
    try:
        print(draft_letter(analyze_claim(args.dataset, args.claim_id)))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f"VeriClaim: {exc}\n")


if __name__ == "__main__":
    main()
