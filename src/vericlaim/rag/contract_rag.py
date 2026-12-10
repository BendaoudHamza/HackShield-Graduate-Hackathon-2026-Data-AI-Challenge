"""Section-aware Hybrid Contract RAG (BM25 + TF-IDF Cosine + RRF + Legal Reranker)."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from vericlaim.schemas import ClauseMatch, EvidenceItem, EvidenceStore

_SECTION_RE = re.compile(r"^##\s+Clause\s+(C-\d{2})\s*[-–—]\s*(.+)$", re.MULTILINE)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def parse_contract_clauses(contract_path: Path) -> list[dict[str, str]]:
    """Parse contract markdown into structured sections keyed by clause ID (e.g., C-01..C-05)."""
    raw = contract_path.read_text(encoding="utf-8")
    matches = list(_SECTION_RE.finditer(raw))
    clauses: list[dict[str, str]] = []
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        body = raw[start:end].strip()
        clauses.append(
            {
                "clause_id": m.group(1).strip(),
                "title": m.group(2).strip(),
                "text": body,
            }
        )
    return clauses


class ContractRAG:
    """Hybrid legal clause retriever operating strictly over EvidenceStore contents."""

    def __init__(self, contract_path: Path) -> None:
        self.contract_path = contract_path
        self.clauses = parse_contract_clauses(contract_path)
        self.valid_clause_ids = {c["clause_id"] for c in self.clauses}

        corpus_texts = [f"{c['clause_id']} {c['title']} {c['text']}" for c in self.clauses]
        tokenized = [_tokenize(t) for t in corpus_texts]
        self._bm25 = BM25Okapi(tokenized) if tokenized else None
        self._tfidf = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        self._tfidf_matrix = self._tfidf.fit_transform(corpus_texts) if corpus_texts else None

    def _build_query_from_evidence_store(self, store: EvidenceStore) -> tuple[str, dict[str, bool]]:
        parts = [ev.claim for ev in store.evidences]
        parts.extend(store.fraud.signals)
        parts.extend(store.consistency.issues)

        flags = {
            "is_collision": False,
            "is_mechanical": False,
            "missing_estimate": True,
            "has_contradiction": store.consistency.status == "inconsistent" or store.fraud.score >= 0.45,
            "has_deductible": False,
        }
        for ev in store.evidences:
            if ev.source_type == "form":
                it = str(ev.attributes.get("incident_type", "")).lower()
                if "collision" in it:
                    flags["is_collision"] = True
                if "mechanical" in it:
                    flags["is_mechanical"] = True
            if ev.source_type == "pdf" and "amount_eur" in ev.attributes:
                flags["missing_estimate"] = False
            if ev.source_type == "contract" and "deductible_eur" in ev.attributes:
                flags["has_deductible"] = True

        if flags["is_mechanical"]:
            parts.append("mechanical failure excluded collision_damage")
        if flags["missing_estimate"]:
            parts.append("missing evidence reasonable evidence human review")
        if flags["has_contradiction"]:
            parts.append("material contradictions repair estimate fraud review")
        if flags["is_collision"]:
            parts.append("collision damage covered deductible subtracted")

        return " ".join(parts), flags

    def retrieve(self, store: EvidenceStore, top_k: int = 5) -> list[ClauseMatch]:
        """Retrieve and rerank contract clauses grounded solely in the EvidenceStore."""
        if not self.clauses or self._bm25 is None or self._tfidf_matrix is None:
            return []

        query, flags = self._build_query_from_evidence_store(store)
        q_tokens = _tokenize(query)
        bm25_scores = np.asarray(self._bm25.get_scores(q_tokens), dtype=np.float64)

        q_vec = self._tfidf.transform([query])
        tfidf_scores = cosine_similarity(q_vec, self._tfidf_matrix)[0]

        # Ranks (1-indexed, descending)
        bm25_ranks = np.argsort(np.argsort(-bm25_scores)) + 1
        tfidf_ranks = np.argsort(np.argsort(-tfidf_scores)) + 1
        k_rrf = 10.0

        matches: list[ClauseMatch] = []
        for idx, clause in enumerate(self.clauses):
            rrf = float(1.0 / (k_rrf + bm25_ranks[idx]) + 1.0 / (k_rrf + tfidf_ranks[idx]))
            # Legal-negation & domain-signal reranker
            rerank = rrf
            cid = clause["clause_id"]
            if cid == "C-01" and flags["is_collision"]:
                rerank += 0.08
            if cid == "C-02" and flags["is_mechanical"]:
                rerank += 0.25
            if cid == "C-03" and flags["missing_estimate"]:
                rerank += 0.22
            if cid == "C-04" and flags["has_contradiction"]:
                rerank += 0.24
            if cid == "C-05" and flags["is_collision"] and flags["has_deductible"] and not flags["missing_estimate"]:
                rerank += 0.07

            matches.append(
                ClauseMatch(
                    clause_id=cid,
                    title=clause["title"],
                    text=clause["text"],
                    bm25_score=round(float(bm25_scores[idx]), 4),
                    tfidf_score=round(float(tfidf_scores[idx]), 4),
                    rrf_score=round(rrf, 4),
                    rerank_score=round(rerank, 4),
                )
            )

        matches.sort(key=lambda c: c.rerank_score, reverse=True)
        return matches[:top_k]

    @staticmethod
    def to_evidence_items(matches: list[ClauseMatch]) -> list[EvidenceItem]:
        """Convert retrieved clauses into EvidenceStore items for full auditability."""
        items: list[EvidenceItem] = []
        for m in matches:
            items.append(
                EvidenceItem(
                    evidence_id=f"ev-contract-{m.clause_id.lower()}",
                    source_type="contract",
                    source_ref=f"auto-policy-synthetic.md#{m.clause_id}",
                    claim=f"{m.clause_id} ({m.title}): {m.text}",
                    confidence=min(0.99, round(0.70 + m.rerank_score, 4)),
                    attributes={
                        "clause_id": m.clause_id,
                        "title": m.title,
                        "rrf_score": m.rrf_score,
                        "rerank_score": m.rerank_score,
                    },
                )
            )
        return items
