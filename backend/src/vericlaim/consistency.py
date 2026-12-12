"""The consistency auditor: facts that contradict each other across the sources of one claim (clause C-04: "material
contradictions between the declared date, the damage description, the repair estimate and available history").

It compares the declared incident date with the documents' dates, the insured vehicle's plates, the side of the car
the damage is on (story, drawings, documents), and the declared place with the accident report's. Any of these is a
contradiction: "inconsistent", a fraud review (rule 5).

"ambiguous" is a description its two readers read as opposite sides of the car (the side reader says rear, its words
say front): the text can be read two ways, so it is not compared with the other sources, and a person reads it
(rule 6) instead of a doubtful reading raising a fraud review.
"""

from __future__ import annotations

import re
import unicodedata

from vericlaim.evidence import Evidence
from vericlaim.models import Consistency

# The side of the car a text names, on two axes. Only opposite sides contradict each other: "front" and "rear", or
# "left" and "right". "Latéral" or a side not named never does. A text naming both sides of an axis says nothing on
# it. "rear-view mirror", "in front of" and "right away" do not name a side.
_SIDES = {
    "front_rear": {"front": r"(?<!in )\bfront\b|\bavant\b", "rear": r"\brear\b(?![- ]?view)|\barriere\b"},
    "left_right": {"left": r"\bleft\b|\bgauche\b",
                   "right": r"(?<!all )\bright\b(?! away| now| after| before)|\bdroite?\b"},
}
AXES = tuple(_SIDES)
# The side the customer's description gives, as the side reader read it (agents/side_reader.py), and the reader its
# record names when the model failed and the regex read it instead.
DESCRIPTION_SIDE = "ev-form-description-side"
REGEX_READER = "regex (the model failed)"
# Words of an address that do not tell the place apart.
_STREET_WORDS = {"rue", "avenue", "boulevard", "route", "chemin", "place", "quai", "allee", "impasse", "des", "les",
                 "sur", "pres", "near", "street", "road", "the"}


