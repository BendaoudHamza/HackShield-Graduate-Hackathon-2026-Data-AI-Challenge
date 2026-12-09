"""Policy lookup, effective-date validation, coverage matching, and deductible agent."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Optional

from backend.schemas import ErrorState, EvidenceItem
from backend.utils import is_finite_number, parse_iso_date

_DEFAULT_POLICIES_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "data"
    / "synthetic-dataset"
    / "policies.json"
)

_DAMAGE_TO_COVERAGE: dict[str, set[str]] = {
    "collision": {"collision_damage", "dommages collision"},
    "collision_damage": {"collision_damage", "dommages collision"},
    "theft": {"theft", "vol"},
    "glass": {"glass", "bris de glace"},
}


@lru_cache(maxsize=4)
def _load_policies_map(policies_path_str: str) -> dict[str, dict[str, Any]]:
    raw = json.loads(Path(policies_path_str).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("policies.json must contain a JSON list")
    return {
        str(entry["policy_id"]): entry
        for entry in raw
        if isinstance(entry, dict) and entry.get("policy_id")
    }


def _normalize_policy_id(policy_id: Optional[str]) -> str:
    if not policy_id:
        return "unknown"
    slug = re.sub(r"[^a-z0-9]+", "-", policy_id.lower()).strip("-")
    return slug or "unknown"


def _normalize_coverages(raw_cov: Any) -> list[str]:
    if isinstance(raw_cov, list):
        return [str(c).strip().lower() for c in raw_cov if str(c).strip()]
    if isinstance(raw_cov, str) and raw_cov.strip():
        return [raw_cov.strip().lower()]
    return []


def compute_eligible_amount(
    approved_estimate_eur: Optional[float],
    deductible_eur: Optional[float],
) -> Optional[float]:
    """Compute eligible payout after subtracting the policy deductible."""
    if not is_finite_number(approved_estimate_eur):
        return None
    deductible = (
        float(deductible_eur)
        if is_finite_number(deductible_eur) and float(deductible_eur) >= 0.0
        else 0.0
    )
    return round(max(0.0, float(approved_estimate_eur) - deductible), 2)


async def analyze_policy(
    claim_id: str,
    policy_id: Optional[str],
    incident_date: Optional[str],
    damage_type: Optional[str],
    *,
    policies_path: Optional[Path] = None,
    inline_policy: Optional[Mapping[str, Any]] = None,
) -> tuple[list[EvidenceItem], Optional[ErrorState]]:
    """Validate policy existence, effective dates, coverage, and deductible."""
    resolved_path = policies_path or _DEFAULT_POLICIES_PATH
    try:
        policies_by_id = _load_policies_map(str(resolved_path.resolve()))
    except (OSError, ValueError, json.JSONDecodeError):
        return [], "extraction_failed"

    pid = policy_id.strip() if isinstance(policy_id, str) and policy_id.strip() else None
    policy_record = policies_by_id.get(pid) if pid else None

    if policy_record is None and inline_policy and policies_path is None:
        inline_cov = _normalize_coverages(inline_policy.get("coverage"))
        if inline_cov:
            policy_record = {
                "policy_id": pid or str(inline_policy.get("policy_id") or "INLINE"),
                "coverage": inline_cov,
                "deductible_eur": inline_policy.get("deductible_eur", 0),
                "effective_from": inline_policy.get("effective_from"),
                "effective_to": inline_policy.get("effective_to"),
            }
            pid = str(policy_record["policy_id"])

    norm_id = _normalize_policy_id(pid)
    evidence_id = f"ev-policy-{norm_id}"

    if policy_record is None:
        item = EvidenceItem(
            evidence_id=evidence_id,
            source_type="contract",
            source_ref=f"policies.json#{pid or 'missing'}",
            claim=f"Policy {pid or 'unspecified'} was not found in active policy registry.",
            confidence=0.95,
            attributes={
                "claim_id": claim_id,
                "policy_id": pid,
                "is_found": False,
                "is_active": False,
                "covers_damage_type": False,
                "deductible_eur": None,
                "coverages": [],
            },
        )
        return [item], "needs_human_review"

    coverages = _normalize_coverages(policy_record.get("coverage"))
    deductible_raw = policy_record.get("deductible_eur", 0)
    deductible_eur = (
        float(deductible_raw)
        if is_finite_number(deductible_raw) and float(deductible_raw) >= 0.0
        else 0.0
    )

    inc_date = parse_iso_date(incident_date)
    eff_from = parse_iso_date(policy_record.get("effective_from"))
    eff_to = parse_iso_date(policy_record.get("effective_to"))

    if eff_from is None and eff_to is None:
        is_active = True
    elif inc_date is None:
        is_active = False
    else:
        after_start = eff_from is None or inc_date >= eff_from
        before_end = eff_to is None or inc_date <= eff_to
        is_active = after_start and before_end

    dmg_key = (damage_type or "").strip().lower()
    accepted_coverages = _DAMAGE_TO_COVERAGE.get(dmg_key)
    covers_damage_type: Optional[bool]
    err_state: Optional[ErrorState] = None
    if accepted_coverages is None:
        covers_damage_type = None
        err_state = "needs_human_review"
    else:
        covers_damage_type = bool(accepted_coverages & set(coverages))

    if not is_active:
        status_note = (
            f"Policy {pid} is inactive/expired for incident date {incident_date} "
            f"(effective {policy_record.get('effective_from')} to {policy_record.get('effective_to')})."
        )
    elif covers_damage_type is None:
        status_note = (
            f"Policy {pid} coverage for damage type '{damage_type}' is indeterminate "
            "and requires human verification."
        )
    elif not covers_damage_type:
        status_note = (
            f"Policy {pid} coverages {coverages} do not cover declared damage type '{damage_type}'."
        )
    else:
        status_note = (
            f"Policy {pid} is active for {incident_date}, covers '{damage_type}', "
            f"with deductible {deductible_eur:.0f} EUR."
        )

    item = EvidenceItem(
        evidence_id=evidence_id,
        source_type="contract",
        source_ref=f"policies.json#{pid}",
        claim=status_note,
        confidence=1.0,
        attributes={
            "claim_id": claim_id,
            "policy_id": pid,
            "is_found": True,
            "is_active": is_active,
            "covers_damage_type": covers_damage_type,
            "deductible_eur": deductible_eur,
            "coverages": coverages,
            "effective_from": policy_record.get("effective_from"),
            "effective_to": policy_record.get("effective_to"),
        },
    )
    return [item], err_state
