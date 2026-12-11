"""Local hybrid search over the clause headings of a Markdown contract."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

_HEADING = re.compile(r"^## Clause (C-\d+) - (.+)$", re.MULTILINE)
_CONCEPTS = (
    "collision crash impact choc accident",
    "damage damages dommage dommages deterioration",
    "covered coverage insured eligible garantie couvert couverture",
    "mechanical mechanics mecanique engine moteur breakdown panne failure",
    "evidence proof preuve justificatif document description",
    "contradiction contradictions incoherence fraude fraud inconsistency",
    "estimate devis repair reparations montant amount quote",
    "deductible franchise deduction subtracted subtract reste",
    "date dates effective validite chronology chronologie",
    "excluded exclusion exclu refuse",
    "review human revue humain examen",
)


def _tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"[a-z0-9]+", "".join(
        char for char in normalized if not unicodedata.combining(char)
    ))


def _concept_vector(terms: set[str]) -> tuple[int, ...]:
    return tuple(bool(terms.intersection(concept.split())) for concept in _CONCEPTS)


def _cosine(left: tuple[int, ...], right: tuple[int, ...]) -> float:
    denominator = math.sqrt(sum(left) * sum(right))
    return sum(a * b for a, b in zip(left, right)) / denominator if denominator else 0.0


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str


class ContractIndex:
    def __init__(self, markdown: str) -> None:
        headings = list(_HEADING.finditer(markdown))
        self.clauses: dict[str, Clause] = {}
        for number, heading in enumerate(headings):
            end = headings[number + 1].start() if number + 1 < len(headings) else len(markdown)
            clause_id, title = heading.groups()
            body = markdown[heading.end():end].strip()
            if clause_id in self.clauses or not body:
                raise ValueError("Duplicate or empty contract clause")
            self.clauses[clause_id] = Clause(clause_id, title, body)
        if not self.clauses:
            raise ValueError("No contract clauses found")

        self._documents = {
            key: Counter(_tokens(f"{clause.title} {clause.text}"))
            for key, clause in self.clauses.items()
        }
        self._vectors = {key: _concept_vector(set(terms)) for key, terms in self._documents.items()}
        self._lengths = {key: sum(terms.values()) for key, terms in self._documents.items()}
        self._average_length = sum(self._lengths.values()) / len(self.clauses)
        self._document_frequency = Counter(
            token for terms in self._documents.values() for token in terms
        )

    def _bm25(self, key: str, query: set[str]) -> float:
        document = self._documents[key]
        length_factor = 1.2 * (0.25 + 0.75 * self._lengths[key] / self._average_length)
        score = 0.0
        for term in sorted(query.intersection(document)):
            frequency = self._document_frequency[term]
            idf = math.log1p((len(self.clauses) - frequency + 0.5) / (frequency + 0.5))
            score += idf * document[term] * 2.2 / (document[term] + length_factor)
        return score

    def search(self, query: str, limit: int = 3) -> list[Clause]:
        terms = set(_tokens(query))
        vector = _concept_vector(terms)
        combined: Counter[str] = Counter()
        for scores in (
            {key: self._bm25(key, terms) for key in self.clauses},
            {key: _cosine(vector, self._vectors[key]) for key in self.clauses},
        ):
            ranked = sorted((key for key in scores if scores[key] > 0), key=lambda key: (-scores[key], key))
            for rank, key in enumerate(ranked, start=1):
                combined[key] += 1 / (60 + rank)

        def rerank(key: str) -> tuple[float, str]:
            title = set(_tokens(self.clauses[key].title))
            title_match = _cosine(vector, _concept_vector(title))
            return -(combined[key] + 0.01 * title_match), key

        return [self.clauses[key] for key in sorted(combined, key=rerank)[:limit]]
