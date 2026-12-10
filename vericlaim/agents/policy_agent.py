"""S4a - Policy agent.

Reads ONE kind of input: the policy terms attached to the claim (period, coverage
list, deductible). Returns facts about the policy plus two derived booleans that
compare the policy with the declared incident. It does NOT decide coverage: it
reports "the incident date is inside the period" / "the coverage list contains the
guarantee this incident type needs"; applying the contract is the contract agent's
and the arbiter's job.

Evidence emitted (all ``source_type="form"``, ``confidence=1.0``: structured data):

    ev-policy-period      effective_from, effective_to, incident_date, incident_in_policy_period
    ev-policy-coverage    coverage (normalized codes), incident_type, required_coverage,
                          coverage_includes_incident_type
    ev-policy-deductible  deductible_eur

Unknown values are reported as ``None`` (never guessed): a missing policy period gives
``incident_in_policy_period=None`` and ``period_known=False``; an incident type with no
known guarantee mapping gives ``coverage_includes_incident_type=None``. Confidence stays
1.0 because the evidence states, with certainty, what the policy data does contain.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

from vericlaim.schemas import Claim, Evidence, ExtractionError

# incident type (form) -> guarantee code that must be in the policy coverage list
REQUIRED_COVERAGE: dict[str, str] = {
    "collision": "collision_damage",
    "mechanical_failure": "mechanical_breakdown",
    "theft": "theft",
    "glass": "glass",
}

# free-text guarantee labels (e.g. the sample claim says "dommages collision")
_COVERAGE_ALIASES: dict[str, str] = {
    "dommages_collision": "collision_damage",
    "dommage_collision": "collision_damage",
    "collision": "collision_damage",
    "vol": "theft",
    "bris_de_glace": "glass",
    "panne_mecanique": "mechanical_breakdown",
}


def normalize_coverage(label: str) -> str:
    """'Dommages collision' -> 'collision_damage'; 'third_party_liability' unchanged."""
    text = unicodedata.normalize("NFKD", label or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return _COVERAGE_ALIASES.get(text, text)


def _num(value: float | None) -> int | float | None:
    if value is None:
        return None
    value = float(value)
    return int(value) if value.is_integer() else round(value, 2)


def _in_period(day: date, start: date | None, end: date | None) -> bool | None:
    """Inclusive on both ends. None when the period is not fully known."""
    if start is None or end is None:
        return None
    return start <= day <= end


def run(claim: Claim, base_dir: Path) -> list[Evidence]:
    """Turn the policy terms into evidence. ``base_dir`` is unused (no file is read)."""
    policy = claim.policy
    if policy is None or not policy.policy_id:
        raise ExtractionError("policy: no policy attached to the claim")

    pid = policy.policy_id
    incident_date = claim.incident.date
    incident_type = (claim.incident.type or "").strip()

    # --- period -------------------------------------------------------------
    start, end = policy.effective_from, policy.effective_to
    in_period = _in_period(incident_date, start, end)
    period_known = in_period is not None
    if in_period is True:
        period_claim = (
            f"La police {pid} est valide du {start.isoformat()} au {end.isoformat()} ; "
            f"le sinistre du {incident_date.isoformat()} se situe dans cette periode."
        )
    elif in_period is False:
        period_claim = (
            f"La police {pid} est valide du {start.isoformat()} au {end.isoformat()} ; "
            f"le sinistre du {incident_date.isoformat()} se situe hors de cette periode."
        )
    else:
        period_claim = f"La periode de validite de la police {pid} n'est pas renseignee."

    # --- coverage -----------------------------------------------------------
    coverage = sorted({normalize_coverage(c) for c in policy.coverage if normalize_coverage(c)})
    required = REQUIRED_COVERAGE.get(incident_type)
    includes: bool | None = None if required is None else required in coverage
    listed = ", ".join(coverage) if coverage else "aucune garantie"
    if includes is True:
        coverage_claim = (
            f"La police {pid} couvre : {listed} ; "
            f"le type de sinistre declare ({incident_type}) correspond a une garantie souscrite."
        )
    elif includes is False:
        coverage_claim = (
            f"La police {pid} couvre : {listed} ; "
            f"le type de sinistre declare ({incident_type}) ne correspond a aucune garantie souscrite."
        )
    else:
        coverage_claim = (
            f"La police {pid} couvre : {listed} ; "
            f"le type de sinistre declare ({incident_type or 'non precise'}) ne peut pas etre rattache a une garantie connue."
        )

    # --- deductible ---------------------------------------------------------
    deductible = _num(policy.deductible_eur)  # None when the policy does not state one
    if deductible is None:
        deductible_claim = f"La franchise de la police {pid} n'est pas renseignee."
    else:
        deductible_claim = f"La franchise applicable a la police {pid} est de {deductible} EUR."

    return [
        Evidence(
            evidence_id="ev-policy-period",
            source_type="form",
            source_ref=f"policy:{pid}#/period",
            claim=period_claim,
            confidence=1.0,
            attributes={
                "policy_id": pid,
                "effective_from": start.isoformat() if start else None,
                "effective_to": end.isoformat() if end else None,
                "incident_date": incident_date.isoformat(),
                "period_known": period_known,
                "incident_in_policy_period": in_period,
            },
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="form",
            source_ref=f"policy:{pid}#/coverage",
            claim=coverage_claim,
            confidence=1.0,
            attributes={
                "policy_id": pid,
                "coverage": coverage,
                "incident_type": incident_type,
                "required_coverage": required,
                "coverage_includes_incident_type": includes,
            },
        ),
        Evidence(
            evidence_id="ev-policy-deductible",
            source_type="form",
            source_ref=f"policy:{pid}#/deductible_eur",
            claim=deductible_claim,
            confidence=1.0,
            attributes={"policy_id": pid, "deductible_eur": deductible, "currency": "EUR"},
        ),
    ]