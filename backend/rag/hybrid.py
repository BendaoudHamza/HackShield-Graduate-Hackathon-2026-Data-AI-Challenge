"""Hybrid lexical/semantic retrieval with reciprocal rank fusion."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from backend.evidence.models import ContractClause
from backend.rag.contract import search_clauses


class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True, slots=True)
class RankedClause:
    clause: ContractClause
    lexical_rank: int
    semantic_rank: int
    score: float


def _cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


async def search_clauses_hybrid(
    query: str,
    clauses: list[ContractClause],
    embedding_provider: EmbeddingProvider,
    *,
    limit: int = 3,
    rrf_k: int = 60,
) -> list[RankedClause]:
    if not query.strip() or not clauses:
        return []
    lexical = search_clauses(query, clauses, limit=len(clauses))
    lexical_positions = {item.clause_id: rank for rank, item in enumerate(lexical, start=1)}

    contents = [query, *[f"{item.title}\n{item.text}" for item in clauses]]
    vectors = await embedding_provider.embed(contents)
    query_vector, clause_vectors = vectors[0], vectors[1:]
    semantic = sorted(
        zip(clauses, clause_vectors, strict=True),
        key=lambda item: _cosine(query_vector, item[1]),
        reverse=True,
    )
    semantic_positions = {item.clause_id: rank for rank, (item, _) in enumerate(semantic, start=1)}

    fused = [
        RankedClause(
            clause=clause.model_copy(update={"score": 1 / (rrf_k + lexical_positions[clause.clause_id]) + 1 / (rrf_k + semantic_positions[clause.clause_id])}),
            lexical_rank=lexical_positions[clause.clause_id],
            semantic_rank=semantic_positions[clause.clause_id],
            score=1 / (rrf_k + lexical_positions[clause.clause_id]) + 1 / (rrf_k + semantic_positions[clause.clause_id]),
        )
        for clause in clauses
    ]
    return sorted(fused, key=lambda item: item.score, reverse=True)[:limit]
