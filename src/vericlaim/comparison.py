"""Side-by-side view of what the policyholder declared versus what specialists extracted.

The comparison is derived only from the validated EvidenceStore. Conflict status re-uses the
fraud scorecard (no rule is re-implemented here), so the UI and the auditor never disagree.
"""

from __future__ import annotations

from typing import Any

from .schemas import EvidenceItem, EvidenceStore

MISSING_IMAGE_EVIDENCE_ID = "ev-missing-image"


def _side(ev: EvidenceItem | None, key: str) -> dict[str, Any] | None:
    if ev is None:
        return None
    value = ev.attributes.get(key)
    if value is None:
        return None
    return {"value": value, "evidence_id": ev.evidence_id, "source_ref": ev.source_ref}


def declared_vs_extracted(store: EvidenceStore) -> dict[str, Any]:
    """Return comparison rows (amount, date, zone, severity) plus image attachment status."""
    by_id = {ev.evidence_id: ev for ev in store.evidences}
    images = [ev for ev in store.evidences if ev.source_type == "image"]
    audios = [ev for ev in store.evidences if ev.source_type == "audio"]
    conflicts: dict[frozenset[str], str] = {}
    for item in store.fraud.scorecard:
        conflicts[frozenset(item.sources)] = item.evidence_id

    def status(declared: dict | None, extracted: list[dict]) -> tuple[str, str | None]:
        if not declared or not extracted:
            return "missing", None
        ids = {declared["evidence_id"], *(side["evidence_id"] for side in extracted)}
        for sources, fraud_id in conflicts.items():
            if declared["evidence_id"] in sources and sources & (ids - {declared["evidence_id"]}):
                return "conflict", fraud_id
        return "consistent", None

    rows = []
    amount_declared = _side(by_id.get("ev-form-estimated-amount"), "declared_amount_eur")
    amount_extracted = [s for s in [_side(by_id.get("ev-pdf-estimate-amount"), "amount_eur")] if s]
    rows.append({"field": "amount", "label": "Montant (EUR)", "declared": amount_declared,
                 "extracted": amount_extracted, **dict(zip(("status", "conflict_ref"),
                                                           status(amount_declared, amount_extracted)))})

    date_declared = _side(by_id.get("ev-form-incident-date"), "incident_date")
    date_extracted = [s for s in [_side(by_id.get("ev-pdf-estimate-date"), "estimate_date")] if s]
    rows.append({"field": "date", "label": "Date (sinistre declare / devis)", "declared": date_declared,
                 "extracted": date_extracted, **dict(zip(("status", "conflict_ref"),
                                                         status(date_declared, date_extracted)))})

    zone_declared = _side(by_id.get("ev-form-incident-description"), "description")
    zone_extracted = [s for s in [_side(by_id.get("ev-pdf-estimate-zone"), "zone")] if s]
    zone_extracted += [s for s in (_side(ev, "zone") for ev in images) if s and s["value"] != "unknown"]
    zone_extracted += [s for s in (_side(ev, "reported_zone") for ev in audios) if s and s["value"] != "unknown"]
    zone_status, zone_ref = status(zone_declared, zone_extracted)
    parts_flags = [i.evidence_id for i in store.fraud.scorecard
                   if i.evidence_id.startswith("ev-fraud-parts") or i.evidence_id == "ev-fraud-audio-parts"]
    if parts_flags and zone_extracted:
        zone_status, zone_ref = "conflict", parts_flags[0]
    rows.append({"field": "zone", "label": "Zone / description", "declared": zone_declared,
                 "extracted": zone_extracted, "status": zone_status, "conflict_ref": zone_ref})

    if audios:
        audio_extracted = [s for s in (_side(ev, "transcript") for ev in audios) if s]
        audio_type_flag = next((i.evidence_id for i in store.fraud.scorecard
                                if i.evidence_id in {"ev-fraud-audio-type", "ev-fraud-audio-parts"}), None)
        rows.append({"field": "audio", "label": "Déclaration audio (transcription)",
                     "declared": _side(by_id.get("ev-form-incident-description"), "incident_type"),
                     "extracted": audio_extracted,
                     "status": "conflict" if audio_type_flag else ("missing" if not audio_extracted else "consistent"),
                     "conflict_ref": audio_type_flag})

    severity_extracted = [s for s in (_side(ev, "severity") for ev in images) if s]
    severity_flag = next((i.evidence_id for i in store.fraud.scorecard
                          if i.evidence_id == "ev-fraud-severity-cost"), None)
    # Severity is never declared by the policyholder: it is checked against the quote amount.
    rows.append({"field": "severity", "label": "Gravite visible (image) vs montant du devis",
                 "declared": None, "extracted": severity_extracted,
                 "status": "conflict" if severity_flag else ("missing" if not severity_extracted else "consistent"),
                 "conflict_ref": severity_flag})

    return {
        "rows": rows,
        "images": [{"evidence_id": ev.evidence_id, "file": ev.source_ref.split("#")[0],
                    "zone": ev.attributes.get("zone"), "severity": ev.attributes.get("severity"),
                    "confidence": ev.confidence} for ev in images],
        "image_missing": MISSING_IMAGE_EVIDENCE_ID in by_id,
        "image_missing_ref": MISSING_IMAGE_EVIDENCE_ID if MISSING_IMAGE_EVIDENCE_ID in by_id else None,
    }
