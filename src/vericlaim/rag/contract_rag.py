"""Section-aware markdown policy parser and Hybrid BM25 + Cosine + FreeLLMAPI RRF retriever."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from vericlaim.llm.client import LiteLLMClient, LLMUnavailableError
from vericlaim.schemas.decision import PolicyClause

CLAUSE_HEADER_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s*[-–—:]\s*(.+)$", re.MULTILINE)
TOKEN_RE = re.compile(r"[a-z0-9_-]+")


def _tokenize(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return TOKEN_RE.findall(ascii_text)


def parse_contract_clauses(contract_path: Path) -> list[PolicyClause]:
    """Split a policy markdown contract cleanly on clause boundaries."""
    raw = contract_path.read_text(encoding="utf-8")
    matches = list(CLAUSE_HEADER_RE.finditer(raw))
    clauses: list[PolicyClause] = []
    for idx, match in enumerate(matches):
        clause_id = match.group(1).strip()
        title = match.group(2).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        body = raw[start:end].strip()
        clauses.append(PolicyClause(clause_id=clause_id, title=title, text=body))
    return clauses


class HybridContractRAG:
    """Hybrid BM25 + TF-IDF + optional FreeLLMAPI dense embeddings fused with RRF."""

    def __init__(self, contract_path: Path) -> None:
        self.contract_path = contract_path
        self.clauses: list[PolicyClause] = parse_contract_clauses(contract_path)
        self._corpus_texts = [f"{c.clause_id} {c.title} {c.text}" for c in self.clauses]
        tokenized = [_tokenize(txt) for txt in self._corpus_texts]
        self._bm25 = BM25Okapi(tokenized) if tokenized else None
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), analyzer="word")
        self._tfidf_matrix = (
            self._vectorizer.fit_transform(self._corpus_texts) if self._corpus_texts else None
        )
        self._dense_clause_matrix: np.ndarray | None = None

    def clause_ids(self) -> set[str]:
        """Return all valid clause IDs in the loaded contract."""
        return {c.clause_id for c in self.clauses}

    def get_clause(self, clause_id: str) -> PolicyClause | None:
        """Retrieve a specific clause by exact ID."""
        for clause in self.clauses:
            if clause.clause_id == clause_id:
                return clause
        return None

    def _fuse_ranks(
        self,
        query: str,
        *,
        extra_dense_scores: np.ndarray | None = None,
        top_k: int = 5,
    ) -> list[PolicyClause]:
        if not self.clauses or self._bm25 is None or self._tfidf_matrix is None:
            return []

        bm25_scores = self._bm25.get_scores(_tokenize(query))
        bm25_ranks = np.argsort(-bm25_scores)

        q_vec = self._vectorizer.transform([query])
        cos_scores = cosine_similarity(q_vec, self._tfidf_matrix).ravel()
        cos_ranks = np.argsort(-cos_scores)

        rrf_scores: dict[int, float] = {i: 0.0 for i in range(len(self.clauses))}
        for rank, idx in enumerate(bm25_ranks):
            rrf_scores[int(idx)] += 1.0 / (60.0 + rank + 1.0)
        for rank, idx in enumerate(cos_ranks):
            rrf_scores[int(idx)] += 1.0 / (60.0 + rank + 1.0)

        if extra_dense_scores is not None and len(extra_dense_scores) == len(self.clauses):
            dense_ranks = np.argsort(-extra_dense_scores)
            for rank, idx in enumerate(dense_ranks):
                rrf_scores[int(idx)] += 1.0 / (60.0 + rank + 1.0)

        q_upper = query.upper()
        for idx, clause in enumerate(self.clauses):
            if clause.clause_id in q_upper:
                rrf_scores[idx] += 0.5

        ordered = sorted(rrf_scores.items(), key=lambda pair: pair[1], reverse=True)[:top_k]
        return [
            PolicyClause(
                clause_id=self.clauses[idx].clause_id,
                title=self.clauses[idx].title,
                text=self.clauses[idx].text,
                score=round(score, 6),
            )
            for idx, score in ordered
        ]

    def retrieve(self, query: str, *, top_k: int = 5) -> list[PolicyClause]:
        """Retrieve ranked clauses synchronously using BM25 + TF-IDF RRF."""
        return self._fuse_ranks(query, top_k=top_k)

    async def retrieve_async(
        self,
        query: str,
        *,
        llm_client: LiteLLMClient | None = None,
        top_k: int = 5,
    ) -> tuple[list[PolicyClause], bool]:
        """Retrieve ranked clauses fusing BM25 + TF-IDF + FreeLLMAPI embeddings when available."""
        if (
            llm_client is not None
            and llm_client.is_enabled
            and llm_client.settings.effective_api_base
            and self._corpus_texts
        ):
            try:
                if self._dense_clause_matrix is None:
                    clause_vecs = await llm_client.embed_texts(self._corpus_texts)
                    self._dense_clause_matrix = np.asarray(clause_vecs, dtype=np.float32)
                query_vecs = await llm_client.embed_texts([query])
                q_dense = np.asarray(query_vecs, dtype=np.float32)
                dense_scores = cosine_similarity(q_dense, self._dense_clause_matrix).ravel()
                return self._fuse_ranks(query, extra_dense_scores=dense_scores, top_k=top_k), True
            except (LLMUnavailableError, ValueError, Exception):
                pass
        return self._fuse_ranks(query, top_k=top_k), False
