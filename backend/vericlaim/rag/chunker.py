"""Clause-level chunking of the Markdown contract.

The synthetic contract uses one level-2 heading per clause::

    ## Clause C-01 - Collision damage

    Collision damage is covered when ...

Each heading starts a chunk that ends at the next level-2 heading, so a citation always points
to a complete clause.
"""

from __future__ import annotations

import re
from pathlib import Path

from vericlaim.rag.models import Clause

_HEADING = re.compile(r"^##\s+Clause\s+(C-\d{2})\s*[-–—:]\s*(.+?)\s*$", re.MULTILINE)
_ANY_H2 = re.compile(r"^##\s", re.MULTILINE)


class ContractParseError(ValueError):
    """The contract file is missing, empty or not in the expected clause format."""


def _clean(body: str) -> str:
    """Collapse whitespace and drop Markdown inline code backticks."""
    return " ".join(body.replace("`", "").split())


def parse_contract(markdown: str, source_name: str = "contract.md") -> list[Clause]:
    """Split a Markdown contract into clauses.

    Args:
        markdown: Contract text.
        source_name: File name used in each clause's ``source_ref`` (``<name>#C-01``).

    Returns:
        Clauses in document order.

    Raises:
        ContractParseError: No clause found, duplicated id, or a clause with no text.
    """
    headings = list(_HEADING.finditer(markdown))
    if not headings:
        raise ContractParseError(f"{source_name}: no '## Clause C-XX - Title' heading found")

    clauses: list[Clause] = []
    for match in headings:
        start = match.end()
        next_h2 = _ANY_H2.search(markdown, start)
        body = _clean(markdown[start : next_h2.start() if next_h2 else len(markdown)])
        clause_id, title = match.group(1), match.group(2).strip()
        if not body:
            raise ContractParseError(f"{source_name}: clause {clause_id} has no text")
        clauses.append(
            Clause(
                clause_id=clause_id,
                title=title,
                text=body,
                source_ref=f"{source_name}#{clause_id}",
            )
        )

    ids = [c.clause_id for c in clauses]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ContractParseError(f"{source_name}: duplicated clause ids {duplicates}")
    return clauses


def load_contract(path: Path) -> list[Clause]:
    """Read and parse the contract at ``path``.

    Raises:
        ContractParseError: The file does not exist or cannot be parsed.
    """
    if not path.is_file():
        raise ContractParseError(f"contract file not found: {path.name}")
    return parse_contract(path.read_text(encoding="utf-8"), source_name=path.name)
