"""Citation validator (owner: AI). A decision citing something unknown is rejected."""
from __future__ import annotations

from .contract import ClauseIndex
from .schemas import Decision, EvidenceStore


def invalid_citations(decision: Decision, store: EvidenceStore, clauses: ClauseIndex) -> list[str]:
    valid = store.ids() | clauses.ids
    return [c for c in decision.citations if c not in valid]
