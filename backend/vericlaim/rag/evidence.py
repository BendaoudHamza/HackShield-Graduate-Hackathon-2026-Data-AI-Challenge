"""Conversion of retrieved clauses into ``contract`` evidences for the EvidenceStore."""

from __future__ import annotations

from collections.abc import Iterable

from vericlaim.rag.models import RetrievedClause
from vericlaim.schemas import Evidence


def clause_evidence_id(clause_id: str) -> str:
    """Evidence id of a clause: ``C-01`` -> ``ev-contract-c-01``."""
    return f"ev-contract-{clause_id.lower()}"


def to_evidence(hit: RetrievedClause) -> Evidence:
    """Build the ``contract`` evidence of one retrieved clause.

    The evidence ``claim`` holds the full clause text, so that the blind arbiter (which reads
    only the EvidenceStore) can reason on the contract wording itself.
    """
    clause = hit.clause
    return Evidence(
        evidence_id=clause_evidence_id(clause.clause_id),
        source_type="contract",
        source_ref=clause.source_ref,
        claim=f"Clause {clause.clause_id} ({clause.title}): {clause.text}",
        confidence=hit.confidence,
        attributes={
            "clause_id": clause.clause_id,
            "title": clause.title,
            "retrieval_method": hit.method,
            "retrieval_score": round(hit.score, 6),
        },
    )


def to_evidences(hits: Iterable[RetrievedClause]) -> list[Evidence]:
    """Convert hits to evidences, keeping the best hit when a clause appears twice."""
    best: dict[str, RetrievedClause] = {}
    for hit in hits:
        current = best.get(hit.clause.clause_id)
        if current is None or hit.confidence > current.confidence:
            best[hit.clause.clause_id] = hit
    return [to_evidence(h) for h in sorted(best.values(), key=lambda h: h.clause.clause_id)]
