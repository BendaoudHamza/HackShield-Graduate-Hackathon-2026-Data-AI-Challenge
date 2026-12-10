"""Fraud aggregator and consistency auditor: deterministic signals computed from evidence only.

A signal is a reason for a fraud review (clause C-04), never proof of fraud.
"""
from __future__ import annotations

import re

from vericlaim.models import Consistency, Evidence, Fraud

AMOUNT_GAP = 0.3     # relative gap between declared amount and estimate that counts as material
SIGNAL_WEIGHT = 0.6  # each independent signal; score = 1 - 0.95 * prod(1 - w)
MIN_IMAGE_CONF = 0.5  # image zones below this confidence are not used to accuse anyone


def _by_attr(evs: list[Evidence], key: str) -> list[Evidence]:
    return [e for e in evs if key in e.attributes]


def _one(evs: list[Evidence], ev_id: str) -> Evidence | None:
    return next((e for e in evs if e.evidence_id == ev_id), None)


def _bodywork_only(zone: str) -> bool:
    """Recognize simple French/English body panels. Keep mixed or unknown jobs in scope."""
    parts = {"aile", "portiere", "portière", "pare", "chocs", "porte", "fender", "door", "bumper"}
    modifiers = {"avant", "arriere", "arrière", "gauche", "droite", "droit", "et",
                 "front", "rear", "left", "right", "and"}
    words = set(re.findall(r"[^\W\d_]+", zone.casefold()))
    return bool(words & parts) and words <= parts | modifiers


def _document(evidence: Evidence) -> str:
    # One estimate creates separate findings for the date, amount and zone.
    return (evidence.source_ref or "").split("#", 1)[0]


def assess(evs: list[Evidence], errors: list[str] | None = None) -> Fraud:
    notes = []
    incident = _one(evs, "ev-form-incident-type")
    if incident and incident.attributes["incident_type"] == "mechanical_failure":
        unrelated = {_document(e) for e in evs if e.source_type == "pdf" and _document(e)
                     and _bodywork_only(e.attributes.get("zone_text", ""))}
        for name in sorted(unrelated):
            notes.append(f"{name} covers bodywork only. Its findings were excluded from mechanical risk scoring.")
        # Filter only the comparison set. The complete evidence remains available for audit.
        evs = [e for e in evs if e.source_type != "pdf" or _document(e) not in unrelated]

    signals: list[tuple[str, list[str]]] = []
    inc, period = _one(evs, "ev-form-incident-date"), _one(evs, "ev-policy-period")
    declared = _one(evs, "ev-form-declared-amount")
    day = inc.attributes["incident_date"] if inc else None

    if day and period and not period.attributes["effective_from"] <= day <= period.attributes["effective_to"]:
        signals.append((f"Incident date {day} is outside the policy period "
                        f"{period.attributes['effective_from']} to {period.attributes['effective_to']}.",
                        [inc.evidence_id, period.evidence_id]))
    for e in _by_attr(evs, "estimate_date"):
        if day and e.attributes["estimate_date"] < day:
            signals.append((f"Repair estimate is dated {e.attributes['estimate_date']}, before the incident ({day}).",
                            [e.evidence_id, inc.evidence_id]))
    for e in (x for x in _by_attr(evs, "amount_eur") if x.source_type == "pdf"):
        want = declared.attributes["amount_eur"] if declared else 0
        if want and abs(e.attributes["amount_eur"] - want) / want > AMOUNT_GAP:
            signals.append((f"Repair estimate ({e.attributes['amount_eur']:g} EUR) differs from the declared amount "
                            f"({want} EUR) by more than {AMOUNT_GAP:.0%}.", [e.evidence_id, declared.evidence_id]))

    zones = [e for e in _by_attr(evs, "damaged_area") if e.attributes["damaged_area"] != "unknown"
             and (e.source_type != "image" or e.confidence >= MIN_IMAGE_CONF)]
    if len({e.attributes["damaged_area"] for e in zones}) > 1:
        detail = ", ".join(f"{e.source_type}: {e.attributes['damaged_area']}" for e in zones)
        signals.append((f"Damaged zone differs between sources ({detail}).", [e.evidence_id for e in zones]))

    # A positive contradiction can still be investigated when another document is missing.
    if not signals and _missing_evidence(evs, errors or []):
        return Fraud(score=0, assessed=False, notes=notes)

    keep = 0.95
    for _ in signals:
        keep *= 1 - SIGNAL_WEIGHT
    ids = list(dict.fromkeys(i for _, s in signals for i in s))
    return Fraud(score=round(1 - keep, 2), signals=[t for t, _ in signals], evidence_ids=ids, notes=notes)


def missing_items(evs: list[Evidence]) -> list[str]:
    """Share the same missing items between the internal audit and the claimant letter."""
    missing = []
    inc_type = _one(evs, "ev-form-incident-type")
    desc = _one(evs, "ev-form-description")
    if desc is None or not desc.attributes["description"]:
        missing.append("description")
    if inc_type is not None and inc_type.attributes["incident_type"] == "collision":
        if not any(e.source_type == "pdf" and "amount_eur" in e.attributes for e in evs):
            missing.append("estimate")
        if not any(e.source_type == "image" for e in evs):
            missing.append("image")
    return missing


def _kind(path: str) -> str | None:
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return {"svg": "image", "png": "image", "jpg": "image", "jpeg": "image", "txt": "estimate", "pdf": "estimate"}.get(suffix)


def _readable(error: str) -> tuple[str, str | None]:
    """'low_quality: bad.png: detail' -> ('The photo bad.png could not be read (low_quality: detail).', 'image')."""
    code, _, rest = error.partition(": ")
    name, _, detail = rest.partition(": ")
    kind = _kind(name)
    if kind is None:
        return error.rstrip(".") + ".", None
    what = "photo" if kind == "image" else "repair estimate"
    return f"The {what} {name} could not be read ({code}: {detail.rstrip('.')}).", kind


def _missing_evidence(evs: list[Evidence], errors: list[str]) -> list[str]:
    messages = {
        "description": "The incident description is empty.",
        "estimate": "No repair estimate was provided.",
        "image": "No damage image was provided.",
    }
    readable = [_readable(e) for e in errors]
    failed = {kind for _, kind in readable}  # a provided-but-unreadable file is not "not provided"
    return [*(text for text, _ in readable), *(messages[i] for i in missing_items(evs) if i not in failed)]


def audit(evs: list[Evidence], fraud: Fraud, errors: list[str]) -> Consistency:
    """inconsistent = contradictions; ambiguous = missing evidence or failed agents; else consistent."""
    if fraud.signals:
        return Consistency(status="inconsistent", issues=fraud.signals)
    issues = _missing_evidence(evs, errors)
    return Consistency(status="ambiguous" if issues else "consistent", issues=issues)
