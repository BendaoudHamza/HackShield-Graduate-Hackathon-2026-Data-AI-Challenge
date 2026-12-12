"""The citation validator: a decision may only cite records of its EvidenceStore and clauses of the policy's general
conditions (RESULTS_EXPECTATIONS: "100 % des citations doivent pointer vers une preuve existante").
"""

from __future__ import annotations

from collections.abc import Collection

from vericlaim.models import DecisionRecord, EvidenceStore


def unknown_citations(record: DecisionRecord, store: EvidenceStore, clause_ids: Collection[str]) -> list[str]:
    """The cited ids that are neither an evidence id of the store nor a clause id."""
    known = {e.evidence_id for e in store.evidences} | set(clause_ids)
    return [c for c in record.citations if c not in known]


def checked(record: DecisionRecord, store: EvidenceStore, clause_ids: Collection[str]) -> DecisionRecord:
    """The record as it is when every citation exists. Otherwise a person decides (citation_invalid), the unknown
    ids are dropped, and the proposed decision is kept in the explanation for the reviewer.
    """
    unknown = unknown_citations(record, store, clause_ids)
    if not unknown:
        return record
    valid = [c for c in record.citations if c not in unknown]
    return DecisionRecord(**{
        **record.model_dump(),
        "decision": "undetermined", "route": "human_review", "needs_human_review": True, "eligible_amount_eur": None,
        "error_state": "citation_invalid",
        "citations": valid or [e.evidence_id for e in store.evidences][:1] or sorted(clause_ids)[:1],
        "explanation": f"A person must decide this claim: the decision cited {', '.join(unknown)}, which is not in "
                       f"the EvidenceStore or the general conditions. Proposed: {record.explanation}",
    })
