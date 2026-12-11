"""Rank entire contract sections. Ranking is advisory; eligibility uses scoped rules."""
from collections import Counter
from functools import lru_cache
from math import exp, log1p, sqrt
import os
import re

from .schemas import ClauseHit

CONCEPTS = (
    "collision crash impact choc accident dommage damage",
    "engine panne failure breakdown mechanical mecanique",
    "missing absent requirement pieces manquant preuve evidence",
    "fraud fraude contradiction inconsistent inconsistent date",
    "deductible franchise repair estimate devis amount montant",
    "endorsement avenant extension",
)


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def concept_vector(terms):
    return [sum(terms[word] for word in dimension.split()) for dimension in CONCEPTS]


def cosine(a, b):
    return sum(x*y for x, y in zip(a, b)) / (sqrt(sum(x*x for x in a)*sum(y*y for y in b)) or 1)


@lru_cache(maxsize=1)
def models(dense, rerank):
    from sentence_transformers import CrossEncoder, SentenceTransformer
    return SentenceTransformer(dense, device="cpu"), CrossEncoder(rerank, device="cpu")


def rank_clauses(query, clauses, offline=False):
    if not clauses:
        return []
    documents = [f"{c['title']}. {c['body']}" for c in clauses.values()]
    counts = [Counter(words(doc)) for doc in documents]
    q = Counter(words(query))
    n = len(counts)
    mean_length = sum(c.total() for c in counts) / n
    dense = [cosine(concept_vector(q), concept_vector(c)) for c in counts]
    method = "bm25+concept_cosine+title_rerank"
    encoder = os.getenv("VERICLAIM_DENSE_MODEL")
    reranker = os.getenv("VERICLAIM_RERANK_MODEL")
    cross = None
    if not offline and (encoder or reranker):
        if not encoder or not reranker:
            raise ValueError("Configure both retrieval models")
        model, cross = models(encoder, reranker)
        vectors = model.encode([query, *documents], normalize_embeddings=True)
        dense = [float(vectors[0] @ vec) for vec in vectors[1:]]
        method = "bm25+dense+cross_encoder"

    scored = []
    for i, c in enumerate(counts):
        bm25 = 0.0
        for w in q:
            df = sum(w in other for other in counts)
            k = 1.2 * (0.25 + 0.75 * c.total() / mean_length)
            bm25 += log1p((n - df + 0.5) / (df + 0.5)) * c[w] * 2.2 / (c[w] + k)
        scored.append((i, 0.5 * bm25 / (1 + bm25) + 0.5 * dense[i]))
    # The deterministic rule engine still considers all sections, including exclusions.
    shortlist = sorted(scored, key=lambda x: -x[1])[:8]
    sections = list(clauses.values())
    if cross is not None:
        logits = cross.predict([(query, documents[i]) for i, _ in shortlist])
        relevance = [1 / (1 + exp(-max(-40, min(40, float(v))))) for v in logits]
    else:
        relevance = [cosine(concept_vector(q), concept_vector(Counter(words(sections[i]["title"]))))
                     for i, _ in shortlist]
    hits = []
    for (i, first), second in zip(shortlist, relevance):
        section = sections[i]
        hits.append(ClauseHit(clause_id=section["clause_id"], kind=section["kind"],
                              score=round(0.6 * first + 0.4 * second, 5), method=method))
    return sorted(hits, key=lambda hit: -hit.score)
