"""Agent Police (CODE pur) : ecrit les faits de la police dans l'EvidenceStore.

Les regles et l'arbitre ne lisent que le store : les garanties, la franchise et les dates
de la police doivent donc y figurer (source_type `contract`).
"""
from __future__ import annotations

from ..interfaces import ClaimContext
from ..schemas import Evidence


def policy_agent(ctx: ClaimContext) -> list[Evidence]:
    p = ctx.policy
    if p is None:  # police inconnue : traite par la validation (invalid_input)
        return []
    ref = f"policies.json#{p.policy_id}"
    return [
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=f"{ref}/coverage",
            claim=f"La police {p.policy_id} ({p.product}) couvre : {', '.join(p.coverage)}.",
            confidence=1.0,
            attributes={"policy_id": p.policy_id, "product": p.product, "coverage": list(p.coverage)},
        ),
        Evidence(
            evidence_id="ev-policy-deductible",
            source_type="contract",
            source_ref=f"{ref}/deductible_eur",
            claim=f"La franchise de la police est de {p.deductible_eur:g} EUR.",
            confidence=1.0,
            attributes={"deductible_eur": float(p.deductible_eur)},
        ),
        Evidence(
            evidence_id="ev-policy-period",
            source_type="contract",
            source_ref=f"{ref}/effective_from..effective_to",
            claim=f"La police est valide du {p.effective_from.isoformat()} au {p.effective_to.isoformat()}.",
            confidence=1.0,
            attributes={
                "effective_from": p.effective_from.isoformat(),
                "effective_to": p.effective_to.isoformat(),
            },
        ),
    ]