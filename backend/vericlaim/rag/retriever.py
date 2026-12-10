"""Hybrid clause retriever: BM25 + dense embeddings fused with RRF, then optional reranking.

Pipeline for one query:

1. **BM25** over the tokenized clauses (always available).
2. **Dense** cosine similarity with bge embeddings (only if an encoder is available).
3. **Reciprocal Rank Fusion**: ``score = sum(1 / (k + rank))`` over the two rankings.
4. **Reranking** of the fused candidates with a cross-encoder (only if available).

Without the ``ml`` extra the retriever runs in BM25-only mode and drops clauses that share no
term with the query, so an unrelated query returns nothing rather than noise.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from vericlaim.config import Settings, get_settings
from vericlaim.rag.chunker import load_contract
from vericlaim.rag.dense import Encoder, Reranker, cosine, load_encoder, load_reranker, sigmoid
from vericlaim.rag.models import Clause, RetrievalMethod, RetrievedClause
from vericlaim.rag.text import tokenize

logger = logging.getLogger(__name__)

#: Standard RRF constant (Cormack et al., 2009).
RRF_K = 60


def _ranks(scores: Sequence[float]) -> list[int]:
    """1-based rank of each item for descending scores (ties keep document order)."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    ranks = [0] * len(scores)
    for position, index in enumerate(order, start=1):
        ranks[index] = position
    return ranks


class ContractRetriever:
    """Retrieves the contract clauses relevant to a query."""

    def __init__(
        self,
        clauses: Sequence[Clause],
        encoder: Encoder | None = None,
        reranker: Reranker | None = None,
        rrf_k: int = RRF_K,
    ) -> None:
        """Index ``clauses``.

        Args:
            clauses: Clauses from :func:`vericlaim.rag.chunker.load_contract`.
            encoder: Optional dense encoder (bge); enables hybrid retrieval.
            reranker: Optional cross-encoder; reorders the fused candidates.
            rrf_k: RRF smoothing constant.
        """
        if not clauses:
            raise ValueError("cannot build a retriever without clauses")
        self.clauses = list(clauses)
        self.encoder = encoder
        self.reranker = reranker
        self.rrf_k = rrf_k
        self._lexical = [tokenize(c.lexical_text()) for c in self.clauses]
        self._bm25 = BM25Okapi(self._lexical)
        self._doc_vectors = (
            encoder.encode_documents([c.full_text for c in self.clauses]) if encoder else None
        )

    @property
    def method(self) -> RetrievalMethod:
        """Retrieval mode in use, derived from the available components."""
        if self.encoder is None:
            return "bm25"
        return "hybrid+rerank" if self.reranker is not None else "hybrid"

    def get(self, clause_id: str) -> Clause | None:
        """Return a clause by id (``C-01``...), or ``None``."""
        return next((c for c in self.clauses if c.clause_id == clause_id), None)

    def retrieve(self, query: str, top_k: int = 3) -> list[RetrievedClause]:
        """Return up to ``top_k`` clauses for ``query``, best first.

        In BM25-only mode, clauses with no lexical overlap are never returned. An empty or
        stopword-only query returns an empty list.
        """
        tokens = tokenize(query)
        if not tokens or top_k < 1:
            return []

        bm25 = [float(s) for s in self._bm25.get_scores(tokens)]
        bm25_ranks = _ranks(bm25)
        overlap = [bool(set(tokens) & set(doc)) for doc in self._lexical]

        if self._doc_vectors is None or self.encoder is None:
            candidates = [i for i in range(len(self.clauses)) if overlap[i]]
            fused = {i: bm25[i] for i in candidates}
            dense_ranks: list[int] | None = None
        else:
            query_vector = self.encoder.encode_queries([query])[0]
            dense = [cosine(query_vector, v) for v in self._doc_vectors]
            dense_ranks = _ranks(dense)
            # A ranker only votes for the documents it actually retrieved: a clause without
            # any query term gets no BM25 contribution (its BM25 "rank" would be arbitrary).
            fused = {
                i: (1 / (self.rrf_k + bm25_ranks[i]) if overlap[i] else 0.0)
                + 1 / (self.rrf_k + dense_ranks[i])
                for i in range(len(self.clauses))
            }

        ranked = sorted(fused, key=lambda i: -fused[i])
        rerank: dict[int, float] = {}
        if self.reranker is not None and ranked:
            pool = ranked[: max(top_k * 2, top_k)]
            scores = self.reranker.score(query, [self.clauses[i].full_text for i in pool])
            rerank = dict(zip(pool, scores, strict=True))
            ranked = sorted(pool, key=lambda i: -rerank[i])

        selected = ranked[:top_k]
        best = max((fused[i] for i in selected), default=0.0)
        return [
            RetrievedClause(
                clause=self.clauses[i],
                score=rerank.get(i, fused[i]),
                confidence=self._confidence(rerank.get(i), fused[i], best),
                method=self.method,
                bm25_score=bm25[i],
                bm25_rank=bm25_ranks[i] if overlap[i] else None,
                dense_rank=dense_ranks[i] if dense_ranks else None,
                rerank_score=rerank.get(i),
            )
            for i in selected
        ]

    @staticmethod
    def _confidence(rerank_score: float | None, fused: float, best: float) -> float:
        """Map scores to [0, 1]: sigmoid of the reranker logit, else relative to the best hit.

        The relative mapping (0.5 + 0.45 * score / best) is a heuristic: the best lexical or
        fused hit gets 0.95, weaker hits decrease towards 0.5.
        """
        if rerank_score is not None:
            return round(sigmoid(rerank_score), 4)
        if best <= 0:
            return 0.5
        return round(0.5 + 0.45 * max(fused, 0.0) / best, 4)


def build_retriever(settings: Settings | None = None) -> ContractRetriever:
    """Build a retriever for ``CONTRACT_PATH``, with dense models if enabled and installed."""
    cfg = settings or get_settings()
    clauses = load_contract(Path(cfg.contract_path))
    encoder = load_encoder(cfg.rag_dense_model) if cfg.rag_use_dense else None
    reranker = load_reranker(cfg.rag_reranker_model) if encoder is not None else None
    retriever = ContractRetriever(clauses, encoder=encoder, reranker=reranker)
    logger.info("contract retriever ready: %d clauses, mode=%s", len(clauses), retriever.method)
    return retriever


@lru_cache(maxsize=1)
def get_retriever() -> ContractRetriever:
    """Process-wide retriever built from the default settings (models are loaded once)."""
    return build_retriever()
