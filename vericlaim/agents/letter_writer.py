"""Redacteur de sortie : projet de lettre a partir de la Decision uniquement (F10).

La lettre est un PROJET a relire par un gestionnaire. Elle ne contient aucune
accusation de fraude et cite les clauses sur lesquelles la decision s'appuie.
"""
from __future__ import annotations

from vericlaim.schemas import Decision


def write_letter(decision: Decision) -> str:
    clauses = [c for c in decision.citations if c.startswith("C-")]
    ref = f"Dossier {decision.claim_id}"
    lines = ["PROJET DE LETTRE - a valider par un gestionnaire", "", ref, "", "Madame, Monsieur,", ""]
    if decision.decision == "covered":
        lines.append("Nous avons examine votre declaration de sinistre et nous avons le plaisir de vous "
                     "confirmer sa prise en charge.")
        if decision.eligible_amount_eur is not None:
            lines.append(f"Le montant pris en charge s'eleve a {decision.eligible_amount_eur:.2f} EUR, "
                         "franchise contractuelle deduite.")
    elif decision.decision == "not_covered":
        lines.append("Nous avons examine votre declaration de sinistre. Apres analyse de votre contrat, "
                     "nous ne sommes malheureusement pas en mesure de la prendre en charge.")
    elif decision.route == "fraud_review":
        lines.append("Nous avons bien recu votre declaration de sinistre. Certaines informations du dossier "
                     "necessitent une verification complementaire par nos services avant toute decision. "
                     "Cette verification est habituelle et ne prejuge pas de l'issue de votre dossier.")
    else:
        lines.append("Nous avons bien recu votre declaration de sinistre. Pour pouvoir l'instruire, un "
                     "gestionnaire va examiner votre dossier et pourra vous demander des pieces complementaires.")
    if decision.route != "fraud_review":   # pas de detail des signaux de fraude dans un courrier client
        lines += ["", "Motif : " + decision.explanation]
    if clauses:
        lines.append("Clauses du contrat concernees : " + ", ".join(clauses) + ".")
    lines += ["", "Vous pouvez contester cette decision ou nous transmettre tout element utile en repondant "
                  "a ce courrier.", "", "Veuillez agreer, Madame, Monsieur, nos salutations distinguees.",
              "", "Le service sinistres"]
    return "\n".join(lines)
