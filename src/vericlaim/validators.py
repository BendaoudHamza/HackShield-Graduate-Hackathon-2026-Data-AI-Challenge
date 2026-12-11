"""Citation validators (owner: AI).

Level 1 - existence: every cited id is an evidence in the store or a clause RETRIEVED for this claim.
Level 2 - support : the cited clauses actually back the conclusion (route/decision), checked on clause text.
A decision failing either level is rejected (status citation_invalid) and sent to a human.
"""
from __future__ import annotations

import re

from .contract import ClauseIndex
from .schemas import Decision, EvidenceStore

_CLAUSE_ID = re.compile(r"^C-\d+$")

# what a clause text must contain to support each conclusion
SUPPORT_KEYWORDS = {
    "not_covered_excluded": ("exclud",),
    "fraud_review": ("fraud review",),
    "human_review": ("human review",),
    "covered": ("covered", "deductible"),
}


def invalid_citations(decision: Decision, store: EvidenceStore, clauses: ClauseIndex) -> list[str]:
    valid = store.ids() | (store.clause_ids() & clauses.ids)
    return [c for c in decision.citations if c not in valid]


def unsupported_conclusion(decision: Decision, clauses: ClauseIndex) -> str | None:
    """Returns a reason if the cited clauses do not back the decision, else None."""
    cited = [clauses.get(c) for c in decision.citations if _CLAUSE_ID.match(c)]
    text = " ".join(c.text.lower() for c in cited if c)
    if decision.route == "fraud_review":
        needed = SUPPORT_KEYWORDS["fraud_review"]
    elif decision.route == "human_review":
        needed = SUPPORT_KEYWORDS["human_review"]
    elif decision.decision == "not_covered" and any(c and "exclud" in c.text.lower() for c in cited):
        return None
    elif decision.decision == "not_covered":
        needed = ("covered",)  # coverage-condition clause (C-01)
    else:
        needed = SUPPORT_KEYWORDS["covered"]
    missing = [k for k in needed if k not in text]
    return f"clauses citees ne soutiennent pas la conclusion (termes absents: {missing})" if missing else None
