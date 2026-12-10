"""Policy clause registry parsed from the synthetic contract.

Clauses are identified by stable codes (``C-01``…) that decisions cite directly. The
parser is heading-driven and tolerates level-2 or level-3 markdown headings, so an
updated contract in the same format works without code changes.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

_HEADING_RE = re.compile(
    r"^#{2,3}\s+Clause\s+(?P<clause_id>C-\d+)\s*[-\u2013\u2014]\s*(?P<title>.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


class Clause(BaseModel):
    """One policy clause."""

    model_config = ConfigDict(extra="forbid")

    clause_id: str = Field(pattern=r"^C-\d{2,}$")
    title: str
    text: str
    order: int = 0

    @property
    def display(self) -> str:
        return f"{self.clause_id} - {self.title}"


class ClauseRegistry(BaseModel):
    """The clauses of one contract."""

    model_config = ConfigDict(extra="forbid")

    source: str = ""
    clauses: list[Clause] = Field(default_factory=list)

    def get(self, clause_id: str) -> Clause | None:
        for clause in self.clauses:
            if clause.clause_id == clause_id:
                return clause
        return None

    def ids(self) -> set[str]:
        return {clause.clause_id for clause in self.clauses}

    def all(self) -> list[Clause]:
        return sorted(self.clauses, key=lambda clause: clause.order)

    def __len__(self) -> int:
        return len(self.clauses)


def parse_clauses(text: str, source: str = "") -> ClauseRegistry:
    """Parse clause sections from contract markdown.

    Raises :class:`ValueError` when the text contains no recognisable clause heading.
    """
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        raise ValueError("no clause headings found in contract text")
    clauses: list[Clause] = []
    for index, match in enumerate(matches):
        body_start = match.end()
        body_end = (
            matches[index + 1].start() if index + 1 < len(matches) else len(text)
        )
        body = re.sub(r"\n{3,}", "\n\n", text[body_start:body_end].strip())
        clauses.append(
            Clause(
                clause_id=match.group("clause_id").upper(),
                title=match.group("title").strip(),
                text=body,
                order=index,
            )
        )
    return ClauseRegistry(source=source, clauses=clauses)


def load_clause_registry(path: Path) -> ClauseRegistry:
    """Load a clause registry from a markdown contract file."""
    path = Path(path)
    return parse_clauses(path.read_text(encoding="utf-8"), source=str(path))
