"""Form validation and normalization specialist agent."""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Mapping, Optional, Sequence

from backend.schemas import ErrorState, EvidenceItem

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


def _first_present(sources: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> Any:
    for src in sources:
        for key in keys:
            if key in src and src[key] is not None:
                return src[key]
    return None


def _non_empty_str(value: Any) -> Optional[str]:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return None


def _parse_iso_date(value: Any) -> Optional[str]:
    raw = _non_empty_str(value)
    if raw is None or len(raw) < 10:
        return None
    candidate = raw[:10]
    try:
        date.fromisoformat(candidate)
    except ValueError:
        return None
    return candidate


def _parse_non_negative_amount(value: Any) -> Optional[float]:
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
    raw_type: Optional[str], description: Optional[str]
) -> Optional[str]:
    if raw_type is not None:
        lowered = raw_type.lower()
        if lowered in _MECHANICAL_ALIASES:
            return "mechanical_failure"
        if lowered in _COLLISION_ALIASES:
            return "collision"
        return lowered

    if description is not None:
        desc_lower = description.lower()
        if any(term in desc_lower for term in ("mechanical", "engine failure", "panne", "without a collision")):
            return "mechanical_failure"
        if any(term in desc_lower for term in ("collision", "choc", "impact")):
            return "collision"
        return "unspecified"

    return None


def _infer_zone(raw_zone: Optional[str], description: Optional[str]) -> Optional[str]:
    source = raw_zone or description
    if source is None:
        return None
    text = source.lower()

    has_left = any(kw in text for kw in ("left", "gauche"))
    has_right = any(kw in text for kw in ("right", "droit", "droite"))
    has_side_part = any(
        kw in text
        for kw in ("lateral", "latéral", "portiere", "portière", "door", "aile", "fender")
    )

    if has_left:
        return "lateral gauche"
    if has_right:
        return "lateral droit"
    if has_side_part:
        return "lateral"
    if any(kw in text for kw in ("front", "avant", "bumper", "pare-chocs", "capot", "hood")):
        return "avant"
    if any(kw in text for kw in ("rear", "arriere", "arrière", "coffre", "trunk")):
        return "arriere"
    return raw_zone


def _has_repair_estimate(attachments: Any) -> bool:
    if not isinstance(attachments, list):
        return False
    for entry in attachments:
        if isinstance(entry, str):
            lower = entry.lower()
            if lower.endswith((".pdf", ".txt")) or "estimate" in lower or "devis" in lower:
                return True
        elif isinstance(entry, Mapping):
            att_type = str(entry.get("type", "")).lower()
            att_path = str(entry.get("path", "")).lower()
            if att_type in ("pdf", "document", "estimate") or att_path.endswith((".pdf", ".txt")):
                return True
    return False


async def analyze_form(
    claim: dict[str, Any],
) -> tuple[list[EvidenceItem], Optional[ErrorState]]:
    """Validate an incoming claim payload and emit normalized form EvidenceItems."""
    if not isinstance(claim, dict) or not claim:
        return [], "invalid_input"

    incident = claim.get("incident") or claim.get("sinistre")
    policy = claim.get("policy") or claim.get("police")
    sources: list[Mapping[str, Any]] = [
        src for src in (incident, policy, claim) if isinstance(src, Mapping)
    ]

    claim_id = _non_empty_str(
        _first_present([claim], ("claim_id", "id", "dossier_id", "numero_dossier"))
    )
    incident_date = _parse_iso_date(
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
        or incident_date is None
        or damage_type is None
        or declared_amount is None
    ):
        return [], "invalid_input"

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
    item = EvidenceItem(
        evidence_id="ev-form-claim-declaration",
        source_type="form",
        source_ref=f"claim.json#{claim_id}",
        claim=(
            f"Claimant declared {damage_type} on {incident_date} "
            f"with estimated amount {declared_amount:.0f} EUR: {summary_desc}"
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
        },
    )
    return [item], None
