"""Operations sur l'EvidenceStore : construction, ecriture JSON, verification des citations.

Principe : le store est toujours construit et valide PAR LE CODE. Un LLM ne fait que
proposer des valeurs ; le code les controle puis les ajoute (voir `schemas.Evidence`).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .schemas import CLAUSE_ID_PATTERN, EVIDENCE_ID_PATTERN, Clause, EvidenceStore


class CitationInvalid(Exception):
    """Une citation pointe vers une preuve ou une clause qui n'existe pas."""

    def __init__(self, missing: list[str]):
        super().__init__(f"citations invalides: {missing}")
        self.missing = missing


@dataclass
class CitationReport:
    valid: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


def check_citations(cited_ids: list[str], store: EvidenceStore, clauses: list[Clause]) -> CitationReport:
    """Classe chaque identifiant cite : existant (preuve `ev-...` ou clause `C-xx`) ou inexistant."""
    known_evidence = store.ids()
    known_clauses = {c.clause_id for c in clauses}
    report = CitationReport()
    for cid in cited_ids:
        if EVIDENCE_ID_PATTERN.match(cid) and cid in known_evidence:
            report.valid.append(cid)
        elif CLAUSE_ID_PATTERN.match(cid) and cid in known_clauses:
            report.valid.append(cid)
        else:
            report.missing.append(cid)
    return report


def validate_citations(cited_ids: list[str], store: EvidenceStore, clauses: list[Clause]) -> None:
    """Leve `CitationInvalid` si au moins une citation est inventee. Etat d'erreur : citation_invalid."""
    report = check_citations(cited_ids, store, clauses)
    if not report.ok:
        raise CitationInvalid(report.missing)


# --------------------------------------------------------------------------
# Lecture / ecriture JSON
# --------------------------------------------------------------------------
def save_store(store: EvidenceStore, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store.model_dump(mode="json", exclude_none=True), ensure_ascii=False, indent=2), encoding="utf-8")


def load_store(path: Path) -> EvidenceStore:
    return EvidenceStore.model_validate(json.loads(path.read_text(encoding="utf-8")))
