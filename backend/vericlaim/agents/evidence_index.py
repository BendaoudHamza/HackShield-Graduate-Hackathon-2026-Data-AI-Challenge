"""Read-only helper giving typed access to evidences by id (used by analysis agents)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from typing import Any

from vericlaim.schemas import Evidence


class EvidenceIndex:
    """Lookup of evidences by id, with typed attribute accessors."""

    def __init__(self, evidences: Iterable[Evidence]) -> None:
        """Index ``evidences`` (later duplicates are ignored)."""
        self._by_id: dict[str, Evidence] = {}
        for evidence in evidences:
            self._by_id.setdefault(evidence.evidence_id, evidence)

    def __contains__(self, evidence_id: object) -> bool:
        return evidence_id in self._by_id

    def get(self, evidence_id: str) -> Evidence | None:
        """Evidence with this id, or ``None``."""
        return self._by_id.get(evidence_id)

    def attr(self, evidence_id: str, key: str) -> Any:
        """Attribute ``key`` of an evidence, or ``None`` if either is missing."""
        evidence = self._by_id.get(evidence_id)
        return evidence.attributes.get(key) if evidence else None

    def number(self, evidence_id: str, key: str) -> float | None:
        """Numeric attribute, or ``None``."""
        value = self.attr(evidence_id, key)
        return float(value) if isinstance(value, int | float) else None

    def date(self, evidence_id: str, key: str) -> dt.date | None:
        """ISO date (or datetime) attribute as a ``date``, or ``None``."""
        value = self.attr(evidence_id, key)
        if not isinstance(value, str):
            return None
        try:
            return dt.date.fromisoformat(value[:10])
        except ValueError:
            return None

    def by_source(self, source_type: str) -> list[Evidence]:
        """Evidences of one source type."""
        return [e for e in self._by_id.values() if e.source_type == source_type]
