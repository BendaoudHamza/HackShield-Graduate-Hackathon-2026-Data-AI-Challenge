"""Contract clause retrieval with an explicit deterministic fallback."""

from __future__ import annotations

from backend.evidence.models import ContractClause
from backend.rag.contract import search_clauses
from backend.rag.hybrid import EmbeddingProvider, search_clauses_hybrid


class ContractReasoner:
    def __init__(self, clauses: list[ContractClause], embedding_provider: EmbeddingProvider | None = None):
        self.clauses = clauses
        self.embedding_provider = embedding_provider

    async def retrieve(self, query: str, limit: int = 3) -> list[ContractClause]:
        if self.embedding_provider is None:
            return search_clauses(query, self.clauses, limit=limit)
        ranked = await search_clauses_hybrid(query, self.clauses, self.embedding_provider, limit=limit)
        return [item.clause for item in ranked]


__all__ = ["ContractReasoner"]
