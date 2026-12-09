"""RAG contractuel local : decoupage du contrat en clauses + recherche TF-IDF.

Les requetes sont fixees par le code pour chaque question juridique (couverture,
exclusion, preuves, fraude, franchise) : la recherche est donc reproductible, et la
clause citee est celle reellement retrouvee dans le contrat fourni (pas codee en dur).
"""

from __future__ import annotations

import re
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .models import Clause, RetrievedClause
from .text_utils import normalize

CLAUSE_HEADER = re.compile(r"^#{1,6}\s*(?:Clause\s+)?(?P<id>[A-Z]{1,3}-\d{1,3})\s*[-:–]\s*(?P<title>.+)$",
                           re.MULTILINE)

# question juridique -> requete bilingue
ISSUE_QUERIES: dict[str, str] = {
    "coverage": "collision damage covered incident between policy effective dates damage consistent with "
                "declared event dommages collision couverts periode de validite",
    "exclusion_mechanical": "mechanical failure without insured collision excluded from coverage "
                            "panne mecanique sans collision exclue",
    "evidence_requirement": "claimant must provide description and reasonable evidence of damage missing evidence "
                            "requires human review preuve manquante revue humaine",
    "fraud_review": "material contradictions between declared date damage description repair estimate history "
                    "require fraud review contradictions revue fraude",
    "deductible": "covered claim accepted deductible subtracted from eligible repair amount franchise deduite",
}

MIN_SCORE = 0.08


def parse_contract(path: str | Path) -> list[Clause]:
    text = Path(path).read_text(encoding="utf-8")
    matches = list(CLAUSE_HEADER.finditer(text))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip()
        clauses.append(Clause(clause_id=m.group("id"), title=m.group("title").strip(), text=body))
    return clauses


class ContractRetriever:
    def __init__(self, clauses: list[Clause]):
        if not clauses:
            raise ValueError("Contrat vide : aucune clause detectee.")
        self.clauses = clauses
        self._vec = TfidfVectorizer(preprocessor=normalize, ngram_range=(1, 2), sublinear_tf=True)
        self._matrix = self._vec.fit_transform([f"{c.title} {c.title} {c.text}" for c in clauses])

    @classmethod
    def from_file(cls, path: str | Path) -> "ContractRetriever":
        return cls(parse_contract(path))

    def ids(self) -> set[str]:
        return {c.clause_id for c in self.clauses}

    def search(self, query: str, k: int = 3) -> list[RetrievedClause]:
        sims = cosine_similarity(self._vec.transform([query]), self._matrix)[0]
        order = sims.argsort()[::-1][:k]
        return [RetrievedClause(clause_id=self.clauses[i].clause_id, title=self.clauses[i].title,
                                text=self.clauses[i].text, score=round(float(sims[i]), 4), query=query)
                for i in order]

    def for_issue(self, issue: str) -> RetrievedClause | None:
        best = self.search(ISSUE_QUERIES[issue], k=1)
        return best[0] if best and best[0].score >= MIN_SCORE else None

    def retrieve_all(self) -> dict[str, RetrievedClause]:
        out = {}
        for issue in ISSUE_QUERIES:
            hit = self.for_issue(issue)
            if hit:
                out[issue] = hit
        return out
