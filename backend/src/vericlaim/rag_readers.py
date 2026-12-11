"""The two neural readers of the policy RAG (spec 005, retrieval v2), both optional:

- dense search: `bge-m3` embeddings served by Ollama (/api/embed), compared by cosine;
- reranker: `bge-reranker-v2-m3`, a cross-encoder read by `transformers` (extra `rerank`), one score from 0 to 1 per
  question and clause.

Neither is needed for a decision: when one fails, the search goes on with the readers left, and the failure is
written on the records and in the agent run (vericlaim/policy_rag.py).
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Sequence
from typing import Protocol

import httpx

from vericlaim.config import Settings


class ReaderError(Exception):
    """A neural reader could not be reached or loaded."""


class Embedder(Protocol):
    model: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per text. Raises ReaderError when the model cannot be reached."""


class Reranker(Protocol):
    model: str

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """How well each text answers the query, from 0 to 1. Raises ReaderError when the model cannot be used."""


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity, put on 0 to 1 (a negative cosine is 0: the text is not about the question)."""
    norm = math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))
    return max(0.0, min(1.0, sum(x * y for x, y in zip(a, b, strict=True)) / norm)) if norm else 0.0


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> dict[str, float]:
    """Reciprocal rank fusion: each id gets the sum of 1 / (k + rank) over the rankings it appears in."""
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            fused[item] = fused.get(item, 0.0) + 1 / (k + rank)
    return fused


class OllamaEmbedder:
    """bge-m3 through Ollama. Clause vectors are kept (by text) so a contract is embedded once per process."""

    def __init__(self, settings: Settings, model: str, cache_size: int = 4096):
        self.settings, self.model, self.cache_size = settings, model, cache_size
        self._cache: OrderedDict[str, list[float]] = OrderedDict()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        todo = list(dict.fromkeys(t for t in texts if t not in self._cache))
        for start in range(0, len(todo), 32):
            batch = todo[start:start + 32]
            for text, vector in zip(batch, self._post(batch), strict=True):
                self._cache[text] = vector
        vectors = []
        for text in texts:
            self._cache.move_to_end(text)
            vectors.append(self._cache[text])
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)
        return vectors

    def _post(self, texts: list[str]) -> list[list[float]]:
        body = {"model": self.model, "input": texts, "keep_alive": self.settings.document_keep_alive}
        try:
            response = httpx.post(f"{self.settings.ollama_url}/api/embed", json=body,
                                  timeout=self.settings.llm_timeout_s)
        except httpx.HTTPError as exc:
            raise ReaderError(f"{self.model} not reachable at {self.settings.ollama_url}: {exc}") from exc
        if response.status_code != 200:
            raise ReaderError(f"{self.model} error {response.status_code}: {response.text[:200]}")
        vectors = response.json().get("embeddings") or []
        if len(vectors) != len(texts):
            raise ReaderError(f"{self.model} gave {len(vectors)} vectors for {len(texts)} texts")
        return vectors


class TransformersReranker:
    """bge-reranker-v2-m3 with `transformers`, loaded on first use: on the graphics card in float16 when it has room
    (about 1.2 GB), else on the processor (0.5 s per question of five clauses on this laptop). On a 6 GB card that
    already holds NuExtract3 and bge-m3 it does not fit (measured): `auto` then reads on the processor. Needs the
    extra `rerank` (uv sync --extra rerank) and the model files (about 2.3 GB, downloaded once from Hugging Face).
    """

    GPU_BYTES = 1_600_000_000  # the weights in float16 and room for one batch

    def __init__(self, model: str, device: str = "auto", max_length: int = 1024, batch_size: int = 16):
        self.model, self.device, self.max_length, self.batch_size = model, device, max_length, batch_size
        self._loaded = None

    def _load(self):
        if self._loaded is None:
            try:
                import torch
                from transformers import AutoModelForSequenceClassification, AutoTokenizer
            except ImportError as exc:
                raise ReaderError("the reranker needs the extra 'rerank': uv sync --extra rerank") from exc
            device = self.device
            if device == "auto":
                device = "cuda" if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > self.GPU_BYTES \
                    else "cpu"
            try:
                tokenizer = AutoTokenizer.from_pretrained(self.model)
                try:
                    network = self._network(torch, AutoModelForSequenceClassification, device)
                except torch.cuda.OutOfMemoryError:
                    if self.device != "auto":
                        raise
                    torch.cuda.empty_cache()
                    device, network = "cpu", self._network(torch, AutoModelForSequenceClassification, "cpu")
            except (OSError, ValueError, RuntimeError) as exc:
                raise ReaderError(f"{self.model} could not be loaded: {exc}") from exc
            self._loaded = (torch, tokenizer, network, device)
        return self._loaded

    def _network(self, torch, auto_model, device: str):
        dtype = torch.float16 if device == "cuda" else torch.float32
        return auto_model.from_pretrained(self.model, dtype=dtype).to(device).eval()

    @property
    def where(self) -> str | None:
        """The device the model was loaded on (None before the first question)."""
        return self._loaded[3] if self._loaded else None

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        torch = self._load()[0]
        try:
            return self._score(query, texts)
        except torch.cuda.OutOfMemoryError as exc:  # the card filled up since the model was loaded
            if self.device != "auto":
                raise ReaderError(f"{self.model} failed: {exc}") from exc
            _, tokenizer, network, _ = self._loaded
            torch.cuda.empty_cache()
            self._loaded = (torch, tokenizer, network.float().to("cpu"), "cpu")
        except RuntimeError as exc:
            raise ReaderError(f"{self.model} failed: {exc}") from exc
        try:
            return self._score(query, texts)
        except RuntimeError as exc:
            raise ReaderError(f"{self.model} failed: {exc}") from exc

    def _score(self, query: str, texts: Sequence[str]) -> list[float]:
        torch, tokenizer, network, device = self._loaded
        scores: list[float] = []
        with torch.no_grad():
            for start in range(0, len(texts), self.batch_size):
                pairs = [[query, text] for text in texts[start:start + self.batch_size]]
                batch = tokenizer(pairs, padding=True, truncation=True, max_length=self.max_length,
                                  return_tensors="pt").to(device)
                scores += torch.sigmoid(network(**batch).logits.view(-1).float()).tolist()
        return [round(s, 4) for s in scores]
