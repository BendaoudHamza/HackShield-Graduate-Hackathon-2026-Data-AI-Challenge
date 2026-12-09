"""Projet de lettre a l'assure (gabarit deterministe, a relire par un gestionnaire)."""

from __future__ import annotations

from .models import Decision


def draft(decision: Decision) -> str:
    head = f"Objet : votre dossier de sinistre {decision.claim_id}\n\nMadame, Monsieur,\n\n"
    tail = ("\n\nCe projet de lettre a ete genere automatiquement et doit etre valide par un gestionnaire "
            "avant envoi.\n\nCordialement,\nService Sinistres (prototype VeriClaim - donnees synthetiques)")
    refs = ", ".join(c for c in decision.citations if not c.startswith("ev-"))
    if decision.route == "automatic" and decision.decision == "covered":
        body = (f"Nous avons le plaisir de vous informer que votre sinistre est pris en charge. "
                f"Le montant indemnisable s'eleve a {decision.eligible_amount_eur:g} EUR, franchise deduite "
                f"(clauses {refs}).")
    elif decision.route == "automatic" and decision.decision == "not_covered":
        body = (f"Apres examen, nous ne pouvons pas donner une suite favorable a votre demande : "
                f"{decision.explanation} (clauses {refs}). Vous pouvez contester cette decision en nous "
                f"transmettant tout element complementaire.")
    elif decision.route == "fraud_review":
        # formulation neutre : jamais d'accusation (C-04)
        body = ("Votre dossier necessite des verifications complementaires avant qu'une decision puisse etre "
                "prise. Un gestionnaire pourra vous contacter afin de completer certaines informations.")
    else:
        body = ("Votre dossier est en cours d'examen par un gestionnaire. "
                + (f"Afin de poursuivre son traitement, merci de nous transmettre : "
                   f"{decision.explanation.split(':', 1)[-1].strip()}" if "manquantes" in " ".join(
                       r.text for r in decision.reasons) else "Nous reviendrons vers vous rapidement."))
    return head + body + tail
