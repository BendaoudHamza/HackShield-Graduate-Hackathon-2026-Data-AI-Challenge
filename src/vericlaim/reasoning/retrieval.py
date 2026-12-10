"""Lexical clause retrieval over the policy registry.

BM25 over normalised, stop-word filtered tokens. The retriever is deterministic and
runs fully offline; a dense reranker can refine its output when the optional extra is
installed. Scores are raw BM25 values and are only meaningful relative to each other
within one query.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict
from rank_bm25 import BM25Okapi

from vericlaim.agents.common import fold_text
from vericlaim.reasoning.clauses import Clause, ClauseRegistry

_STOPWORDS = frozenset(
    {
        "le", "la", "les", "un", "une", "des", "de", "du", "au", "aux", "et", "ou",
        "en", "dans", "pour", "sur", "par", "avec", "sans", "est", "sont", "etre",
        "a", "il", "elle", "on", "ce", "cette", "ces", "que", "qui", "ne", "pas",
        "the", "of", "to", "and", "or", "in", "for", "on", "with", "without", "is",
        "are", "be", "an", "when", "that", "this", "it",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Fold, split and filter tokens for BM25 indexing and queries."""
    return [
        token
        for token in _TOKEN_RE.findall(fold_text(text))
        if len(token) > 1 and token not in _STOPWORDS
    ]


class RetrievedClause(BaseModel):
    """A clause with its relevance score and rank for one query."""

    model_config = ConfigDict(extra="forbid")

    clause: Clause
    score: float
    rank: int = 0


class ClauseRetriever:
    """BM25 retrieval over a clause registry."""

    def __init__(self, registry: ClauseRegistry) -> None:
        self.registry = registry
        corpus = [
            tokenize(f"{clause.title} {clause.text}") for clause in registry.all()
        ]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, top_k: int = 3) -> list[RetrievedClause]:
        """Return the best matching clauses, best first, with positive scores."""
        if self._bm25 is None:
            return []
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(
            zip(self.registry.all(), scores),
            key=lambda pair: pair[1],
            reverse=True,
        )
        results: list[RetrievedClause] = []
        for index, (clause, score) in enumerate(ranked[:top_k]):
            if score <= 0:
                continue
            results.append(
                RetrievedClause(clause=clause, score=round(float(score), 4), rank=len(results))
            )
        return results
