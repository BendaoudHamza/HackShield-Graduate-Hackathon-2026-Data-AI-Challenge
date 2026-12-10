"""Cross-check the usable facts in an EvidenceStore."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from typing import Any
from unicodedata import normalize

from vericlaim.models.decision import ConsistencyIssue, ConsistencyResult, IssueSeverity
from vericlaim.models.evidence import ConsistencyStatus, Evidence, EvidenceStatus, EvidenceStore, SourceType

_ESTIMATE_SUFFIX = r"(-d\d+)?(-v\d+)?"
_ESTIMATE_AMOUNT = re.compile(r"ev-pdf-estimate-amount" + _ESTIMATE_SUFFIX)
_ESTIMATE_DATE = re.compile(r"ev-pdf-estimate-date" + _ESTIMATE_SUFFIX)
_ESTIMATE_ZONES = re.compile(r"ev-pdf-estimate-zones" + _ESTIMATE_SUFFIX)
_USABLE = (EvidenceStatus.OK, EvidenceStatus.LOW_QUALITY)

_FRONT = {"front", "avant", "frontal"}
_REAR = {"rear", "back", "arriere"}
_LEFT = {"left", "gauche"}
_RIGHT = {"right", "droite", "droit"}
_PANELS = {
    "aile": "fender", "fender": "fender", "wing": "fender",
    "door": "door", "portiere": "door", "porte": "door",
    "bumper": "bumper", "parechocs": "bumper",
    "capot": "hood", "hood": "hood", "bonnet": "hood",
    "coffre": "trunk", "trunk": "trunk", "boot": "trunk",
    "toit": "roof", "roof": "roof",
}
_EXTERIOR = _PANELS.keys() | {"side", "lateral", "laterale", "flanc"}


def _usable(evidence: Evidence | None) -> bool:
    return evidence is not None and evidence.status in _USABLE


def _attribute(evidence: Evidence | None, key: str) -> Any:
    if evidence is not None and _usable(evidence):
        return (evidence.attributes or {}).get(key)
    return None


def _date_value(evidence: Evidence | None, key: str) -> date | None:
    value = _attribute(evidence, key)
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _calendar_date(evidence: Evidence | None, key: str) -> date | None:
    """The calendar date of an ISO date or datetime attribute (``declared_at`` is a datetime)."""
    value = _attribute(evidence, key)
    try:
        return datetime.fromisoformat(value).date() if isinstance(value, str) else None
    except ValueError:
        return None


def _number_value(evidence: Evidence | None, key: str) -> int | float | None:
    value = _attribute(evidence, key)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, int) or isfinite(value):
            return value
    return None


def _issue(severity: IssueSeverity, description: str, *evidences: Evidence) -> ConsistencyIssue:
    return ConsistencyIssue(severity=severity, description=description,
                            evidence_ids=[e.evidence_id for e in evidences])


def _amount_issue(declared: int | float, estimate: int | float) -> tuple[IssueSeverity, str] | None:
    ratio = declared / estimate if estimate else None
    if (estimate <= 0 < declared) or (ratio is not None and (ratio > 1.5 or ratio < 0.67)):
        severity = IssueSeverity.MATERIAL
    elif ratio is not None and (1.15 < ratio <= 1.5 or 0.67 <= ratio < 0.87):
        severity = IssueSeverity.MINOR
    else:
        return None
    ratio_text = f"{ratio:.2f}" if ratio is not None else "undefined for a zero estimate"
    return severity, f"Declared amount {declared:g} EUR and estimate {estimate:g} EUR differ (ratio {ratio_text})."


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _words(text: str) -> set[str]:
    folded = normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode("ascii")
    words = set(re.findall(r"[a-z]+", re.sub(r"\bpare[ -]chocs?\b", "parechocs", folded)))
    return words | {word[:-1] for word in words if word.endswith("s") and word[:-1] in _EXTERIOR}


@dataclass(frozen=True)
class _Zone:
    end: str | None = None
    side: str | None = None
    parts: frozenset[str] = frozenset()

    @property
    def known(self) -> bool:
        return bool(self.end or self.side or self.parts)

    def opposes(self, other: _Zone) -> bool:
        return bool((self.end and other.end and self.end != other.end)
                    or (self.side and other.side and self.side != other.side))

    def covers(self, target: _Zone) -> bool:
        if self.opposes(target) or (self.parts and target.parts and self.parts.isdisjoint(target.parts)):
            return False
        # Visibility of a front or rear view alone does not establish the condition of a side door.
        if target.side and "door" in target.parts and self.side is None and not self.parts:
            return False
        return bool((self.end and self.end == target.end) or (self.side and self.side == target.side)
                    or self.parts & target.parts)


def _zone(text: str) -> _Zone:
    words = _words(text)
    front, rear = bool(words & _FRONT), bool(words & _REAR)
    left, right = bool(words & _LEFT), bool(words & _RIGHT)
    end = {(True, False): "front", (False, True): "rear"}.get((front, rear))
    side = {(True, False): "left", (False, True): "right"}.get((left, right))
    return _Zone(end, side, frozenset(_PANELS[word] for word in words & _PANELS.keys()))


def _zones(texts: list[str]) -> list[_Zone]:
    return [zone for text in texts for part in re.split(r"[,;/]|\b(?:and|et)\b", text, flags=re.IGNORECASE)
            if (zone := _zone(part)).known]


@dataclass(frozen=True)
class _Image:
    evidence: Evidence
    damaged: bool
    zones: list[_Zone]


def _image(evidence: Evidence) -> _Image | None:
    image_id = re.fullmatch(r"ev-image-(.+)-(damage|clear)", evidence.evidence_id)
    damaged = _attribute(evidence, "damaged")
    if not isinstance(damaged, bool):
        if image_id is None:
            return None
        damaged = image_id[2] == "damage"
    views = _zones(_texts(_attribute(evidence, "view")))
    view = views[0] if views else _zone(image_id[1]) if image_id else _Zone()
    details = _zones(_texts(_attribute(evidence, "zone")) + _texts(_attribute(evidence, "zones")))
    zones = [_Zone(zone.end or view.end, zone.side or view.side, zone.parts or view.parts) for zone in details]
    if not zones and view.known:
        zones = [view]
    return _Image(evidence, damaged, zones) if zones else None


def _image_issues(
    target: Evidence, zones: list[_Zone], images: list[_Image], *, estimate: bool,
) -> list[ConsistencyIssue]:
    if not zones:
        return []
    issues = []
    corroborated = False
    opposite_damage = []
    unrelated_clear = []
    for image in images:
        covers = any(view.covers(zone) for view in image.zones for zone in zones)
        if image.damaged:
            corroborated |= covers
            if estimate and all(view.opposes(zone) for view in image.zones for zone in zones):
                opposite_damage.append(image.evidence)
        elif covers:
            issues.append(_issue(IssueSeverity.MATERIAL,
                                 "The image shows no damage in the stated impact or repair zone.",
                                 target, image.evidence))
        else:
            unrelated_clear.append(image.evidence)

    if not corroborated:
        issues.extend(_issue(IssueSeverity.MATERIAL, "The visible damage is on the opposite side of the vehicle "
                             "from the estimated repair zone.", target, image) for image in opposite_damage)
        if not issues and unrelated_clear:
            issues.append(_issue(IssueSeverity.MINOR,
                                 "Inadequate visual corroboration — the image view does not cover the stated zone.",
                                 target, unrelated_clear[0]))
    return issues


def audit_consistency(store: EvidenceStore) -> ConsistencyResult:
    """Audit chronology, amounts, zones, deductible, and evidence quality."""
    issues: list[ConsistencyIssue] = []
    incident = store.get("ev-form-incident-date")
    incident_date = _date_value(incident, "incident_date")
    declared = store.get("ev-form-declared-amount")
    declared_amount = _number_value(declared, "amount_eur")
    incident_type = store.get("ev-form-incident-type")
    amount_facts: list[tuple[Evidence, int | float]] = []
    date_facts: list[tuple[Evidence, date]] = []
    repair_zones: list[tuple[Evidence, list[str]]] = []
    images: list[_Image] = []

    declared_at = store.get("ev-form-declared-at")
    declared_date = _calendar_date(declared_at, "declared_at")
    if incident is not None and incident_date is not None and declared_date is not None and (
            declared_date < incident_date):
        issues.append(_issue(IssueSeverity.MATERIAL, f"Declaration date {declared_date} precedes "
                             f"incident date {incident_date}.", incident, declared_at))

    for evidence in store.evidences:
        evidence_id = evidence.evidence_id
        status = evidence.status
        if status in (EvidenceStatus.EXTRACTION_FAILED, EvidenceStatus.LOW_QUALITY) or (
            status == EvidenceStatus.MISSING and evidence_id.startswith("ev-form-missing-")
        ):
            issues.append(_issue(IssueSeverity.MINOR, f"Evidence is {status.value.replace('_', ' ')}.", evidence))
        if not _usable(evidence):
            continue
        if _ESTIMATE_DATE.fullmatch(evidence_id):
            estimate_date = _date_value(evidence, "estimate_date")
            if estimate_date is not None:
                date_facts.append((evidence, estimate_date))
                if incident is not None and incident_date is not None and estimate_date < incident_date:
                    issues.append(_issue(IssueSeverity.MATERIAL, f"Estimate date {estimate_date} precedes "
                                         f"incident date {incident_date}.", incident, evidence))
        elif _ESTIMATE_AMOUNT.fullmatch(evidence_id):
            estimate_amount = _number_value(evidence, "amount_eur")
            if estimate_amount is not None:
                amount_facts.append((evidence, estimate_amount))
                if declared is not None and declared_amount is not None:
                    if discrepancy := _amount_issue(declared_amount, estimate_amount):
                        issues.append(_issue(*discrepancy, declared, evidence))
        elif _ESTIMATE_ZONES.fullmatch(evidence_id):
            zone_texts = _texts(_attribute(evidence, "zones")) or _texts(_attribute(evidence, "zones_text"))
            repair_zones.append((evidence, zone_texts))
            if (incident_type is not None and _attribute(incident_type, "incident_type") == "mechanical_failure"
                    and any(_words(text) & _EXTERIOR for text in zone_texts)):
                issues.append(_issue(IssueSeverity.MATERIAL, "The estimate names exterior body panels for a "
                                     "declared mechanical failure.", incident_type, evidence))
        elif evidence.source_type == SourceType.IMAGE and (image := _image(evidence)) is not None:
            images.append(image)

    for field, facts in (("amounts", amount_facts), ("dates", date_facts)):
        values = sorted({value for _, value in facts})
        if len(values) > 1:
            issues.append(_issue(IssueSeverity.MATERIAL, f"Conflicting estimate {field}: "
                                 f"{', '.join(str(value) for value in values)}.", *(e for e, _ in facts)))

    stated = store.get("ev-form-policy-deductible")
    registry = store.get("ev-policy-deductible")
    stated_deductible = _number_value(stated, "deductible_eur")
    registry_deductible = _number_value(registry, "deductible_eur")
    if (stated is not None and registry is not None and stated_deductible is not None
            and registry_deductible is not None and stated_deductible != registry_deductible):
        issues.append(_issue(IssueSeverity.MINOR, f"Claimant-stated deductible {stated_deductible:g} EUR differs "
                             f"from the registry deductible {registry_deductible:g} EUR.", stated, registry))

    description = store.get("ev-form-description")
    if description is not None:
        issues.extend(_image_issues(description, _zones(_texts(_attribute(description, "description"))), images,
                                    estimate=False))
    for estimate, texts in repair_zones:
        issues.extend(_image_issues(estimate, _zones(texts), images, estimate=True))

    status = ConsistencyStatus.CONSISTENT
    if any(issue.severity == IssueSeverity.MATERIAL for issue in issues):
        status = ConsistencyStatus.INCONSISTENT
    elif issues:
        status = ConsistencyStatus.AMBIGUOUS
    return ConsistencyResult(status=status, issues=issues)


def apply_consistency(store: EvidenceStore, result: ConsistencyResult) -> EvidenceStore:
    """Return a validated copy with the completed consistency assessment."""
    return EvidenceStore.model_validate({**store.model_dump(), "consistency": result.to_store()})
