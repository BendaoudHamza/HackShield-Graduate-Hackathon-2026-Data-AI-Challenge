"""Writer agent: drafts the letter to the policyholder (French) from the final decision.

A deterministic template is always available. When an LLM is configured, it may rewrite the
letter in a warmer tone, but the result is accepted only if it cites a subset of the
decision's evidences and keeps the eligible amount; otherwise the template is used.
"""

from __future__ import annotations

from vericlaim.llm import LLMClient
from vericlaim.schemas import Decision, Letter

AGENT = "agent.writer"

SIGNATURE = "Le service sinistres"


def _amount(value: float) -> str:
    """French formatting: ``1550`` -> ``1 550 EUR``."""
    return f"{value:,.0f}".replace(",", " ") + " EUR"


def template_letter(decision: Decision) -> Letter:
    """Deterministic French letter for every decision/route combination."""
    claim = decision.claim_id
    clauses = ", ".join(decision.clause_ids)
    ref = f" (clauses {clauses})" if clauses else ""
    if decision.route == "fraud_review":
        subject = f"Dossier {claim} : vérifications complémentaires"
        body = (
            "Madame, Monsieur,\n\n"
            "Votre déclaration de sinistre nécessite des vérifications complémentaires avant "
            f"toute décision{ref}. Certains éléments du dossier doivent être rapprochés. Cette "
            "étape est une procédure normale et ne préjuge en rien de votre bonne foi. Un "
            "gestionnaire vous contactera prochainement.\n\n"
        )
    elif decision.route == "human_review":
        subject = f"Dossier {claim} : examen par un gestionnaire"
        body = (
            "Madame, Monsieur,\n\n"
            f"Votre dossier est transmis à un gestionnaire pour examen{ref}. "
            "Merci de nous transmettre, si ce n'est pas déjà fait, un devis de réparation et des "
            "photos des dommages afin d'accélérer le traitement.\n\n"
        )
    elif decision.coverage_decision == "covered":
        subject = f"Dossier {claim} : accord de prise en charge"
        amount = (
            f" pour un montant de {_amount(decision.eligible_amount_eur)}, franchise déduite"
            if decision.eligible_amount_eur is not None
            else ""
        )
        body = (
            "Madame, Monsieur,\n\n"
            f"Nous avons le plaisir de vous confirmer la prise en charge de votre sinistre{amount}"
            f"{ref}. Le règlement sera effectué dans les meilleurs délais.\n\n"
        )
    else:
        subject = f"Dossier {claim} : décision concernant votre sinistre"
        body = (
            "Madame, Monsieur,\n\n"
            f"Après examen, votre sinistre n'entre pas dans les garanties de votre contrat{ref}. "
            "Vous pouvez contester cette décision en nous adressant tout élément "
            "complémentaire.\n\n"
        )
    return Letter(
        claim_id=claim,
        language="fr",
        subject=subject,
        body=body + "Nous restons à votre disposition.\n\n" + SIGNATURE,
        cited_evidence_ids=sorted(decision.cited_evidence_ids),
    )


def _acceptable(letter: Letter, decision: Decision) -> bool:
    """An LLM letter may not cite new evidences nor drop or change the amount."""
    if not set(letter.cited_evidence_ids) <= decision.cited_evidence_ids:
        return False
    if decision.eligible_amount_eur is not None:
        digits = "".join(ch for ch in letter.body if ch.isdigit())
        if f"{decision.eligible_amount_eur:.0f}" not in digits:
            return False
    return letter.claim_id == decision.claim_id


async def write_letter(decision: Decision, llm: LLMClient | None = None) -> tuple[Letter, str]:
    """Draft the letter; returns ``(letter, method)`` with method ``template`` or ``llm``."""
    base = template_letter(decision)
    if llm is None or not llm.available:
        return base, "template"
    result = await llm.structured_or_fallback(
        [
            {
                "role": "system",
                "content": (
                    "Rewrite this French insurance letter in a clear, courteous tone. Keep the "
                    "decision, the clauses and the amount exactly. Never accuse the customer of "
                    "fraud. Keep cited_evidence_ids unchanged."
                ),
            },
            {"role": "user", "content": base.model_dump_json()},
        ],
        Letter,
        fallback=lambda: base,
    )
    if result.used_fallback or not _acceptable(result.output, decision):
        return base, "template"
    return result.output, "llm"
