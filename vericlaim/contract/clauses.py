"""Contract clause index: one unit per whole clause, with its exact text.

The contract is split on ``## Clause C-xx - Title`` headings. A clause is never
split further: its legal meaning lives in negations and cross-references, so
retrieval and citation always work on the complete clause.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from vericlaim.config import CONTRACT_TEXT_PATH
from vericlaim.intake.loader import display_path

CLAUSE_HEADING = re.compile(r"^##[ \t]+Clause[ \t]+(C-\d{2})[ \t]*[-–—:][ \t]*(.+?)[ \t]*$")
SECTION_HEADING = re.compile(r"^#{1,2}[ \t]")  # a clause ends at the next level-1 or level-2 heading


class ContractFileError(ValueError):
    """The contract file is missing or cannot be split into valid clauses (a setup error)."""


@dataclass(frozen=True)
class Clause:
    clause_id: str  # "C-01"
    title: str
    text: str  # exact clause body from the contract file, outer blank lines removed
    source_ref: str  # "<contract path>#clause-c-01"

    @property
    def anchor(self) -> str:
        return f"clause-{self.clause_id.lower()}"

    @property
    def evidence_id(self) -> str:
        return f"ev-contract-{self.clause_id.lower()}"

    @property
    def searchable_text(self) -> str:
        """What retrieval indexes: the title plus the whole clause."""
        return f"{self.title}. {self.text}"


class ContractIndex:
    """The clauses of one contract, in document order."""

    def __init__(self, clauses: list[Clause], source: str):
        if not clauses:
            raise ContractFileError(f"{source}: no clause found")
        self.clauses: tuple[Clause, ...] = tuple(clauses)
        self.source = source
        self._by_id = {c.clause_id: c for c in self.clauses}

    def __iter__(self) -> Iterator[Clause]:
        return iter(self.clauses)

    def __len__(self) -> int:
        return len(self.clauses)

    def __contains__(self, clause_id: object) -> bool:
        return clause_id in self._by_id

    @property
    def ids(self) -> list[str]:
        return [c.clause_id for c in self.clauses]

    def get(self, clause_id: str) -> Clause:
        try:
            return self._by_id[clause_id]
        except KeyError:
            raise KeyError(f"clause {clause_id} does not exist in {self.source}") from None


def parse_contract(text: str, source: str) -> ContractIndex:
    """Split contract Markdown into clauses. Raises ``ContractFileError`` on a malformed contract."""
    clauses: list[Clause] = []
    current: tuple[str, str] | None = None
    body: list[str] = []

    def close() -> None:
        if current is None:
            return
        clause_id, title = current
        clause_text = "\n".join(body).strip()
        if not clause_text:
            raise ContractFileError(f"{source}: clause {clause_id} has no text")
        if any(c.clause_id == clause_id for c in clauses):
            raise ContractFileError(f"{source}: clause {clause_id} appears more than once")
        clauses.append(Clause(clause_id, title, clause_text, f"{source}#clause-{clause_id.lower()}"))

    for line in text.splitlines():
        match = CLAUSE_HEADING.match(line)
        if match:
            close()
            current, body = (match.group(1), match.group(2)), []
        elif SECTION_HEADING.match(line):
            close()
            current, body = None, []
        elif current is not None:
            body.append(line)
    close()
    return ContractIndex(clauses, source)


def load_contract(path: str | Path = CONTRACT_TEXT_PATH) -> ContractIndex:
    """Read and index a contract file (Markdown, UTF-8)."""
    path = Path(path)
    source = display_path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ContractFileError(f"cannot read contract {source}: {exc}") from exc
    return parse_contract(text, source)
