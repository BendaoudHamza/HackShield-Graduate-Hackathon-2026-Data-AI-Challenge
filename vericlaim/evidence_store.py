"""EvidenceStore: the only channel between specialists and the arbiter.

Specialists (form / document / image agents) read raw files and *write* evidences.
The arbiter only ever receives `store.to_dict()` - a plain JSON object - and is
tested with every raw file made unreadable (tests/test_arbiter_blind.py).
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from typing import Any

import jsonschema

from .config import SCHEMA_PATH

# Stable, readable ids ("ev-pdf-estimate-amount-1") so a claim handler can follow a citation in
# the PDF report back to the exact piece of evidence; the regex keeps them URL/JSON safe.
EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")
SOURCE_TYPES = {"form", "image", "pdf", "audio", "contract"}


class EvidenceError(ValueError):
    pass


@dataclass
class Evidence:
    evidence_id: str
    source_type: str
    claim: str
    confidence: float
    source_ref: str = ""
    attributes: dict[str, Any] = field(default_factory=dict)
    method: str = ""  # how it was produced: rule, regex, yolov8s-seg, xlm-roberta, ocr...

    def to_dict(self) -> dict[str, Any]:
        attrs = dict(self.attributes)
        if self.method:
            attrs.setdefault("method", self.method)
        return {
            "evidence_id": self.evidence_id,
            "source_type": self.source_type,
            "source_ref": self.source_ref,
            "claim": self.claim,
            "confidence": round(float(self.confidence), 4),
            "attributes": attrs,
        }


class EvidenceStore:
    def __init__(self, claim_id: str):
        self.claim_id = claim_id
        self._ev: dict[str, Evidence] = {}
        self._lock = threading.Lock()  # specialists write in parallel
        self.fraud: dict[str, Any] = {"score": 0.0, "signals": []}
        self.consistency: dict[str, Any] = {"status": "consistent", "issues": []}
        self.findings: list[dict[str, Any]] = []  # structured consistency findings

    # -- writing ----------------------------------------------------------
    def add(self, ev: Evidence) -> str:
        if not EVIDENCE_ID_RE.match(ev.evidence_id):
            raise EvidenceError(f"invalid evidence_id {ev.evidence_id!r}")
        if ev.source_type not in SOURCE_TYPES:
            raise EvidenceError(f"invalid source_type {ev.source_type!r}")
        if not 0.0 <= float(ev.confidence) <= 1.0:
            raise EvidenceError(f"confidence out of range for {ev.evidence_id}")
        with self._lock:
            if ev.evidence_id in self._ev:
                raise EvidenceError(f"duplicate evidence_id {ev.evidence_id}")
            self._ev[ev.evidence_id] = ev
        return ev.evidence_id

    # -- reading ----------------------------------------------------------
    def __contains__(self, evidence_id: str) -> bool:
        return evidence_id in self._ev

    def get(self, evidence_id: str) -> Evidence | None:
        return self._ev.get(evidence_id)

    def ids(self) -> list[str]:
        return list(self._ev)

    def by_type(self, source_type: str) -> list[Evidence]:
        return [e for e in self._ev.values() if e.source_type == source_type]

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "domain": "auto",
            "evidences": [e.to_dict() for e in self._ev.values()],
            "fraud": {"score": round(float(self.fraud["score"]), 4), "signals": list(self.fraud["signals"])},
            "consistency": {"status": self.consistency["status"], "issues": list(self.consistency["issues"])},
            "findings": list(self.findings),
        }

    def validate(self) -> list[str]:
        """Validate against contracts/evidence-store.schema.json. Returns error messages."""
        return validate_store_dict(self.to_dict())


_SCHEMA: dict | None = None


def validate_store_dict(data: dict[str, Any]) -> list[str]:
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    v = jsonschema.Draft202012Validator(_SCHEMA)
    return [f"{'/'.join(map(str, e.path))}: {e.message}" for e in v.iter_errors(data)]
