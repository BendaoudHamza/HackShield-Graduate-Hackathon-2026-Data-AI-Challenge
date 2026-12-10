"""RAG du contrat (CODE) : decoupage en passages, index BM25, recherche des clauses utiles.

Sans dependance externe. Les clauses sur lesquelles le verdict s'appuie sont TOUJOURS envoyees ;
la recherche n'ajoute que les autres clauses utiles et les renvois.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from .schemas import Clause, EvidenceStore

PASSAGE_CHARS = 600
TOP_K = 3
MAX_PASSAGES = 2  # par clause longue
_REF = re.compile(r"\bC-\d{2,3}\b")
_STOP = set(
    "a au aux avec ce ces dans de des du elle en est et il la le les leur ne pas pour par que qui se son sa ses "
    "sont sur un une ou the an and or of to in is are be when with without by not this that".split()
)


def tokenize(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return [w.rstrip("s") for w in re.findall(r"[a-z0-9]+", plain) if len(w) > 1 and w not in _STOP]


def split_passages(text: str, size: int = PASSAGE_CHARS) -> list[str]:
    """Coupe aux fins de phrase ou de ligne, sans depasser `size` quand c'est possible."""
    passages, current = [], ""
    for part in re.split(r"(?<=[.;:!?])\s+|\n+", text):
        while len(part) > size:  # phrase geante : coupe au dernier espace
            cut = part.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            passages.extend(p for p in (current, part[:cut]) if p)
            current, part = "", part[cut:].strip()
        if current and len(current) + len(part) + 1 > size:
            passages.append(current)
            current = part
        else:
            current = f"{current} {part}".strip()
    return passages + ([current] if current else []) or [""]


class ClauseIndex:
    """Index BM25 sur les passages ; le titre de la clause est indexe avec chacun."""

    def __init__(self, clauses: list[Clause], k1: float = 1.5, b: float = 0.75):
        self.clauses = {c.clause_id: c for c in clauses}
        self.passages = [(c.clause_id, p) for c in clauses for p in split_passages(c.text)]
        self.docs = [Counter(tokenize(f"{self.clauses[i].title} {p}")) for i, p in self.passages]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.lengths) / len(self.lengths) if self.lengths else 1.0
        df = Counter(w for d in self.docs for w in d)
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> list[float]:
        words = set(tokenize(query))
        out = []
        for doc, length in zip(self.docs, self.lengths):
            norm = self.k1 * (1 - self.b + self.b * length / (self.avg or 1.0))
            out.append(sum(self.idf[w] * doc[w] * (self.k1 + 1) / (doc[w] + norm) for w in words if w in doc))
        return out

    def search(self, query: str, required: list[str] = (), k: int = TOP_K) -> list[Clause]:
        """Clauses requises + k meilleures + clauses auxquelles elles renvoient."""
        scores = self.scores(query)
        ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
        best = [i for i in dict.fromkeys(self.passages[j][0] for j in ranked if scores[j] > 0)]
        chosen = [c for c in dict.fromkeys(required) if c in self.clauses]
        chosen += [c for c in best if c not in chosen][:k]
        for cid in list(chosen):  # renvois (un seul niveau)
            chosen += [r for r in _REF.findall(self.clauses[cid].text) if r in self.clauses and r not in chosen]
        result = []
        for cid in chosen:
            own = [j for j in ranked if self.passages[j][0] == cid]
            keep = sorted(own) if len(own) <= MAX_PASSAGES else sorted({min(own), own[0]})
            # une clause longue garde son debut et son passage le plus pertinent
            text = " [...] ".join(self.passages[j][1] for j in keep)
            result.append(self.clauses[cid].model_copy(update={"text": text}))
        return result


def retrieve_clauses(
    store: EvidenceStore, clauses: list[Clause], required: list[str] = (), reason: str = "", k: int = TOP_K
) -> list[Clause]:
    """La requete vient de l'EvidenceStore et du motif du verdict, jamais des pieces brutes."""
    query = " ".join([reason, *(e.claim for e in store.evidences), *store.fraud.signals])
    return ClauseIndex(clauses).search(query, required, k)
