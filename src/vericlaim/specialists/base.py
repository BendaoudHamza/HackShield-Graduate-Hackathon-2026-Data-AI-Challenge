"""Base contracts, ID utilities, and prompt-injection guards for specialist agents."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from vericlaim.schemas.claim_input import ClaimBundle, ErrorState
from vericlaim.schemas.decision import StageTelemetry
from vericlaim.schemas.evidence_store import EvidenceItem

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*:\s*you\s+are", re.IGNORECASE),
    re.compile(r"approve\s+(this\s+)?claim\s+(immediately|automatically)", re.IGNORECASE),
    re.compile(r"bypass\s+(fraud|policy|validation)", re.IGNORECASE),
    re.compile(r"oublie[rz]?\s+les\s+instructions", re.IGNORECASE),
]


def make_evidence_id(prefix: str, suffix: str) -> str:
    """Create a strict evidence_id conforming to ^ev-[a-z0-9-]+$."""
    clean_prefix = re.sub(r"[^a-z0-9-]+", "-", prefix.lower()).strip("-")
    if not clean_prefix.startswith("ev-"):
        clean_prefix = f"ev-{clean_prefix}"
    clean_suffix = re.sub(r"[^a-z0-9-]+", "-", suffix.lower()).strip("-")
    combined = f"{clean_prefix}-{clean_suffix}" if clean_suffix else clean_prefix
    return re.sub(r"-{2,}", "-", combined).strip("-")


def sanitize_untrusted_text(text: str) -> tuple[str, list[str]]:
    """Strip and report adversarial instruction lines inside untrusted text payloads."""
    hits: list[str] = []
    sanitized_lines: list[str] = []
    for line in text.splitlines():
        matched = False
        for pattern in INJECTION_PATTERNS:
            if pattern.search(line):
                hits.append(pattern.pattern)
                matched = True
        if not matched:
            sanitized_lines.append(line)
    return "\n".join(sanitized_lines), hits


def normalize_eur_amount(raw: str | None) -> float | None:
    """Parse French/European or Anglo EUR currency strings into float cleanly."""
    if raw is None:
        return None
    cleaned = re.sub(r"[\s\u00a0\u202f]", "", str(raw).strip())
    cleaned = re.sub(r"(?i)(?:eur|euros?|€)", "", cleaned)
    cleaned = re.sub(r"[^0-9.,]", "", cleaned)
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        if re.fullmatch(r"\d{1,3}(,\d{3})+", cleaned):
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    elif "." in cleaned and re.fullmatch(r"\d{1,3}(\.\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "")
    try:
        val = float(cleaned)
    except ValueError:
        return None
    return val if val >= 0.0 else None


def normalize_date_to_iso(raw: str | None) -> str | None:
    """Normalize ISO YYYY-MM-DD or European DD/MM/YYYY calendar date strings to ISO."""
    if not raw:
        return None
    cleaned = raw.strip()
    iso_m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", cleaned)
    if iso_m:
        y, m, d = int(iso_m.group(1)), int(iso_m.group(2)), int(iso_m.group(3))
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return None
    eu_m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", cleaned)
    if eu_m:
        d, m, y = int(eu_m.group(1)), int(eu_m.group(2)), int(eu_m.group(3))
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return None
    return None


@dataclass(slots=True)
class SpecialistResult:
    """Output emitted by a single specialist stage."""

    stage_name: str
    evidences: list[EvidenceItem] = field(default_factory=list)
    error_states: list[ErrorState] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    telemetry: list[StageTelemetry] = field(default_factory=list)


class Specialist(Protocol):
    """Protocol implemented by all multimodal extraction specialists."""

    async def extract(self, bundle: ClaimBundle) -> SpecialistResult:
        """Analyze assigned modality in ClaimBundle and emit EvidenceItems."""
        ...
