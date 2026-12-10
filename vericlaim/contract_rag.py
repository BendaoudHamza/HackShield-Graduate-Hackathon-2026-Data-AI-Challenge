"""Contract retrieval (step 'RAG contractuel'). HYBRID retrieval over the clauses of the policy
contract: BM25 (lexical) + TF-IDF character n-grams (robust to inflections / typos / FR-EN
cognates) + an optional dense embedding model (models/embeddings/, e.g. bge-m3 or
multilingual-e5-small, never downloaded at runtime), fused with Reciprocal Rank Fusion (RRF); retrieved clauses are written into the EvidenceStore as `contract` evidences
so the blind arbiter can only cite clauses that were actually retrieved."""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .config import CONTRACT_PATH, ROOT
from .evidence_store import Evidence, EvidenceStore

CLAUSE_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s*-\s*(.+)$", re.M)
TOKEN_RE = re.compile(r"[a-z0-9_]+")
STOP = {"the", "a", "an", "of", "is", "are", "and", "or", "to", "in", "by", "it", "be", "when", "between", "from",
        "with", "without", "does", "not", "itself", "its", "this", "that", "for", "on", "as", "stated"}


@dataclass
class Clause:
    clause_id: str
    title: str
    text: str


def load_clauses(path: Path = CONTRACT_PATH) -> list[Clause]:
    md = path.read_text(encoding="utf-8")
    heads = list(CLAUSE_RE.finditer(md))
    out = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(md)
        out.append(Clause(h.group(1), h.group(2).strip(), md[h.end():end].strip()))
    return out


def _tok(s: str) -> list[str]:
    toks = [t for t in TOKEN_RE.findall(s.lower().replace("_", " ")) if t not in STOP]
    # Tiny stemmer: only the plural "s" (damages -> damage, clauses -> clause). The contract has
    # six clauses; a real stemmer would add a dependency for no measurable gain here.
    return [t[:-1] if len(t) > 4 and t.endswith("s") else t for t in toks]  # tiny stemmer


class ClauseRetriever:
    # k1 / b are the usual BM25 defaults: k1 limits how much repeating a word helps, b how much
    # long clauses are penalised. Clauses are short and similar in length, so they matter little.
    def __init__(self, clauses: list[Clause] | None = None, k1: float = 1.5, b: float = 0.75):
        self.clauses = clauses or load_clauses()
        self.docs = [_tok(c.title + " " + c.text) for c in self.clauses]
        self.avg = sum(map(len, self.docs)) / len(self.docs)
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    # ------------------------------------------------------------ hybrid
    def _char_vecs(self):
        if not hasattr(self, "_cv"):
            self._cv = [_ngrams(c.title + " " + c.text) for c in self.clauses]
            df = Counter(g for v in self._cv for g in v)
            n = len(self._cv)
            self._cidf = {g: math.log((1 + n) / (1 + f)) + 1 for g, f in df.items()}
            self._cv = [_tfidf(v, self._cidf) for v in self._cv]
        return self._cv

    def tfidf_scores(self, query: str) -> list[float]:
        vecs = self._char_vecs()
        q = _tfidf(_ngrams(query), self._cidf)
        return [sum(w * v.get(g, 0.0) for g, w in q.items()) for v in vecs]

    def dense_scores(self, query: str) -> list[float] | None:
        enc = _dense_model()
        if enc is None:
            return None
        if not hasattr(self, "_dv"):
            self._dv = enc.encode([c.title + ". " + c.text for c in self.clauses], normalize_embeddings=True)
        qv = enc.encode([query], normalize_embeddings=True)[0]
        return [float(x) for x in self._dv @ qv]

    def search(self, query: str, k: int = 2) -> list[tuple[Clause, float]]:
        """Hybrid search: RRF fusion of BM25, char-TF-IDF and (if installed) dense rankings.
        A clause must have a non-trivial lexical match (BM25 > 0 or TF-IDF >= 0.12) to be returned,
        and its returned score is the BM25 score (kept for audit/backward compatibility)."""
        bm = self.bm25(query)
        if os.environ.get("VERICLAIM_RAG", "hybrid").lower() == "bm25":
            return [x for x in sorted(bm, key=lambda x: -x[1])[:k] if x[1] > 0]
        tf = self.tfidf_scores(query)
        rankings = [[i for i, _ in sorted(enumerate(s for _, s in bm), key=lambda x: -x[1])],
                    [i for i, _ in sorted(enumerate(tf), key=lambda x: -x[1])]]
        dn = self.dense_scores(query)
        if dn is not None:
            rankings.append([i for i, _ in sorted(enumerate(dn), key=lambda x: -x[1])])
        # Reciprocal Rank Fusion: we add 1/(60 + rank) from each ranking. It only uses ranks, so
        # we never have to put a BM25 score and a cosine similarity on the same scale. 60 is the
        # constant of the original RRF paper (Cormack et al., 2009).
        rrf = Counter()
        for r in rankings:
            for rank, i in enumerate(r):
                rrf[i] += 1.0 / (60 + rank + 1)
        # RRF always ranks every clause; this filter stops a clause with no real word in common
        # from being cited just because it came 2nd out of 6.
        keep = [i for i in range(len(self.clauses)) if bm[i][1] > 0 or tf[i] >= 0.12]
        order = sorted(keep, key=lambda i: (-rrf[i], -bm[i][1]))[:k]
        self.last_method = "hybrid-rrf(bm25+tfidf" + ("+dense)" if dn is not None else ")")
        return [(self.clauses[i], bm[i][1] if bm[i][1] > 0 else round(tf[i], 3)) for i in order]

    def bm25(self, query: str) -> list[tuple[Clause, float]]:
        q = _tok(query)
        scores = []
        for c, d in zip(self.clauses, self.docs):
            tf = Counter(d)
            s = sum(self.idf.get(t, 0) * tf[t] * (self.k1 + 1) /
                    (tf[t] + self.k1 * (1 - self.b + self.b * len(d) / self.avg)) for t in q)
            scores.append((c, s))
        return scores


