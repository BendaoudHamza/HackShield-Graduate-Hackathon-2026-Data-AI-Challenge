"""Draft letter (projet de lettre) generated from the validated decision only."""
from __future__ import annotations

from datetime import date


def draft(decision: dict) -> str:
    cid = decision["claim_id"]
    head = f"Objet : votre dossier de sinistre {cid}\nDate : {date.today().isoformat()}\n\nMadame, Monsieur,\n\n"
    foot = ("\n\nReferences : " + ", ".join(decision.get("citations", [])) +
            "\n\nCe courrier est un PROJET genere automatiquement ; il doit etre relu par un gestionnaire "
            "avant envoi.\n\nLe service sinistres")
    d, route = decision["decision"], decision["route"]
    if d == "covered":
        body = (f"Nous avons le plaisir de vous informer que votre sinistre est pris en charge. "
                f"Le montant eligible a l'indemnisation s'eleve a {decision['eligible_amount_eur']:g} EUR, "
                "apres deduction de la franchise prevue a votre contrat (clause C-05).")
    elif d == "not_covered":
        body = ("Apres examen de votre dossier, nous sommes au regret de vous informer que ce sinistre ne peut "
                f"pas etre pris en charge au titre de votre contrat. Motif : {decision['explanation']}")
    elif route == "fraud_review":
        body = ("Votre dossier necessite un examen complementaire par notre equipe avant toute decision. "
                "Un gestionnaire pourra vous contacter pour obtenir des precisions. Cet examen ne prejuge "
                "pas de la decision finale.")
    else:
        body = ("Nous ne sommes pas en mesure de finaliser l'evaluation de votre dossier en l'etat. "
                "Un gestionnaire va l'examiner. " + (decision.get("explanation") or ""))
    return head + body + foot
