"""Contract clause index (owner: AI). Step 1 = parsing; hybrid retrieval comes in step 2."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_CLAUSE = re.compile(r"^## Clause (C-\d+) - (.+?)\n\n(.+?)(?=\n## Clause |\Z)", re.S | re.M)


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str


class ClauseIndex:
    def __init__(self, clauses: list[Clause]):
        self._by_id = {c.clause_id: c for c in clauses}

    @classmethod
    def from_markdown(cls, path: Path) -> "ClauseIndex":
        text = Path(path).read_text(encoding="utf-8")
        found = [Clause(m.group(1), m.group(2).strip(), m.group(3).strip()) for m in _CLAUSE.finditer(text)]
        if not found:
            raise ValueError(f"Aucune clause trouvee dans {path}")
        return cls(found)

    @property
    def ids(self) -> set[str]:
        return set(self._by_id)

    def all(self) -> list[Clause]:
        return list(self._by_id.values())

    def get(self, clause_id: str) -> Clause | None:
        return self._by_id.get(clause_id)