def _ngrams(s: str, n: int = 4) -> Counter:
    t = " " + " ".join(_tok(s)) + " "
    return Counter(t[i:i + n] for i in range(len(t) - n + 1))


def _tfidf(c: Counter, idf: dict) -> dict:
    v = {g: f * idf.get(g, 0.0) for g, f in c.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {g: x / norm for g, x in v.items()}


_DENSE = None


def _dense_model():
    global _DENSE
    if _DENSE is None:
        _DENSE = False
        d = os.environ.get("VERICLAIM_EMBED_DIR", str(ROOT / "models" / "embeddings"))
        if os.path.exists(os.path.join(d, "config.json")) and os.environ.get("VERICLAIM_RAG", "hybrid") != "bm25":
            try:
                from sentence_transformers import SentenceTransformer
                _DENSE = SentenceTransformer(d, device="cpu")
            except Exception:  # noqa: BLE001 - optional backend
                _DENSE = False
    return _DENSE or None


def retrieval_status() -> str:
    return "hybrid-rrf(bm25+tfidf+dense)" if _dense_model() else "hybrid-rrf(bm25+tfidf)"


def build_queries(store: EvidenceStore) -> dict[str, str]:
    """Queries are generated from store facts only (no raw document)."""
    t = store.get("ev-form-incident-type")
    itype = t.attributes["incident_type"] if t else "incident"
    # Queries are written in English because the synthetic contract is in English; they are
    # built from facts already in the store, so the same claim always retrieves the same clauses.
    q = {
        "coverage": f"{itype.replace('_', ' ')} damage covered coverage insured policy effective dates",
        "deductible": "deductible subtracted eligible repair amount accepted covered claim",
    }
    if itype in ("mechanical_failure", "breakdown", "wear"):
        q["exclusion"] = "mechanical failure without insured collision excluded"
    weak = any(f["kind"] in ("missing", "quality", "policy") for f in store.findings)
    no_damage_seen = not any("-damage-" in e.evidence_id for e in store.by_type("image"))
    if weak or no_damage_seen:
        q["evidence"] = "missing evidence description reasonable evidence damage human review"
    if store.findings and any(f["kind"] == "contradiction" for f in store.findings):
        q["fraud"] = "material contradictions declared date damage description repair estimate fraud review"
    return q


def retrieve_into_store(store: EvidenceStore, retriever: ClauseRetriever) -> list[dict]:
    log, added = [], set()
    for topic, query in build_queries(store).items():
        for clause, score in retriever.search(query, k=2):
            log.append({"topic": topic, "query": query, "clause_id": clause.clause_id, "score": round(score, 3)})
            if clause.clause_id in added:
                continue
            added.add(clause.clause_id)
            store.add(Evidence(
                f"ev-clause-{clause.clause_id.lower()}", "contract",
                f"Clause {clause.clause_id} - {clause.title} : {clause.text}",
                1.0, f"auto-policy-synthetic.md#{clause.clause_id}",
                {"clause_id": clause.clause_id, "title": clause.title, "retrieval_score": round(score, 3),
                 "topic": topic}, getattr(retriever, "last_method", "bm25")))
    return log
