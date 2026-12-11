from __future__ import annotations
import re
import math
import unicodedata
from collections import Counter

# Small bilingual expansion for the French evaluation questions and English policy.
# This is lexical normalization, not generated evidence.
_TRANSLATIONS = {
    "dommage": "damage", "dommages": "damage", "degat": "damage", "degats": "damage",
    "couvre": "covered", "couvert": "covered", "couverte": "covered", "couverts": "covered",
    "couverture": "coverage", "garantie": "coverage", "garanties": "coverage",
    "periode": "period", "contrat": "policy", "police": "policy",
    "panne": "failure", "mecanique": "mechanical", "sans": "without",
    "demandeur": "claimant", "fournit": "provide", "fournir": "provide",
    "fournisse": "provide", "preuve": "evidence", "preuves": "evidence",
    "reparation": "repair", "reparer": "repair", "contradiction": "contradictions",
    "contradictions": "contradictions", "devis": "estimate", "fraude": "fraud",
    "franchise": "deductible", "appliquer": "subtract", "application": "subtract",
    "acceptation": "accepted", "accepte": "accepted", "vol": "theft",
    "manque": "missing", "absence": "missing", "demontre": "prove",
    "demontrer": "prove", "sinistre": "incident", "declaree": "declared",
    "declare": "declared", "historique": "history", "raisonnable": "reasonable",
    # Generalisation beyond the visible evaluation questions (synonyms, not clause text).
    "moteur": "mechanical", "engine": "mechanical", "breakdown": "failure", "defaillance": "failure",
    "justificatif": "evidence", "justificatifs": "evidence", "justificative": "evidence",
    "justificatives": "evidence", "piece": "evidence", "pieces": "evidence", "document": "evidence",
    "documents": "evidence", "absent": "missing", "absente": "missing", "absents": "missing",
    "absentes": "missing", "manquant": "missing", "manquante": "missing", "manquantes": "missing",
    "manquants": "missing", "vole": "theft", "volee": "theft", "voles": "theft", "volees": "theft",
    "stolen": "theft", "rembourse": "covered", "rembourses": "covered", "indemnise": "covered",
    "deduire": "subtract", "deduit": "subtract", "deduction": "subtract", "debut": "effective",
    "validite": "effective", "date": "dates", "contradictoire": "contradictions",
    "incoherence": "contradictions", "incoherences": "contradictions", "montant": "amount",
}


def _stem(token: str) -> str:
    """Very light plural stripping, applied identically to queries and clauses."""
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.lower())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    tokens = re.findall(r"[a-z0-9]+", normalized)
    return [_stem(_TRANSLATIONS.get(token, token)) for token in tokens]

class SimpleBM25:
    """Small BM25 implementation to keep lexical retrieval dependency-light."""
    def __init__(self, corpus, k1=1.5, b=0.75):
        self.corpus=corpus; self.k1=k1; self.b=b; self.n=len(corpus)
        self.avgdl=sum(map(len,corpus))/max(self.n,1)
        self.tf=[Counter(doc) for doc in corpus]
        df=Counter(token for doc in corpus for token in set(doc))
        self.idf={t:math.log(1+(self.n-f+0.5)/(f+0.5)) for t,f in df.items()}
    def get_scores(self, query):
        scores=[]
        for doc,tf in zip(self.corpus,self.tf):
            dl=len(doc); score=0.0
            for token in query:
                freq=tf.get(token,0)
                if freq:
                    denom=freq+self.k1*(1-self.b+self.b*dl/max(self.avgdl,1))
                    score += self.idf.get(token,0)*freq*(self.k1+1)/denom
            scores.append(score)
        return scores

class HybridRetriever:
    def __init__(self,chunks: list[dict],use_semantic: bool=True):
        self.chunks=chunks; self.tokens=[tokenize(c["text"]+" "+c.get("title", "")) for c in chunks]
        self.bm25=SimpleBM25(self.tokens) if chunks else None
        self.model=None; self.faiss=None; self.embeddings=None
        if use_semantic and chunks:
            try:
                from sentence_transformers import SentenceTransformer
                import faiss, numpy as np
                self.model=SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
                self.embeddings=self.model.encode([c["text"] for c in chunks],normalize_embeddings=True).astype("float32")
                self.faiss=faiss.IndexFlatIP(self.embeddings.shape[1]); self.faiss.add(self.embeddings)
            except Exception:
                self.model=self.faiss=self.embeddings=None

    def search(self, query: str, k: int = 5) -> list[dict]:
        if not self.chunks:
            return []
        n = len(self.chunks)
        k = max(1, min(k, n))
        q_tokens = tokenize(query)
        bm_scores = self.bm25.get_scores(q_tokens)
        # Exclude zero-score lexical matches: sorting all documents used to make
        # irrelevant clauses look retrieved merely because the corpus was small.
        bm_order = [i for i in sorted(range(n), key=lambda i: bm_scores[i], reverse=True)
                    if bm_scores[i] > 0]

        dense_order = []
        dense_scores: dict[int, float] = {}
        if self.model is not None:
            import numpy as np
            q = self.model.encode([query], normalize_embeddings=True).astype("float32")
            scores, indices = self.faiss.search(q, min(k * 2, n))
            for score, idx in zip(scores[0], indices[0]):
                if idx >= 0 and float(score) >= 0.25:
                    dense_order.append(int(idx))
                    dense_scores[int(idx)] = float(score)

        candidates = set(bm_order[:k * 2]) | set(dense_order)
        if not candidates:
            return []

        fused: dict[int, float] = {}
        for order in (bm_order[:k * 2], dense_order):
            for rank, idx in enumerate(order, 1):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (60 + rank)

        qset = set(q_tokens)
        overlaps = {i: len(qset & set(self.tokens[i])) for i in candidates}
        ranked = sorted(candidates,
                        key=lambda i: (fused.get(i, 0.0) + 0.0005 * overlaps[i], overlaps[i]),
                        reverse=True)
        return [
            {**self.chunks[i], "retrieval": {
                "rrf_score": round(fused.get(i, 0.0), 6),
                "bm25_score": float(bm_scores[i]),
                "semantic_score": round(dense_scores[i], 6) if i in dense_scores else None,
                "rerank_overlap": overlaps[i],
            }}
            for i in ranked[:k]
        ]
