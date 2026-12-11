"""Validateur de citations (regles N3, N4).

Une citation est valide si :
- c'est un evidence_id ("ev-...") present dans l'EvidenceStore ;
- ou une clause ("C-0x") qui existe dans le contrat ET a ete retrouvee par le
  raisonneur de contrat (preuve ev-contract-c-0x presente dans l'EvidenceStore).
Toute autre citation -> etat `citation_invalid`, journalise, puis regeneration.
Apres `max_attempts` echecs, les citations invalides sont retirees et le dossier
part en revue humaine : une decision ne sort jamais avec une citation inventee.
"""
from __future__ import annotations

import logging
import re
from typing import Callable

from vericlaim.schemas import Decision, ErrorState, EvidenceStore

log = logging.getLogger("vericlaim.citations")
CLAUSE_RE = re.compile(r"^C-\d{2}$")


def validate_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[str]:
    """Renvoie la liste des citations invalides (vide = tout est valide)."""
    ids = store.ids()
    bad = []
    for c in decision.citations:
        if c.startswith("ev-"):
            ok = c in ids
        elif CLAUSE_RE.match(c):
            ok = c in clause_ids and f"ev-contract-{c.lower()}" in ids
        else:
            ok = False
        if not ok:
            bad.append(c)
    if not decision.citations:
        bad.append("<aucune citation>")
    return bad


def decide_with_validation(store: EvidenceStore, clause_ids: set[str],
                           arbiter: Callable[..., Decision], max_attempts: int = 2
                           ) -> tuple[Decision, list[dict]]:
    """Appelle l'arbitre, rejette les citations invalides et regenere. Renvoie (decision, journal)."""
    journal: list[dict] = []
    rejected: set[str] = set()
    decision = None
    for attempt in range(1, max_attempts + 1):
        decision = arbiter(store, rejected=set(rejected))
        bad = validate_citations(decision, store, clause_ids)
        if not bad:
            journal.append({"attempt": attempt, "status": "valid", "citations": decision.citations})
            return decision, journal
        log.warning("citation_invalid pour %s (tentative %d) : %s", store.claim_id, attempt, bad)
        journal.append({"attempt": attempt, "status": ErrorState.CITATION_INVALID.value, "rejected": bad})
        rejected |= set(bad)

    # Echec persistant : on retire les citations fausses et on envoie en revue humaine.
    clean = [c for c in decision.citations if c not in rejected]
    decision = decision.model_copy(update={
        "citations": clean,
        "decision": "undetermined",
        "route": "human_review" if decision.route != "fraud_review" else "fraud_review",
        "needs_human_review": True,
        "confidence": min(decision.confidence, 0.5),
        "errors": list(dict.fromkeys(list(decision.errors) + [ErrorState.CITATION_INVALID,
                                                                ErrorState.NEEDS_HUMAN_REVIEW])),
        "explanation": decision.explanation + " Citations invalides retirees apres regeneration : "
                       "decision suspendue, revue humaine.",
    })
    journal.append({"attempt": "fallback", "status": "human_review", "citations": clean})
    return decision, journal