def _fold(value: str) -> str:
    """Lower case without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)).lower()


def sides(text: str | None) -> dict[str, str]:
    """The side of the car a text names on each axis: 'avant droit' -> {front_rear: front, left_right: right}."""
    folded = _fold(text or "")
    found = {}
    for axis, words in _SIDES.items():
        named = [side for side, pattern in words.items() if re.search(pattern, folded)]
        if len(named) == 1:
            found[axis] = named[0]
    return found


def unclear_description(evidences: list[Evidence]) -> Evidence | None:
    """The side reader's record when the model and the description's own words name opposite sides of the car."""
    for e in evidences:
        if e.evidence_id == DESCRIPTION_SIDE and e.attributes.get("reader") != REGEX_READER:
            read = {axis: e.attributes[axis] for axis in AXES if e.attributes.get(axis)}
            if opposite(read, sides(e.attributes.get("text"))):
                return e
    return None


def zone_sources(evidences: list[Evidence]) -> list[tuple[Evidence, str, dict[str, str]]]:
    """Each source that says where the damage is, what it says, and the sides that gives: the customer's
    description, the zone a drawing shows, and the zone a document repairs (its parts if no zone is given). The
    description's side is the side reader's when it ran, else the regex's; an unclear description gives none. The
    parts the parts model finds on a photo are not used yet: it sometimes names the wrong side of a damaged car.
    """
    read = any(e.evidence_id == DESCRIPTION_SIDE for e in evidences)
    unclear = unclear_description(evidences) is not None
    found = []
    for e in evidences:
        if e.evidence_id == DESCRIPTION_SIDE:
            side = {axis: e.attributes[axis] for axis in AXES if e.attributes.get(axis)}
            if side and not unclear:
                found.append((e, e.attributes.get("text"), side))
            continue
        if e.evidence_id == "ev-form-description":
            if read:
                continue
            said = e.attributes.get("text")
        elif e.source_type == "image" and e.attributes.get("zone"):
            said = e.attributes["zone"]
        elif e.source_type in ("pdf", "audio") and (e.attributes.get("zone") or e.attributes.get("parts")):
            said = e.attributes.get("zone") or ", ".join(e.attributes.get("parts") or [])
        else:
            continue
        if side := sides(said):
            found.append((e, said, side))
    return found


def opposite(a: dict[str, str], b: dict[str, str]) -> bool:
    """Do two sources name opposite sides of the car on one axis?"""
    return any(axis in b and a[axis] != b[axis] for axis in a)


def _place_words(value: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", _fold(value)) if len(w) >= 3 and w not in _STREET_WORDS}


def voice_issues(by_id: dict[str, Evidence]) -> list[tuple[str, list[str]]]:
    """What the voice statement says against the form: the date of the accident (only the day and the month:
    people seldom say the year) and the kind of incident. The damaged side is compared in zone_sources.
    """
    issues = []
    declared, spoken = by_id.get("ev-form-incident-date"), by_id.get("ev-audio-incident-date")
    said = spoken.attributes.get("month_day") if spoken else None
    if declared and said and said != declared.attributes["date"][5:]:
        issues.append((f"incident_date_mismatch: the voice statement gives {said} (month-day) as the date of the "
                       f"accident, the customer declared {declared.attributes['date']}",
                       [spoken.evidence_id, declared.evidence_id]))
    declared, spoken = by_id.get("ev-form-incident-type"), by_id.get("ev-audio-incident-type")
    if declared and spoken and spoken.attributes["incident_type"] != declared.attributes["type"]:
        issues.append((f"incident_type_mismatch: the voice statement describes {spoken.attributes['incident_type']}, "
                       f"the customer declared {declared.attributes['type']}",
                       [spoken.evidence_id, declared.evidence_id]))
    return issues


def audit_consistency(evidences: list[Evidence]) -> Consistency:
    """Compare the declared incident date with the dates the documents and the voice statement give, the declared
    incident type with the one the voice describes, the insured vehicle's plates, the side of the car each source
    (description, drawing, document, voice) puts the damage on, and the declared place with the accident report's.
    """
    by_id = {e.evidence_id: e for e in evidences}
    issues: list[tuple[str, list[str]]] = []

    declared = by_id.get("ev-form-incident-date")
    if declared:
        for e in evidences:
            stated = e.attributes.get("incident_date") if e.source_type == "pdf" else None
            if stated and stated != declared.attributes["date"]:
                issues.append((f"incident_date_mismatch: the {e.attributes.get('document_type', 'document')} gives "
                               f"{stated} as the date of the accident, the customer declared "
                               f"{declared.attributes['date']}", [e.evidence_id, declared.evidence_id]))
    issues += voice_issues(by_id)

    plates = {e.evidence_id: _plate(e.attributes["plate"]) for e in evidences
              if e.source_type == "pdf" and e.evidence_id.endswith("-vehicle") and e.attributes.get("plate")}
    if len(set(plates.values())) > 1:
        issues.append(("vehicle_plate_mismatch: the documents name different plates for the insured vehicle: "
                       + ", ".join(sorted(set(plates.values()))), list(plates)))

    zones = zone_sources(evidences)
    if any(opposite(a[2], b[2]) for i, a in enumerate(zones) for b in zones[i + 1:]):
        issues.append(("damage_zone_mismatch: the sources put the damage on opposite sides of the car: "
                       + "; ".join(f"{e.evidence_id} says '{said}'" for e, said, _ in zones),
                       [e.evidence_id for e, _, _ in zones]))

    place = by_id.get("ev-form-incident-location")
    declared_words = _place_words(place.attributes.get("location") or "") if place else set()
    for e in evidences:
        stated = e.attributes.get("location") if e.source_type == "pdf" else None
        if declared_words and stated and not declared_words & _place_words(stated):
            issues.append((f"location_mismatch: the {e.attributes.get('document_type', 'document')} places the "
                           f"accident at {stated}, the customer declared {place.attributes['location']}",
                           [e.evidence_id, place.evidence_id]))

    contradictions = bool(issues)
    if unclear := unclear_description(evidences):
        words = " ".join(sides(unclear.attributes.get("text")).values())
        model = " ".join(unclear.attributes[axis] for axis in AXES if unclear.attributes.get(axis))
        issues.append((f"description_unclear: the description's words put the damage on the {words} of the car, the "
                       f"side reader on the {model}: '{unclear.attributes.get('text')}'", [unclear.evidence_id]))
    status = "inconsistent" if contradictions else "ambiguous" if issues else "consistent"
    return Consistency(status=status, issues=[f"{text} ({', '.join(ids)})" for text, ids in issues],
                       evidence_ids=list(dict.fromkeys(i for _, ids in issues for i in ids)))


def _plate(value: str) -> str:
    return "".join(ch for ch in value.upper() if ch.isalnum())
