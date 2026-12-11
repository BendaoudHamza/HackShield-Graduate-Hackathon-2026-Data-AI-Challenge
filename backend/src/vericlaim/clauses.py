"""The general conditions (the contract): split a Markdown contract into clauses, and store each version.

A contract is Markdown with one heading per clause, as in data/synthetic-dataset/contracts/auto-policy-synthetic.md:

    # Synthetic Auto Policy
    ## Clause C-01 - Collision damage
    Collision damage is covered when ...

A version is never edited. A new text is stored as the next version, so a decision always cites the exact words
it was made with (see specs/002-admin-workspace).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vericlaim.db import ClauseRow, ContractVersionRow

_TITLE = re.compile(r"^#\s+(.+?)\s*$", re.M)
_CLAUSE = re.compile(r"^##\s+Clause\s+([A-Za-z0-9-]+)\s+-\s+(.+?)\s*$", re.M)


@dataclass(frozen=True)
class ClauseText:
    """One clause: its id (C-01), its title and its text exactly as written (paragraphs kept)."""

    clause_id: str
    title: str
    text: str


def parse_contract(markdown: str) -> tuple[str | None, list[ClauseText]]:
    """Return the contract's title (its first '# ' heading, or None) and its clauses in order. Raises ValueError
    when there is no clause, when a clause id is repeated, or when a clause has no text.
    """
    headings = list(_CLAUSE.finditer(markdown))
    if not headings:
        raise ValueError("no clause found: each clause needs a heading '## Clause <id> - <title>'")
    clauses = []
    for heading, following in zip(headings, [*headings[1:], None], strict=True):
        end = following.start() if following else len(markdown)
        text = re.sub(r"\n{3,}", "\n\n", markdown[heading.end():end].strip())
        clause_id = heading.group(1)
        if not text:
            raise ValueError(f"clause {clause_id} has no text")
        if any(c.clause_id == clause_id for c in clauses):
            raise ValueError(f"clause {clause_id} appears twice")
        clauses.append(ClauseText(clause_id=clause_id, title=heading.group(2), text=text))
    title = _TITLE.search(markdown)
    return (title.group(1) if title else None), clauses


def version_with_bytes(session: Session, data: bytes) -> ContractVersionRow | None:
    """The stored version made from exactly these bytes, if any."""
    sha = hashlib.sha256(data).hexdigest()
    return session.scalars(select(ContractVersionRow).where(ContractVersionRow.sha256 == sha)).first()


def store_contract(session: Session, source_name: str, data: bytes) -> ContractVersionRow:
    """Split a UTF-8 Markdown contract and store it as the next version. Raises ValueError when the file is not
    UTF-8 text or is not a contract (see parse_contract). The caller checks first that the bytes are new.
    """
    try:
        markdown = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("the contract must be a UTF-8 Markdown file") from exc
    title, clauses = parse_contract(markdown)
    number = (session.scalar(select(func.max(ContractVersionRow.version))) or 0) + 1
    row = ContractVersionRow(version=number, title=title or source_name, source_name=source_name,
                             sha256=hashlib.sha256(data).hexdigest())
    session.add(row)
    session.flush()
    session.add_all(ClauseRow(version=number, clause_id=c.clause_id, title=c.title, text=c.text, position=i)
                    for i, c in enumerate(clauses, start=1))
    session.commit()
    return row


def load_default_contract(session: Session, path: Path) -> ContractVersionRow:
    """Store the repo's contract as a version unless the same file is already stored (safe to run again)."""
    data = path.read_bytes()
    return version_with_bytes(session, data) or store_contract(session, path.name, data)
