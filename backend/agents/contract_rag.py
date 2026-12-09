"""Hybrid contract RAG specialist (Ollama embeddings + BM25 offline fallback)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

import httpx
import numpy as np
from rank_bm25 import BM25Okapi

from backend.schemas import EvidenceItem

_DEFAULT_CONTRACT_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "data"
    / "synthetic-dataset"
    / "contracts"
    / "auto-policy-synthetic.md"
)
_CLAUSE_HEADER_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s*-\s*(.+)$")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class ClauseChunk:
    """Single parsed contract clause."""

    clause_id: str
    title: str
    text: str


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def parse_contract_clauses(contract_path: Path) -> list[ClauseChunk]:
    """Parse markdown policy document into structured ClauseChunk items."""
    lines = contract_path.read_text(encoding="utf-8").splitlines()
    chunks: list[ClauseChunk] = []
    current_id: Optional[str] = None
    current_title: Optional[str] = None
    body_lines: list[str] = []

    def _flush() -> None:
        if current_id is not None and current_title is not None:
            body = " ".join(line.strip() for line in body_lines if line.strip())
            if body:
                chunks.append(
                    ClauseChunk(clause_id=current_id, title=current_title, text=body)
                )

    for line in lines:
        match = _CLAUSE_HEADER_RE.match(line.strip())
        if match:
            _flush()
            current_id = match.group(1).strip()
            current_title = match.group(2).strip()
            body_lines = []
        elif current_id is not None:
            body_lines.append(line)

    _flush()
    return chunks


@lru_cache(maxsize=4)
def _load_indexed_clauses(
    contract_path_str: str,
) -> tuple[tuple[ClauseChunk, ...], tuple[frozenset[str], ...], Optional[BM25Okapi]]:
    clauses = tuple(parse_contract_clauses(Path(contract_path_str)))
    if not clauses:
        return (), (), None
    corpus_tokens = [
        _tokenize(f"{c.clause_id} {c.title} {c.text}") for c in clauses
    ]
    token_sets = tuple(frozenset(tokens) for tokens in corpus_tokens)
    return clauses, token_sets, BM25Okapi(corpus_tokens)


def _lexical_scores(
    token_sets: tuple[frozenset[str], ...],
    bm25: Optional[BM25Okapi],
    query_text: str,
) -> np.ndarray:
    if not token_sets or bm25 is None:
        return np.array([], dtype=np.float64)

    query_tokens = _tokenize(query_text)
    if not query_tokens:
        return np.ones(len(token_sets), dtype=np.float64) * 0.5

    raw_bm25 = np.maximum(np.asarray(bm25.get_scores(query_tokens), dtype=np.float64), 0.0)
    max_bm25 = float(np.max(raw_bm25))
    bm25_norm = raw_bm25 / max_bm25 if max_bm25 > 0 else np.zeros_like(raw_bm25)

    q_set = set(query_tokens)
    overlap = np.asarray(
        [len(q_set & doc_set) / len(q_set) for doc_set in token_sets],
        dtype=np.float64,
    )
    max_overlap = float(np.max(overlap))
    overlap_norm = overlap / max_overlap if max_overlap > 0 else overlap

    return 0.5 * bm25_norm + 0.5 * overlap_norm


async def _fetch_embedding_scores(
    clauses: tuple[ClauseChunk, ...],
    query_text: str,
    *,
    base_url: str,
    embed_model: str,
    timeout: float,
    client: Optional[httpx.AsyncClient],
) -> Optional[np.ndarray]:
    inputs = [
        f"task: search result | query: {query_text}",
        *[f"title: none | text: {c.clause_id} - {c.title}. {c.text}" for c in clauses],
    ]
    url = f"{base_url.rstrip('/')}/api/embed"
    payload = {"model": embed_model, "input": inputs}

    try:
        if client is not None:
            resp = await client.post(url, json=payload, timeout=timeout)
        else:
            async with httpx.AsyncClient(timeout=timeout) as local_client:
                resp = await local_client.post(url, json=payload)
    except httpx.RequestError:
        return None

    if resp.status_code != 200:
        return None

    try:
        embeddings = resp.json().get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(inputs):
            return None
        matrix = np.asarray(embeddings, dtype=np.float64)
        if (
            matrix.ndim != 2
            or matrix.shape[0] != len(inputs)
            or not np.all(np.isfinite(matrix))
        ):
            return None
    except (ValueError, TypeError):
        return None

    q_vec = matrix[0]
    doc_vecs = matrix[1:]
    q_norm = np.linalg.norm(q_vec)
    doc_norms = np.linalg.norm(doc_vecs, axis=1)
    if q_norm == 0 or np.any(doc_norms == 0):
        return None

    cosine = (doc_vecs @ q_vec) / (doc_norms * q_norm)
    return np.clip((cosine + 1.0) / 2.0, 0.0, 1.0)


async def retrieve_clauses(
    claim_id: str,
    query_text: str,
    top_k: int = 3,
    *,
    client: Optional[httpx.AsyncClient] = None,
    contract_path: Optional[Path] = None,
    timeout: float = 5.0,
) -> list[EvidenceItem]:
    """Retrieve the top-k relevant policy clauses as contract EvidenceItems."""
    resolved_contract = (contract_path or _DEFAULT_CONTRACT_PATH).resolve()
    clauses, token_sets, bm25 = _load_indexed_clauses(str(resolved_contract))
    if not clauses or top_k <= 0:
        return []

    lexical = _lexical_scores(token_sets, bm25, query_text)
    base_url = os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434"
    embed_model = os.getenv("EMBED_MODEL") or "embeddinggemma-2:270m"

    embed_scores = await _fetch_embedding_scores(
        clauses,
        query_text,
        base_url=base_url,
        embed_model=embed_model,
        timeout=timeout,
        client=client,
    )

    if embed_scores is not None:
        scores = 0.6 * embed_scores + 0.4 * lexical
        retrieval_mode = "hybrid"
    else:
        scores = lexical
        retrieval_mode = "bm25_fallback"

    ranked_indices = np.argsort(-scores, kind="stable")[:top_k]
    source_name = resolved_contract.name
    return [
        EvidenceItem(
            evidence_id=f"ev-contract-{clauses[idx].clause_id.lower().replace('-', '')}",
            source_type="contract",
            source_ref=f"{source_name}#{clauses[idx].clause_id}",
            claim=f"{clauses[idx].clause_id} - {clauses[idx].title}: {clauses[idx].text}",
            confidence=round(float(np.clip(scores[idx], 0.1, 1.0)), 4),
            attributes={
                "claim_id": claim_id,
                "clause_id": clauses[idx].clause_id,
                "title": clauses[idx].title,
                "text": clauses[idx].text,
                "retrieval_mode": retrieval_mode,
            },
        )
        for idx in ranked_indices
    ]
