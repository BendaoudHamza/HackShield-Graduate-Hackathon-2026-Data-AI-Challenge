"""Data models of the RAG module: contract clauses and retrieval hits."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from vericlaim.schemas.common import ClauseId, NonEmptyStr, StrictModel

RetrievalMethod = Literal["bm25", "hybrid", "hybrid+rerank"]
"""How a hit was scored: lexical only, lexical + dense (RRF), or reranked on top."""


class Clause(StrictModel):
    """One contract clause: the retrieval unit (one clause = one chunk)."""

    clause_id: ClauseId
    title: NonEmptyStr
    text: NonEmptyStr
    source_ref: NonEmptyStr = Field(description="e.g. 'auto-policy-synthetic.md#C-01'.")

    @property
    def full_text(self) -> str:
        """Title and body, as embedded, reranked and shown to the LLM."""
        return f"{self.title}. {self.text}"

    def lexical_text(self, title_weight: int = 2) -> str:
        """Text indexed by BM25, with the title repeated ``title_weight`` times.

        The title states what the clause is *about*; the body may merely mention other
        topics (C-02 mentions "collision" only to exclude it). Repeating the title is the
        classic field-boosting trick of lexical search engines.
        """
        return " ".join([self.title] * title_weight + [self.text])


class RetrievedClause(StrictModel):
    """A clause returned for a query, with the scores that ranked it."""

    clause: Clause
    score: float = Field(description="Final ranking score (higher is better).")
    confidence: float = Field(ge=0, le=1, description="Score mapped to [0, 1] for evidences.")
    method: RetrievalMethod
    bm25_score: float = 0.0
    bm25_rank: int | None = Field(default=None, ge=1)
    dense_rank: int | None = Field(default=None, ge=1)
    rerank_score: float | None = None
