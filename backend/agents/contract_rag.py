"""Hybrid contract RAG specialist (Ollama embeddings + BM25 offline fallback)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np
from rank_bm25 import BM25Okapi

from backend.config import (
    get_ollama_base_url,
    get_ollama_embed_model,
    get_ollama_num_gpu,
    is_offline_mode,
)
from backend.schemas import EvidenceItem

_DEFAULT_CONTRACT_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "data"
    / "synthetic-dataset"
    / "contracts"
    / "auto-policy-synthetic.md"
)
_CLAUSE_HEADER_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s*-\s*(.+)$")
_DEFAULT_TIMEOUT = httpx.Timeout(connect=1.5, read=30.0, write=10.0, pool=5.0)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_CLAUSE_EMBED_CACHE: dict[tuple[str, str], np.ndarray] = {}


def clear_clause_embedding_cache() -> None:
    """Clear cached normalized clause embeddings."""
    _CLAUSE_EMBED_CACHE.clear()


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
    current_id: str | None = None
    current_title: str | None = None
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
) -> tuple[tuple[ClauseChunk, ...], tuple[frozenset[str], ...], BM25Okapi | None]:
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
    bm25: BM25Okapi | None,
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


async def _post_embed_matrix(
    inputs: list[str],
    *,
    base_url: str,
    embed_model: str,
    timeout: httpx.Timeout,
    client: httpx.AsyncClient | None,
) -> np.ndarray | None:
    url = f"{base_url.rstrip('/')}/api/embed"
    payload: dict[str, object] = {"model": embed_model, "input": inputs}
    num_gpu = get_ollama_num_gpu()
    if num_gpu is not None:
        payload["options"] = {"num_gpu": num_gpu}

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

    return matrix


async def _fetch_embedding_scores(
    clauses: tuple[ClauseChunk, ...],
    query_text: str,
    *,
    base_url: str,
    embed_model: str,
    timeout: float | httpx.Timeout,
    client: httpx.AsyncClient | None,
    contract_path: str = "",
    offline: bool = False,
) -> np.ndarray | None:
    if offline or is_offline_mode():
        return None

    req_timeout = (
        timeout
        if isinstance(timeout, httpx.Timeout)
        else httpx.Timeout(
            connect=min(1.5, float(timeout)),
            read=float(timeout),
            write=min(10.0, float(timeout)),
            pool=5.0,
        )
    )
    query_input = f"task: search result | query: {query_text}"
    cache_key = (contract_path, embed_model) if contract_path else None
    cached_doc_vecs = _CLAUSE_EMBED_CACHE.get(cache_key) if cache_key else None

    if cached_doc_vecs is not None and cached_doc_vecs.shape[0] == len(clauses):
        q_matrix = await _post_embed_matrix(
            [query_input],
            base_url=base_url,
            embed_model=embed_model,
            timeout=req_timeout,
            client=client,
        )
        if q_matrix is None:
            return None
        q_vec = q_matrix[0]
        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0:
            return None
        if q_vec.shape[0] == cached_doc_vecs.shape[1]:
            cosine = cached_doc_vecs @ (q_vec / q_norm)
            return np.clip((cosine + 1.0) / 2.0, 0.0, 1.0)

    inputs = [
        query_input,
        *[f"title: none | text: {c.clause_id} - {c.title}. {c.text}" for c in clauses],
    ]
    matrix = await _post_embed_matrix(
        inputs,
        base_url=base_url,
        embed_model=embed_model,
        timeout=req_timeout,
        client=client,
    )
    if matrix is None:
        return None

    q_vec = matrix[0]
    doc_vecs = matrix[1:]
    q_norm = np.linalg.norm(q_vec)
    doc_norms = np.linalg.norm(doc_vecs, axis=1)
    if q_norm == 0 or np.any(doc_norms == 0):
        return None

    norm_doc_vecs = doc_vecs / doc_norms[:, None]
    if cache_key is not None:
        _CLAUSE_EMBED_CACHE[cache_key] = norm_doc_vecs

    cosine = norm_doc_vecs @ (q_vec / q_norm)
    return np.clip((cosine + 1.0) / 2.0, 0.0, 1.0)


async def retrieve_clauses(
    claim_id: str,
    query_text: str,
    top_k: int = 3,
    *,
    client: httpx.AsyncClient | None = None,
    contract_path: Path | None = None,
    timeout: float | httpx.Timeout = _DEFAULT_TIMEOUT,
    offline: bool = False,
) -> list[EvidenceItem]:
    """Retrieve the top-k relevant policy clauses as contract EvidenceItems."""
    resolved_contract = (contract_path or _DEFAULT_CONTRACT_PATH).resolve()
    clauses, token_sets, bm25 = _load_indexed_clauses(str(resolved_contract))
    if not clauses or top_k <= 0:
        return []

    lexical = _lexical_scores(token_sets, bm25, query_text)
    base_url = get_ollama_base_url()
    embed_model = get_ollama_embed_model()

    embed_scores = await _fetch_embedding_scores(
        clauses,
        query_text,
        base_url=base_url,
        embed_model=embed_model,
        timeout=timeout,
        client=client,
        contract_path=str(resolved_contract),
        offline=offline,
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
