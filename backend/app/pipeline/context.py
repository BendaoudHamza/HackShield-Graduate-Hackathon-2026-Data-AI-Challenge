"""Contexte d'exécution du pipeline : données partagées entre agents.

Le coordinateur (orchestrator.py) construit ce contexte une seule fois ;
chaque agent le lit, l'enrichit et écrit ses preuves dans l'EvidenceStore.
Les agents ne communiquent JAMAIS directement entre eux : tout passe par
l'EvidenceStore (frontière de schéma).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.schemas.evidence_store import EvidenceStore

AuditFn = Callable[..., None]


@dataclass
class DocumentInfo:
    """Métadonnées d'une pièce du dossier."""

    doc_id: str
    filename: str
    path: Path
    doc_type: str  # form|image|pdf|txt|contract
    mime: str = ""
    size_bytes: int = 0
    status: str = "pending"  # pending|ok|unreadable|rejected
    ocr_text: str | None = None
    analysis: dict[str, Any] = field(default_factory=dict)


@dataclass
class PolicyInfo:
    """Police d'assurance associée au dossier."""

    policy_id: str = ""
    product: str = ""
    effective_from: str = ""
    effective_to: str = ""
    coverage: list[str] = field(default_factory=list)
    deductible_eur: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)
    source: str = "policies.json"  # policies.json | claim-form | db


@dataclass
class ClaimContext:
    """État mutable du dossier pendant le traitement."""

    claim_id: str
    form: dict[str, Any] = field(default_factory=dict)
    form_source: str = ""  # chemin/nom de la déclaration
    documents: list[DocumentInfo] = field(default_factory=list)
    policy: PolicyInfo = field(default_factory=PolicyInfo)
    store: EvidenceStore | None = None
    audit: AuditFn | None = None
    timings: dict[str, float] = field(default_factory=dict)
    # Résultats intermédiaires (non canoniques, seuls les preuves font foi)
    estimate_fields: dict[str, Any] = field(default_factory=dict)
    damage_findings: list[dict[str, Any]] = field(default_factory=list)
    clause_matches: list[dict[str, Any]] = field(default_factory=list)
    fraud_result: dict[str, Any] = field(default_factory=dict)
    consistency_result: dict[str, Any] = field(default_factory=dict)
    processing_start: float = field(default_factory=time.perf_counter)

    def timing(self, agent: str, ms: float) -> None:
        self.timings[agent] = round(ms, 1)

    def log(self, event: str, level: str = "info", **payload: Any) -> None:
        if self.audit:
            self.audit(event=event, level=level, payload=payload)
