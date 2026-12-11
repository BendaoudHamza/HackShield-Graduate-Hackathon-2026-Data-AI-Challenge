"""Contract RAG (owner: AI): section-aware chunks (1 clause = 1 chunk) + BM25 lexical ranking.

The query is built deterministically from the EvidenceStore (never from raw files). Only
retrieved clauses (score > 0, top-k) can be cited by the arbiter. No external model needed.
Honest scope: lexical BM25 + situation-driven query; a dense reranker is a future upgrade.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .arbiter import EXCLUDED_TYPES
from .contract import ClauseIndex
from .schemas import ClauseHit, EvidenceStore

STOP = {"the", "a", "an", "of", "to", "and", "or", "is", "are", "be", "by", "in", "on", "it", "for", "with",
        "when", "that", "this", "not", "as", "at", "from", "must"}
K1, B, TOP_K = 1.5, 0.75, 3


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", text.lower())
    return [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in toks if t not in STOP]


def build_query(store: EvidenceStore) -> str:
    inc_type = store.attr("ev-form-incident-type", "incident_type", "")
    codes = {d.code for d in store.consistency.details}
    parts: list[str] = []
    excluded = inc_type in EXCLUDED_TYPES
    if excluded:
        parts.append(f"{inc_type.replace('_', ' ')} without insured collision excluded coverage")
    else:
        parts.append("collision damage covered incident between policy effective dates consistent with declared event")
    if codes & {"DATE_ORDER", "AMOUNT_MISMATCH", "IMAGE_NO_DAMAGE", "PHOTO_REUSE", "AMOUNT_VS_SEVERITY"}:
        parts.append("material contradictions declared date damage description repair estimate fraud review")
    if codes & {"MISSING_DOCUMENT", "EXTRACTION_PROBLEM", "IMAGE_NO_DAMAGE", "DATE_YEAR_TYPO"}:
        parts.append("missing evidence description reasonable evidence human review")
    if not excluded and not codes:
        parts.append("accepted claim deductible subtracted eligible repair amount")
    return " ".join(parts)


def retrieve(store: EvidenceStore, index: ClauseIndex, k: int = TOP_K) -> list[ClauseHit]:
    docs = {c.clause_id: tokenize(f"{c.title} {c.text}") for c in index.all()}
    n = len(docs)
    avgdl = sum(len(d) for d in docs.values()) / max(n, 1)
    df = Counter(t for d in docs.values() for t in set(d))
    q = set(tokenize(build_query(store)))
    hits: list[ClauseHit] = []
    for cid, toks in docs.items():
        tf, score, matched = Counter(toks), 0.0, []
        for t in q:
            if tf[t]:
                idf = math.log((n - df[t] + 0.5) / (df[t] + 0.5) + 1)
                score += idf * tf[t] * (K1 + 1) / (tf[t] + K1 * (1 - B + B * len(toks) / avgdl))
                matched.append(t)
        if score > 0:
            c = index.get(cid)
            hits.append(ClauseHit(clause_id=cid, title=c.title, score=round(score, 3), matched_terms=sorted(matched)))
    hits.sort(key=lambda h: (-h.score, h.clause_id))
    return hits[:k]
