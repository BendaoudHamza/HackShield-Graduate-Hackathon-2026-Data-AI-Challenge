"""Deterministic form and policy evidence specialist."""

from __future__ import annotations

import re
import time
from datetime import date

from vericlaim.schemas.claim_input import ClaimBundle, ErrorState
from vericlaim.schemas.decision import StageTelemetry
from vericlaim.schemas.evidence_store import EvidenceItem, SourceType
from vericlaim.specialists.base import SpecialistResult


def _parse_strict_iso_date(raw: str | None) -> tuple[date | None, str | None]:
    """Validate strictly formatted YYYY-MM-DD calendar date strings."""
    if raw is None or not raw.strip():
        return None, "date absente"
    cleaned = raw.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return None, f"format non ISO '{cleaned}' (YYYY-MM-DD attendu)"
    try:
        return date.fromisoformat(cleaned), None
    except ValueError:
        return None, f"date calendaire invalide '{cleaned}'"


def _is_date_within_policy(
    incident_date_str: str,
    effective_from: str | None,
    effective_to: str | None,
) -> tuple[bool | None, list[str]]:
    """Validate incident and policy dates and return (within_window_or_none, errors)."""
    errors: list[str] = []
    inc, inc_err = _parse_strict_iso_date(incident_date_str)
    if inc is None:
        errors.append(f"Date de sinistre invalide ({inc_err}).")
        return None, errors

    if not effective_from and not effective_to:
        return None, errors
    if not effective_from or not effective_to:
        errors.append("Fenetre de validite de la police incomplete (effective_from/effective_to).")
        return None, errors

    start, start_err = _parse_strict_iso_date(effective_from)
    end, end_err = _parse_strict_iso_date(effective_to)
    if start is None or end is None:
        detail = start_err or end_err or "format invalide"
        errors.append(f"Dates d'effet de la police invalides ({detail}).")
        return None, errors
    if start > end:
        errors.append(
            f"Fenetre d'effet de police inversee ({start.isoformat()} > {end.isoformat()})."
        )
        return None, errors
    return (start <= inc <= end), errors


class FormAndPolicySpecialist:
    """Extracts canonical form fields and policy coverage/date facts into EvidenceStore."""

    async def extract(self, bundle: ClaimBundle) -> SpecialistResult:
        """Emit deterministic form and policy evidences without invoking an LLM."""
        start = time.perf_counter()
        evidences: list[EvidenceItem] = []
        error_states: list[ErrorState] = []
        notes: list[str] = []

        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type=SourceType.FORM,
                source_ref=f"{bundle.claim_id}#/incident/date",
                claim=f"La date du sinistre declaree est le {bundle.incident.date}.",
                confidence=1.0,
                attributes={"incident_date": bundle.incident.date},
            )
        )

        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-incident-type",
                source_type=SourceType.FORM,
                source_ref=f"{bundle.claim_id}#/incident/type",
                claim=(
                    f"Type d'incident declare : {bundle.incident.incident_type}. "
                    f"Description : {bundle.incident.description}"
                ),
                confidence=1.0,
                attributes={
                    "incident_type": bundle.incident.incident_type,
                    "description": bundle.incident.description,
                    "reported_by": bundle.reported_by,
                },
            )
        )

        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-declared-amount",
                source_type=SourceType.FORM,
                source_ref=f"{bundle.claim_id}#/estimated_amount_eur",
                claim=(
                    f"Le montant estime declare dans le formulaire est de "
                    f"{bundle.estimated_amount_eur:.0f} EUR."
                ),
                confidence=1.0,
                attributes={"declared_amount_eur": bundle.estimated_amount_eur},
            )
        )

        policy = bundle.policy
        if policy is None:
            error_states.append(ErrorState.INVALID_INPUT)
            notes.append("Aucune police associee au dossier.")
        else:
            active, date_errors = _is_date_within_policy(
                bundle.incident.date,
                policy.effective_from,
                policy.effective_to,
            )
            if date_errors:
                error_states.append(ErrorState.INVALID_INPUT)
                notes.extend(date_errors)
            has_collision = "collision_damage" in policy.coverage
            coverage_label = ", ".join(policy.coverage) if policy.coverage else "aucune"
            evidences.append(
                EvidenceItem(
                    evidence_id="ev-policy-coverage",
                    source_type=SourceType.CONTRACT,
                    source_ref=f"{policy.policy_id}#coverage",
                    claim=(
                        f"Police {policy.policy_id} ({policy.product}) : "
                        f"garanties [{coverage_label}], "
                        f"franchise {policy.deductible_eur:.0f} EUR."
                    ),
                    confidence=1.0,
                    attributes={
                        "policy_id": policy.policy_id,
                        "product": policy.product,
                        "coverage": policy.coverage,
                        "collision_covered": has_collision,
                        "deductible_eur": policy.deductible_eur,
                    },
                )
            )
            if policy.effective_from and policy.effective_to:
                validity_text = (
                    "dans la periode de validite"
                    if active
                    else "hors periode de validite"
                    if active is False
                    else "periode non verifiable"
                )
                evidences.append(
                    EvidenceItem(
                        evidence_id="ev-policy-effective-dates",
                        source_type=SourceType.CONTRACT,
                        source_ref=f"{policy.policy_id}#effective_dates",
                        claim=(
                            f"La police est valide du {policy.effective_from} "
                            f"au {policy.effective_to} "
                            f"({validity_text} pour le {bundle.incident.date})."
                        ),
                        confidence=1.0,
                        attributes={
                            "effective_from": policy.effective_from,
                            "effective_to": policy.effective_to,
                            "policy_active_on_incident_date": active,
                        },
                    )
                )

        latency_ms = (time.perf_counter() - start) * 1000.0
        return SpecialistResult(
            stage_name="form_policy_specialist",
            evidences=evidences,
            error_states=error_states,
            notes=notes,
            telemetry=[
                StageTelemetry(
                    stage="form_policy_specialist",
                    status="ok" if not error_states else "error",
                    latency_ms=latency_ms,
                    used_llm=False,
                    error_state=error_states[0] if error_states else None,
                )
            ],
        )
