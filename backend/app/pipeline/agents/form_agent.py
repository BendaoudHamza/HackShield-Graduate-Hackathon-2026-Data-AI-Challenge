"""Agent analyste de déclaration (formulaire JSON).

Extrait les champs importants de la déclaration de sinistre et écrit une
preuve traçable par champ (source_ref = chemin JSON exact), conformément
à l'exigence de traçabilité de chaque information vers sa source.
"""
from __future__ import annotations

import time
from typing import Any

from app.pipeline.context import ClaimContext
from app.schemas.evidence_store import EvidenceItem

DATE_KEYS = ("date",)
AMOUNT_KEYS = ("estimated_amount_eur", "amount_eur")


def _extract_dates(form: dict[str, Any]) -> dict[str, str]:
    """Récupère incident.date et declared_at (si présent)."""
    out: dict[str, str] = {}
    incident = form.get("incident") or {}
    if isinstance(incident.get("date"), str):
        out["incident_date"] = incident["date"]
    if isinstance(form.get("declared_at"), str):
        declared = form["declared_at"]
        out["declared_at"] = declared[:10] if len(declared) >= 10 else declared
    return out


def process_form(ctx: ClaimContext) -> None:
    """Analyse le formulaire et écrit les preuves `ev-form-*`."""
    started = time.perf_counter()
    form = ctx.form
    if not form:
        ctx.timing("form_agent", 0.0)
        return

    incident: dict[str, Any] = form.get("incident") or {}
    policy: dict[str, Any] = form.get("policy") or {}

    # --- preuve : date du sinistre ------------------------------------
    dates = _extract_dates(form)
    if "incident_date" in dates:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref=f"{ctx.form_source}#/incident/date",
                claim=f"La date du sinistre déclarée est le {dates['incident_date']}.",
                confidence=1.0,
                attributes={"incident_date": dates["incident_date"]},
            )
        )

    # --- preuve : type et description ---------------------------------
    if incident.get("type"):
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-form-incident-type",
                source_type="form",
                source_ref=f"{ctx.form_source}#/incident/type",
                claim=(
                    "Le sinistre déclaré est de type "
                    f"« {incident['type']} » : {incident.get('description', '')}".rstrip(" :")
                    + "."
                ),
                confidence=1.0,
                attributes={
                    "incident_type": incident["type"],
                    "description": incident.get("description", ""),
                },
            )
        )

    # --- preuve : montant estimé déclaré ------------------------------
    declared_amount = incident.get("estimated_amount_eur") or form.get("estimated_amount_eur")
    if isinstance(declared_amount, (int, float)):
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-form-declared-amount",
                source_type="form",
                source_ref=f"{ctx.form_source}#/incident/estimated_amount_eur",
                claim=f"Le montant estimé déclaré est de {declared_amount} EUR.",
                confidence=1.0,
                attributes={"declared_amount_eur": declared_amount},
            )
        )

    # --- preuve : police référencée -----------------------------------
    policy_id = policy.get("policy_id") or form.get("policy_id")
    if policy_id:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-form-policy-ref",
                source_type="form",
                source_ref=f"{ctx.form_source}#/policy/policy_id",
                claim=f"Le dossier référence la police {policy_id}.",
                confidence=1.0,
                attributes={
                    "policy_id": policy_id,
                    "declared_coverage": policy.get("coverage", ""),
                    "declared_deductible_eur": policy.get("deductible_eur"),
                },
            )
        )

    # --- preuve : véhicule (si déclaré) -------------------------------
    vehicle = form.get("vehicle") or {}
    if vehicle:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-form-vehicle",
                source_type="form",
                source_ref=f"{ctx.form_source}#/vehicle",
                claim=(
                    f"Véhicule déclaré : {vehicle.get('make', 'n/a')} "
                    f"{vehicle.get('model', '')} ({vehicle.get('plate', 'plaque non fournie')})."
                ),
                confidence=1.0,
                attributes={k: v for k, v in vehicle.items() if isinstance(v, (str, int, float))},
            )
        )

    # Zones déclarées (utile pour le recoupement image/déclaration)
    declared_zones = incident.get("damaged_zones") or form.get("damaged_zones") or []
    if declared_zones:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-form-declared-zones",
                source_type="form",
                source_ref=f"{ctx.form_source}#/incident/damaged_zones",
                claim=f"Zones endommagées déclarées : {', '.join(map(str, declared_zones))}.",
                confidence=1.0,
                attributes={"declared_zones": declared_zones},
            )
        )

    ctx.timing("form_agent", (time.perf_counter() - started) * 1000)
    ctx.log("form_analyzed", fields=len(ctx.store.evidences))
