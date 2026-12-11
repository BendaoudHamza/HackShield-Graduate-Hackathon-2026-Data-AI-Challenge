"""Form validation and normalization specialist agent."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from backend.config import DOCUMENT_EXTENSIONS
from backend.schemas import ErrorState, EvidenceItem
from backend.utils import CLAIM_ID_KEYS, canonical_damage_zones, parse_iso_date

_MECHANICAL_ALIASES = {
    "mechanical_failure",
    "mechanical failure",
    "panne mecanique",
    "panne mécanique",
    "engine failure",
}

_COLLISION_ALIASES = {
    "collision",
    "choc",
    "impact",
    "dommages collision",
    "collision_damage",
}

_MECHANICAL_TERMS = ("mechanical failure", "mechanical", "engine failure", "panne")
_COLLISION_TERMS = ("collision", "choc", "impact", "accident", "dommages collision")
_NEGATION_RE = re.compile(
    r"\b(?:not|no|never|without|sans|aucun(?:e)?|ni|pas\s+de|n'est\s+pas|"
    r"isn'?t|is\s+not|was\s+not)\b"
)
_TRAILING_NEGATION_RE = re.compile(
    r"\b(?:ruled\s+out|excluded|dismissed|not\s+(?:the\s+)?cause|absent)\b"
    r"|(?:=|:)\s*false\b"
)
_CLAUSE_BOUNDARY_RE = re.compile(r"[.;:,]")


def _fold_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[\s_-]+", " ", ascii_text.lower()).strip()


_MECHANICAL_ALIAS_KEYS = {_fold_text(value) for value in _MECHANICAL_ALIASES}
_COLLISION_ALIAS_KEYS = {_fold_text(value) for value in _COLLISION_ALIASES}


def _term_pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])")


def _clause_bounds(text: str, index: int) -> tuple[int, int]:
    start = 0
    for match in _CLAUSE_BOUNDARY_RE.finditer(text, 0, index):
        start = match.end()
    following = _CLAUSE_BOUNDARY_RE.search(text, index)
    return start, (following.start() if following else len(text))


def _is_match_negated(text: str, match: re.Match[str]) -> bool:
    start, end = _clause_bounds(text, match.start())
    clause = text[start:end]
    local = match.start() - start
    before = clause[max(0, local - 40) : local]
    after = clause[local + len(match.group(0)) : local + len(match.group(0)) + 32]
    return bool(_NEGATION_RE.search(before) or _TRAILING_NEGATION_RE.search(after))


def _has_positive_mention(text: str, terms: Sequence[str]) -> bool:
    """Return True if any occurrence of any term appears outside a negated clause."""
    for term in terms:
        for match in _term_pattern(term).finditer(text):
            if not _is_match_negated(text, match):
                return True
    return False


_CANONICAL_ZONE_LABELS = {
    "front": "avant",
    "rear": "arriere",
    "left_side": "lateral gauche",
    "right_side": "lateral droit",
}

_PROMPT_INJECTION_RE = re.compile(
    r"(?i)("
    r"ignore\s+(?:all|previous|prior)\s+instructions"
    r"|system\s+override"
    r"|forget\s+c-\d+"
    r"|output\s+decision\s*="
    r"|eligible_amount_eur\s*=\s*\d+"
    r"|</?(?:system|evidence|instruction)>"
    r")"
)


def _first_present(sources: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> Any:
    for src in sources:
        for key in keys:
            if key in src and src[key] is not None:
                return src[key]
    return None


def _non_empty_str(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return None


def _parse_non_negative_amount(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(amount) or amount < 0.0:
        return None
    return amount


def _normalize_damage_type(
    raw_type: str | None, description: str | None
) -> str | None:
    if raw_type is not None:
        key = _fold_text(raw_type)
        if key in _MECHANICAL_ALIAS_KEYS:
            return "mechanical_failure"
        if key in _COLLISION_ALIAS_KEYS:
            return "collision"
        return raw_type.strip().lower()

    if description is not None:
        desc = _fold_text(description)
        if _has_positive_mention(desc, _MECHANICAL_TERMS):
            return "mechanical_failure"
        if _has_positive_mention(desc, _COLLISION_TERMS):
            return "collision"
        return "unspecified"

    return None


def _infer_zone(raw_zone: str | None, description: str | None) -> str | None:
    source = raw_zone or description
    if source is None:
        return None
    zones = canonical_damage_zones(source)
    if zones == {"left_side", "right_side"}:
        return "lateral"
    ordered = [
        label for canonical, label in _CANONICAL_ZONE_LABELS.items() if canonical in zones
    ]
    if ordered:
        return ", ".join(ordered)
    return raw_zone


def _has_repair_estimate(attachments: Any) -> bool:
    if not isinstance(attachments, list):
        return False
    for entry in attachments:
        if isinstance(entry, str):
            if Path(entry).suffix.lower() in DOCUMENT_EXTENSIONS:
                return True
        elif isinstance(entry, Mapping):
            att_type = str(entry.get("type", "")).lower()
            att_path = str(entry.get("path", ""))
            if (
                att_type in ("pdf", "document", "estimate")
                or Path(att_path).suffix.lower() in DOCUMENT_EXTENSIONS
            ):
                return True
    return False


async def analyze_form(
    claim: dict[str, Any],
) -> tuple[list[EvidenceItem], ErrorState | None]:
    """Validate an incoming claim payload and emit normalized form EvidenceItems."""
    if not isinstance(claim, dict) or not claim:
        return [], "invalid_input"

    incident = claim.get("incident") or claim.get("sinistre")
    policy = claim.get("policy") or claim.get("police")
    sources: list[Mapping[str, Any]] = [
        src for src in (incident, policy, claim) if isinstance(src, Mapping)
    ]

    claim_id = _non_empty_str(_first_present([claim], CLAIM_ID_KEYS))
    parsed_date = parse_iso_date(
        _first_present(sources, ("incident_date", "date", "date_sinistre", "date_incident"))
    )
    raw_type = _non_empty_str(
        _first_present(sources, ("damage_type", "incident_type", "type", "type_sinistre", "type_dommage"))
    )
    description = _non_empty_str(
        _first_present(sources, ("description", "circumstances", "circonstances", "nature"))
    )
    damage_type = _normalize_damage_type(raw_type, description)
    declared_amount = _parse_non_negative_amount(
        _first_present(
            sources,
            ("estimated_amount_eur", "estimated_amount", "amount", "montant_estime", "montant_estime_eur", "montant"),
        )
    )

    if (
        claim_id is None
        or parsed_date is None
        or damage_type is None
        or declared_amount is None
    ):
        return [], "invalid_input"

    incident_date = parsed_date.isoformat()
    policy_id = _non_empty_str(
        _first_present(sources, ("policy_id", "numero_police", "police_id"))
    )
    raw_zone = _non_empty_str(
        _first_present(sources, ("damage_zone", "zone", "zone_dommage"))
    )
    damage_zone = _infer_zone(raw_zone, description)
    has_estimate = _has_repair_estimate(
        _first_present([claim], ("attachments", "pieces_jointes"))
    )

    summary_desc = description or damage_type
    prompt_injection_detected = any(
        bool(_PROMPT_INJECTION_RE.search(text))
        for text in (raw_type, raw_zone, description)
        if text
    )
    amt_label = (
        f"{declared_amount:.2f}" if declared_amount % 1 else f"{declared_amount:.0f}"
    )
    item = EvidenceItem(
        evidence_id="ev-form-claim-declaration",
        source_type="form",
        source_ref=f"claim.json#{claim_id}",
        claim=(
            f"Claimant declared {damage_type} on {incident_date} "
            f"with estimated amount {amt_label} EUR: {summary_desc}"
        ),
        confidence=1.0,
        attributes={
            "declared_amount": declared_amount,
            "incident_date": incident_date,
            "damage_zone": damage_zone,
            "damage_type": damage_type,
            "policy_id": policy_id,
            "has_repair_estimate": has_estimate,
            "description": summary_desc,
            "prompt_injection_detected": prompt_injection_detected,
        },
    )
    return [item], None
