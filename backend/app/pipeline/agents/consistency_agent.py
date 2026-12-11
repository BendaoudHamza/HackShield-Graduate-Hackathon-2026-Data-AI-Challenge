"""Agent auditeur de cohérence — recoupement inter-documents.

Lit l'EvidenceStore et le contexte d'extraction (jamais les décisions)
et confronte : dates, montants, zones de dommage, présence du véhicule.
Met à jour `store.consistency` (consistent / ambiguous / inconsistent)
et alimente les signaux de fraude en cas de contradiction matérielle.
"""
from __future__ import annotations

import time
from datetime import date
from typing import Any

from app.config import settings
from app.pipeline.context import ClaimContext

ATTR_MISSING = "missing_evidence"


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def check_consistency(ctx: ClaimContext) -> dict[str, Any]:
    """Croise toutes les preuves ; met à jour store.consistency."""
    started = time.perf_counter()
    issues: list[str] = []
    missing: list[str] = []
    store = ctx.store

    from app.pipeline.agents.zones import canonical_zone, describe_zones

    incident = ctx.form.get("incident") or {}
    incident_type = str(incident.get("type", "")).lower()
    is_damage_claim = any(
        k in incident_type for k in ("collision", "theft", "vol", "glass", "vitre", "fire", "incendie")
    )

    # --- pièces requises (clause C-03) ---------------------------------
    has_estimate_amount = any(
        e.evidence_id == "ev-doc-estimate-amount" for e in store.evidences
    )
    has_image = any(e.source_type == "image" for e in store.evidences)
    has_damage_image_analysis = has_image and any(
        e.attributes.get("analysis_path") not in (None, "heuristic-fallback")
        for e in store.evidences if e.source_type == "image"
    )
    if not has_estimate_amount:
        missing.append("devis de réparation (montant)")
    if not has_image:
        missing.append("image du dommage")
    elif not has_damage_image_analysis:
        missing.append("analyse d'image exploitable (classifieur indisponible)")

    # --- cohérence des montants ----------------------------------------
    declared_amount = next(
        (e.attributes.get("declared_amount_eur") for e in store.evidences
         if e.evidence_id == "ev-form-declared-amount"), None)
    estimate_amount = next(
        (e.attributes.get("amount_eur") for e in store.evidences
         if e.evidence_id == "ev-doc-estimate-amount"), None)
    if declared_amount is not None and estimate_amount is not None:
        gap = abs(float(declared_amount) - float(estimate_amount))
        if gap > settings.amount_tolerance_eur:
            issues.append(
                f"Écart de montant déclaré/devis de {gap:.0f} EUR "
                f"(tolérance {settings.amount_tolerance_eur} EUR)."
            )
            if is_damage_claim:
                store.consistency.status = "inconsistent"
                # signal de fraude associé (clause C-04)
                store.fraud.signals.append(
                    "Contradiction matérielle : écart de montant entre déclaration et devis."
                )
                store.fraud.score = min(1.0, store.fraud.score + 0.15)

    # --- cohérence temporelle ------------------------------------------
    incident_date = next((e.attributes.get("incident_date") for e in store.evidences
                          if e.evidence_id == "ev-form-incident-date"), None)
    estimate_date = next((e.attributes.get("estimate_date") for e in store.evidences
                          if e.evidence_id == "ev-doc-estimate-date"), None)
    declared_at = _date(str(ctx.form.get("declared_at", ""))[:10])
    inc, est = _date(incident_date), _date(estimate_date)
    if inc and est and est < inc:
        issues.append(
            f"Chronologie impossible : devis daté {est.isoformat()} avant le "
            f"sinistre ({inc.isoformat()})."
        )
        if is_damage_claim:
            store.consistency.status = "inconsistent"
            store.fraud.signals.append(
                "Contradiction matérielle : date du devis antérieure au sinistre déclaré."
            )
            store.fraud.score = min(1.0, store.fraud.score + 0.20)
        else:
            store.consistency.status = "ambiguous"
    if inc and declared_at and declared_at < inc:
        issues.append(
            f"Déclaration ({declared_at.isoformat()}) antérieure au sinistre "
            f"({inc.isoformat()})."
        )
        store.consistency.status = "inconsistent"
        store.fraud.score = min(1.0, store.fraud.score + 0.20)

    # --- recoupement zones déclarées / observées (facettes canoniques) --
    declared_zones: set[str] = set()
    observed_zones: set[str] = set()
    for e in store.evidences:
        if e.evidence_id == "ev-form-declared-zones":
            declared_zones |= {str(z) for z in e.attributes.get("declared_zones", [])}
        if e.evidence_id == "ev-doc-estimate-zones":
            declared_zones |= {str(z) for z in e.attributes.get("damaged_zones", [])}
        if e.source_type == "image" and e.attributes.get("detected"):
            observed_zones.add(str(e.attributes.get("zone", "")))
    declared_facets: set[str] = set()
    for z in declared_zones:
        declared_facets |= canonical_zone(z)
    observed_facets: set[str] = set()
    for z in observed_zones:
        observed_facets |= canonical_zone(z)
    if declared_facets and observed_facets and not (declared_facets & observed_facets):
        issues.append(
            "Zones de dommage déclarées et observées ne se recoupent pas "
            f"(déclarées : {describe_zones(declared_facets)} ; "
            f"observées : {describe_zones(observed_facets)})."
        )
        store.consistency.status = "inconsistent"
        store.fraud.signals.append(
            "Contradiction matérielle : zones de dommage déclarées ≠ observées."
        )
        store.fraud.score = min(1.0, store.fraud.score + 0.15)

    # --- dommage déclaré mais aucune image exploitable ------------------
    incident_type = str((ctx.form.get("incident") or {}).get("type", "")).lower()
    if incident_type == "collision" and not has_image:
        issues.append("Sinistre de type collision sans aucune image du dommage.")
        if store.consistency.status == "consistent":
            store.consistency.status = "ambiguous"

    # --- résumé ----------------------------------------------------------
    if missing and store.consistency.status == "consistent":
        store.consistency.status = "ambiguous"
    for m in missing:
        issues.append(f"Pièce manquante : {m}.")

    store.consistency.issues = issues
    result = {
        "status": store.consistency.status,
        "issues": issues,
        ATTR_MISSING: bool(missing),
        "missing_list": missing,
    }
    ctx.consistency_result = result
    ctx.timing("consistency_agent", (time.perf_counter() - started) * 1000)
    ctx.log("consistency_checked", status=result["status"], issues=len(issues),
            missing=missing)
    return result
