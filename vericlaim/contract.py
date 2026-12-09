"""Contract clauses: parsing, lookup, BM25 retrieval and clause evidences."""

import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel
from rank_bm25 import BM25Okapi

from vericlaim.config import CONTRACT_PATH
from vericlaim.models import Evidence

CLAUSE_HEADING_RE = re.compile(r"^##\s+Clause\s+(C-\d{2})\s+-\s+(.+?)\s*$", re.MULTILINE)
# Negations ("not", "without") are kept: they carry meaning in legal text.
STOPWORDS = frozenset(
    {"a", "an", "the", "is", "are", "be", "been", "of", "to", "in", "on", "at", "by", "for", "from"}
    | {"as", "and", "or", "it", "its", "this", "that", "these", "those", "when", "which", "who", "between"}
)


class Clause(BaseModel, frozen=True):
    """One contract clause."""

    clause_id: str
    title: str
    text: str

    def summary(self) -> str:
        """First sentence of the clause text, without markdown backticks."""
        first = re.split(r"(?<=\.)\s", self.text.strip(), maxsplit=1)[0]
        return first.replace("`", "")


class ScoredClause(NamedTuple):
    """A retrieval hit."""

    clause: Clause
    score: float


class ContractError(ValueError):
    """The contract file cannot be parsed into clauses."""


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens without stopwords (underscores split words)."""
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


class Contract:
    """Clauses parsed from a markdown contract with '## Clause C-0X - <title>' headings."""

    def __init__(self, clauses: list[Clause], source: Path) -> None:
        if not clauses:
            raise ContractError(f"no clauses found in {source}")
        ids = [c.clause_id for c in clauses]
        if len(set(ids)) != len(ids):
            raise ContractError(f"duplicate clause ids in {source}: {ids}")
        self.clauses = clauses
        self.source = source
        self._by_id = {c.clause_id: c for c in clauses}
        self._bm25 = BM25Okapi([tokenize(f"{c.title} {c.text}") for c in clauses])

    @classmethod
    def load(cls, path: Path = CONTRACT_PATH) -> "Contract":
        """Parse a contract markdown file."""
        text = Path(path).read_text(encoding="utf-8")
        matches = list(CLAUSE_HEADING_RE.finditer(text))
        clauses = []
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            clauses.append(Clause(clause_id=m.group(1), title=m.group(2), text=text[m.end() : end].strip()))
        return cls(clauses, Path(path))

    def get_clause(self, clause_id: str) -> Clause:
        """Return a clause by id; raise KeyError if it does not exist."""
        try:
            return self._by_id[clause_id]
        except KeyError:
            raise KeyError(f"unknown clause id {clause_id!r}") from None

    def has_clause(self, clause_id: str) -> bool:
        """True if the clause exists in this contract."""
        return clause_id in self._by_id

    def all_clause_ids(self) -> list[str]:
        """Clause ids in document order."""
        return [c.clause_id for c in self.clauses]

    def retrieve(self, query: str, k: int = 3) -> list[ScoredClause]:
        """Top-k clauses for a query by BM25 score (ties keep document order)."""
        tokens = tokenize(query)
        if not tokens or k <= 0:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(range(len(self.clauses)), key=lambda i: (-scores[i], i))
        return [ScoredClause(self.clauses[i], float(scores[i])) for i in ranked[:k]]

    def to_evidences(self) -> list[Evidence]:
        """One `contract` evidence per clause: ev-contract-c-01, ev-contract-c-02, ..."""
        return [
            Evidence(
                evidence_id=f"ev-contract-{c.clause_id.lower()}",
                source_type="contract",
                source_ref=f"{self.source.name}#{c.clause_id}",
                claim=f"Clause {c.clause_id} ({c.title}): {c.summary()}",
                confidence=1.0,
                attributes={"clause_id": c.clause_id, "title": c.title},
            )
            for c in self.clauses
        ]


@lru_cache(maxsize=4)
def load_contract(path: Path = CONTRACT_PATH) -> Contract:
    """Load and cache a contract (the default is the synthetic auto policy)."""
    return Contract.load(path)


def get_clause(clause_id: str) -> Clause:
    """Clause from the default contract."""
    return load_contract().get_clause(clause_id)


def all_clause_ids() -> list[str]:
    """Clause ids of the default contract."""
    return load_contract().all_clause_ids()


def retrieve(query: str, k: int = 3) -> list[ScoredClause]:
    """BM25 retrieval over the default contract."""
    return load_contract().retrieve(query, k)
