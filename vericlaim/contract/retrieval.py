"""Hybrid clause retrieval: BM25 (keywords) + dense embeddings (meaning), fused by RRF.

Everything stays in memory: the contract has a handful of clauses, so a NumPy
matrix replaces a vector database. Dense retrieval uses ``bge-small-en-v1.5``
through sentence-transformers when the model is available locally (or can be
downloaded once); otherwise retrieval falls back to BM25 alone and says so.
Ranking is deterministic: fused ties are broken by dense score, then BM25 score, then
clause order in the contract.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import numpy as np
from rank_bm25 import BM25Okapi

from vericlaim.contract.clauses import ContractIndex

log = logging.getLogger("vericlaim.contract")

RRF_K = 60  # standard reciprocal-rank-fusion constant
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # bge v1.5 query instruction

# Function words only. Negations ("not", "no", "without") are kept: they carry clause meaning.
STOPWORDS = frozenset(
    "a an and are as at be been by for from has have in is it its of on or that the this to was were when "
    "which with".split()
)


def _stem(token: str) -> str:
    """Very light plural folding so 'dates'/'date' and 'contradictions'/'contradiction' match."""
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens; underscores split words (``collision_damage`` -> collision, damage)."""
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


class Embedder(Protocol):
    """Turns texts into L2-normalised vectors (one row per text)."""

    name: str

    def encode_queries(self, texts: Sequence[str]) -> np.ndarray: ...

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    """``bge-small-en-v1.5`` (or another sentence-transformers model) on CPU."""

    def __init__(self, model_name: str, model: object):
        self.name = model_name
        self._model = model
        self._query_prefix = BGE_QUERY_PREFIX if "bge-" in model_name.lower() else ""

    def _encode(self, texts: Sequence[str]) -> np.ndarray:
        vectors = self._model.encode(list(texts), normalize_embeddings=True, show_progress_bar=False)  # type: ignore[attr-defined]
        return np.asarray(vectors, dtype=np.float32)

    def encode_queries(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode([self._query_prefix + t for t in texts])

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        return self._encode(texts)


@lru_cache(maxsize=4)
def load_embedder(model_name: str) -> tuple[SentenceTransformerEmbedder | None, str | None]:
    """Load a model once per process. Returns (embedder, None) or (None, reason it is unavailable).

    Tries the local cache first (no network); downloads only if the model is not cached.
    """
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        return None, f"sentence-transformers is not installed ({exc})"
    try:
        model = SentenceTransformer(model_name, device="cpu", local_files_only=True)
    except Exception:  # not cached yet
        try:
            model = SentenceTransformer(model_name, device="cpu")
        except Exception as exc:
            return None, f"embedding model '{model_name}' unavailable: {type(exc).__name__}: {exc}"
    return SentenceTransformerEmbedder(model_name, model), None


@dataclass(frozen=True)
class ClauseHit:
    """One ranked clause. ``bm25_rank``/``dense_rank`` are None when that ranker did not rank it."""

    clause_id: str
    rank: int
    score: float  # fused RRF score
    bm25_rank: int | None
    bm25_score: float
    dense_rank: int | None
    dense_score: float | None


class HybridRetriever:
    """BM25 + optional dense retrieval over a ``ContractIndex``, fused with reciprocal-rank fusion."""

    def __init__(self, index: ContractIndex, embedder: Embedder | None = None, *, rrf_k: int = RRF_K,
                 dense_unavailable_reason: str | None = None):
        self.index = index
        self.rrf_k = rrf_k
        self._order = {c.clause_id: i for i, c in enumerate(index)}
        self._bm25 = BM25Okapi([tokenize(c.searchable_text) for c in index])
        self.embedder: Embedder | None = None
        self._doc_vectors: np.ndarray | None = None
        self.dense_error = dense_unavailable_reason
        if embedder is not None:
            try:
                vectors = np.asarray(embedder.encode_documents([c.searchable_text for c in index]), dtype=np.float32)
                if vectors.shape[0] != len(index):
                    raise ValueError(f"expected {len(index)} vectors, got {vectors.shape[0]}")
                self._doc_vectors, self.embedder, self.dense_error = vectors, embedder, None
            except Exception as exc:
                self.dense_error = f"dense encoding failed: {type(exc).__name__}: {exc}"
                log.warning("contract retrieval falls back to BM25 only: %s", self.dense_error)

    @property
    def mode(self) -> str:
        return "hybrid" if self.embedder is not None else "bm25"

    def _ranking(self, scores: Sequence[float], *, positive_only: bool) -> list[tuple[str, float]]:
        ids = self.index.ids
        pairs = [(ids[i], float(s)) for i, s in enumerate(scores) if not positive_only or s > 0]
        return sorted(pairs, key=lambda p: (-p[1], self._order[p[0]]))

    def search(self, query: str, top_k: int = 3) -> list[ClauseHit]:
        """The ``top_k`` best clauses for ``query``. An empty query returns no hit."""
        if not query.strip() or top_k <= 0:
            return []
        bm25 = self._ranking(self._bm25.get_scores(tokenize(query)), positive_only=True)
        bm25_rank = {cid: r for r, (cid, _) in enumerate(bm25, 1)}
        bm25_score = dict(bm25)

        dense_rank: dict[str, int] = {}
        dense_score: dict[str, float] = {}
        if self.embedder is not None and self._doc_vectors is not None:
            try:
                q = np.asarray(self.embedder.encode_queries([query]), dtype=np.float32)[0]
                dense = self._ranking(self._doc_vectors @ q, positive_only=False)
                dense_rank = {cid: r for r, (cid, _) in enumerate(dense, 1)}
                dense_score = dict(dense)
            except Exception as exc:  # one failed query does not break retrieval
                log.warning("dense query encoding failed, BM25 only for this query: %s", exc)

        fused = {}
        for cid in self.index.ids:
            score = sum(1.0 / (self.rrf_k + r[cid]) for r in (bm25_rank, dense_rank) if cid in r)
            if score > 0:
                fused[cid] = score
        # RRF over two rankers ties when they disagree symmetrically (ranks 1+2 vs 2+1): break ties by
        # semantic similarity, then keyword score, then contract order, so the result never depends on luck.
        ordered = sorted(fused, key=lambda cid: (-round(fused[cid], 12), -dense_score.get(cid, float("-inf")),
                                                 -bm25_score.get(cid, 0.0), self._order[cid]))[:top_k]
        return [
            ClauseHit(clause_id=cid, rank=i, score=round(fused[cid], 6), bm25_rank=bm25_rank.get(cid),
                      bm25_score=round(bm25_score.get(cid, 0.0), 6), dense_rank=dense_rank.get(cid),
                      dense_score=round(dense_score[cid], 6) if cid in dense_score else None)
            for i, cid in enumerate(ordered, 1)
        ]


def build_retriever(index: ContractIndex, embedding_model: str | None) -> HybridRetriever:
    """Hybrid retriever when the model loads, BM25-only otherwise (reason kept in ``dense_error``)."""
    if not embedding_model:
        return HybridRetriever(index, dense_unavailable_reason="dense retrieval disabled by configuration")
    embedder, reason = load_embedder(embedding_model)
    if embedder is None:
        log.warning("contract retrieval falls back to BM25 only: %s", reason)
    return HybridRetriever(index, embedder, dense_unavailable_reason=reason)
