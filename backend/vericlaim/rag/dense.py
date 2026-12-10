"""Optional dense components: bge embeddings and a bge cross-encoder reranker.

They need the ``ml`` extra (``sentence-transformers``). Every loader returns ``None`` instead of
raising when the extra or the model is unavailable, and the retriever then falls back to BM25.
Any object implementing the :class:`Encoder` / :class:`Reranker` protocols can be injected
(tests use small fakes).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from typing import Any, Protocol

logger = logging.getLogger(__name__)

#: Instruction prepended to queries for bge English retrieval models.
BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class Encoder(Protocol):
    """Turns texts into L2-normalized embedding vectors."""

    def encode_queries(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed search queries."""
        ...

    def encode_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed documents (clauses)."""
        ...


class Reranker(Protocol):
    """Scores (query, passage) pairs; higher means more relevant."""

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return one relevance score per passage."""
        ...


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity of two vectors (robust to non-normalized input)."""
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def sigmoid(x: float) -> float:
    """Logistic function, used to map reranker logits to [0, 1]."""
    return 1.0 / (1.0 + math.exp(-x))


class SentenceTransformerEncoder:
    """bge bi-encoder through ``sentence-transformers`` (CPU is fine for a few clauses)."""

    def __init__(self, model_name: str, query_instruction: str = BGE_QUERY_INSTRUCTION) -> None:
        """Load ``model_name`` (downloaded to the Hugging Face cache on first use)."""
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.query_instruction = query_instruction if "bge" in model_name.lower() else ""
        self._model: Any = SentenceTransformer(model_name, device="cpu")

    def _encode(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self._model.encode(list(texts), normalize_embeddings=True)
        return [list(map(float, v)) for v in vectors]

    def encode_queries(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed queries with the bge retrieval instruction."""
        return self._encode([self.query_instruction + t for t in texts])

    def encode_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed clauses."""
        return self._encode(texts)


class CrossEncoderReranker:
    """bge cross-encoder reranker through ``sentence-transformers``."""

    def __init__(self, model_name: str) -> None:
        """Load ``model_name`` (downloaded to the Hugging Face cache on first use)."""
        from sentence_transformers import CrossEncoder

        self.model_name = model_name
        self._model: Any = CrossEncoder(model_name, device="cpu")

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return raw relevance logits, one per passage."""
        return [float(s) for s in self._model.predict([(query, p) for p in passages])]


def load_encoder(model_name: str) -> Encoder | None:
    """Load the bge encoder, or return ``None`` (logged) if the ``ml`` extra/model is missing."""
    try:
        return SentenceTransformerEncoder(model_name)
    except Exception as exc:  # ImportError, download or model errors
        logger.info("dense retrieval disabled (%s: %s)", type(exc).__name__, exc)
        return None


def load_reranker(model_name: str) -> Reranker | None:
    """Load the bge reranker, or return ``None`` (logged) if unavailable."""
    try:
        return CrossEncoderReranker(model_name)
    except Exception as exc:
        logger.info("reranker disabled (%s: %s)", type(exc).__name__, exc)
        return None
