import pytest

from backend.evidence.models import ContractClause
from backend.rag.hybrid import search_clauses_hybrid


class FakeEmbeddingProvider:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        assert len(texts) == 3
        return [
            [1.0, 0.0],
            [0.95, 0.05],
            [0.0, 1.0],
        ]


@pytest.mark.asyncio
async def test_hybrid_rag_combines_lexical_and_semantic_ranks() -> None:
    clauses = [
        ContractClause(clause_id="C-01", title="Collision", text="collision accident coverage", source_ref="policy.md#C-01"),
        ContractClause(clause_id="C-02", title="Exclusion", text="wear and tear exclusion", source_ref="policy.md#C-02"),
    ]
    result = await search_clauses_hybrid("collision damage", clauses, FakeEmbeddingProvider(), limit=2)

    assert [item.clause.clause_id for item in result] == ["C-01", "C-02"]
    assert result[0].lexical_rank == 1
    assert result[0].semantic_rank == 1
    assert result[0].clause.score == result[0].score


@pytest.mark.asyncio
async def test_hybrid_rag_handles_empty_input_without_api_call() -> None:
    assert await search_clauses_hybrid("", [], FakeEmbeddingProvider()) == []
