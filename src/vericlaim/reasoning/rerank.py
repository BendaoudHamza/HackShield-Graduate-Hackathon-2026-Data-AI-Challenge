"""Optional dense reranking of retrieved clauses.

The reranker embeds the query and the candidate clause texts with a small multilingual
sentence-transformer and blends cosine similarity with the normalised BM25 scores. When
the optional dependency or the model is unavailable, candidates are returned unchanged
and the caller records that retrieval stayed lexical — the pipeline never depends on
the model being installable.
"""

from __future__ import annotations

from vericlaim.reasoning.retrieval import RetrievedClause

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def _dot(first, second) -> float:
    return sum(float(left) * float(right) for left, right in zip(first, second))


class DenseReranker:
    """Blend BM25 ranking with multilingual dense similarity."""

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        self.model_name = model_name
        self._model = None

    def _ensure_model(self) -> bool:
        if self._model is not None:
            return True
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            return False
        try:
            self._model = SentenceTransformer(self.model_name)
        except Exception:  # model download or load failure must not break claims
            return False
        return True

    @property
    def available(self) -> bool:
        """Whether dense reranking can currently run."""
        return self._model is not None

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedClause],
        top_k: int | None = None,
        weight: float = 0.5,
    ) -> tuple[list[RetrievedClause], bool]:
        """Rerank candidates; returns the new order and whether density was used."""
        if not candidates:
            return [], False
        if not self._ensure_model():
            return candidates, False

        texts = [
            f"{candidate.clause.title}. {candidate.clause.text}"
            for candidate in candidates
        ]
        embeddings = self._model.encode(  # type: ignore[union-attr]
            [query, *texts], normalize_embeddings=True
        )
        query_vector = embeddings[0]
        dense_scores = [
            _dot(query_vector, embedding) for embedding in embeddings[1:]
        ]

        bm25_scores = [candidate.score for candidate in candidates]
        low, high = min(bm25_scores), max(bm25_scores)
        span = high - low
        normalised_bm25 = [
            (score - low) / span if span > 0 else 1.0 for score in bm25_scores
        ]

        blended = [
            (1.0 - weight) * lexical + weight * dense
            for lexical, dense in zip(normalised_bm25, dense_scores)
        ]
        ordered = sorted(
            zip(candidates, blended), key=lambda pair: pair[1], reverse=True
        )
        result = [
            RetrievedClause(
                clause=candidate.clause,
                score=round(float(score), 4),
                rank=index,
            )
            for index, (candidate, score) in enumerate(ordered)
        ]
        if top_k is not None:
            result = result[:top_k]
        return result, True
