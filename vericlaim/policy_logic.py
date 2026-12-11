"""Pure functions over an EvidenceStore (no I/O). Shared by the auditor, the fraud aggregator and the arbiter.

Everything here reads evidence attributes only, so the blind arbiter can use it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from vericlaim.models import ConsistencyIssue, Evidence, EvidenceStore
from vericlaim.textnorm import REQUIRED_COVERAGE


def clause_for(store: EvidenceStore, need: str) -> Evidence | None:
    """The contract evidence retrieved for a given need ('coverage', 'exclusion', ...)."""
    for e in store.by_source("contract"):
        if need in e.attributes.get("needs", []):
            return e
    return None


def _d(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


@dataclass
class CoverageStatus:
    status: str  # in_scope | outside_period | excluded | not_in_coverage | unknown
    detail: str
    evidence_ids: list[str] = field(default_factory=list)
    clause: Evidence | None = None


def coverage_status(store: EvidenceStore) -> CoverageStatus:
    if store.get("ev-policy-not-found") or not store.get("ev-policy-period"):
        return CoverageStatus("unknown", "policy record unavailable", ["ev-policy-not-found"]
                              if store.get("ev-policy-not-found") else [])
    inc_date, period = store.get("ev-form-incident-date"), store.get("ev-policy-period")
    d = _d(inc_date.attributes.get("incident_date")) if inc_date else None
    start, end = _d(period.attributes.get("effective_from")), _d(period.attributes.get("effective_to"))
    if d and start and end and not (start <= d <= end):
        return CoverageStatus("outside_period", f"incident date {d} is outside the policy period {start}..{end}",
                              ["ev-form-incident-date", "ev-policy-period"], clause_for(store, "coverage"))

    type_ev = store.get("ev-form-incident-type")
    incident_type = str(type_ev.attributes.get("incident_type")) if type_ev else "unknown"
    excl = clause_for(store, "exclusion")
    if excl and excl.attributes.get("exclusion_applies"):
        return CoverageStatus("excluded", f"'{incident_type}' falls under the exclusion: "
                              f"{excl.attributes.get('excluded_subject')}", ["ev-form-incident-type"], excl)

    cov = store.get("ev-policy-coverage")
    if incident_type not in REQUIRED_COVERAGE:
        return CoverageStatus("unknown", f"incident type '{incident_type}' is not mapped to a coverage",
                              ["ev-form-incident-type"])
    needed = REQUIRED_COVERAGE[incident_type]
    if needed is None or (cov and needed not in cov.attributes.get("coverage", [])):
        return CoverageStatus("not_in_coverage", f"the policy does not include the coverage required for "
                              f"'{incident_type}' ({needed or 'none available'})",
                              ["ev-form-incident-type", "ev-policy-coverage"], clause_for(store, "coverage"))
    return CoverageStatus("in_scope", f"'{incident_type}' is within the policy coverage ({needed}) and period",
                          ["ev-form-incident-date", "ev-policy-period", "ev-form-incident-type", "ev-policy-coverage"],
                          clause_for(store, "coverage"))


# --- documents and images ----------------------------------------------------------------------------------

def document_prefixes(store: EvidenceStore) -> list[str]:
    """Evidence id prefixes of readable documents, e.g. ['ev-quote', 'ev-quote2']."""
    return sorted({e.evidence_id.rsplit("-document", 1)[0] for e in store.by_source("pdf")
                   if e.evidence_id.endswith("-document")})


def relevance(store: EvidenceStore, prefix: str) -> Evidence | None:
    return store.get(f"ev-audit-relevance-{prefix.removeprefix('ev-')}")


def relevant_quotes(store: EvidenceStore) -> list[str]:
    """Prefixes of readable repair quotes / invoices judged relevant to the declared loss by the auditor."""
    out = []
    for p in document_prefixes(store):
        doc = store.get(f"{p}-document")
        rel = relevance(store, p)
        if doc and doc.attributes.get("document_kind") in ("repair_quote", "invoice") and rel \
                and rel.attributes.get("relevant"):
            out.append(p)
    return out


def date_conflicts(store: EvidenceStore) -> list[ConsistencyIssue]:
    """Material contradictions between the declared incident date and a dated document or photo (D-16)."""
    return [i for i in store.consistency.issue_details if i.kind == "temporal" and i.materiality == "material"
            and "ev-form-incident-date" in i.evidence_ids]


def quote_amounts(store: EvidenceStore) -> list[Evidence]:
    """Amount evidence of the relevant quotes. A quote whose amount could not be read is no support (R4)."""
    return [e for p in relevant_quotes(store) if (e := store.get(f"{p}-amount")) is not None]


def annotation_images(store: EvidenceStore, ids) -> list[Evidence]:
    """Image evidence among ``ids`` that comes from SVG text annotations, not computer vision (D-17)."""
    evs = [store.get(i) for i in ids]
    return [e for e in evs if e and e.source_type == "image" and e.attributes.get("source") == "annotation"]


ANNOTATION_NOTE_EN = ("Note: image findings come from the text annotations embedded in the SVG illustration(s) "
                      "({refs}), not from computer vision.")
ANNOTATION_NOTE_FR = ("Remarque : les constats sur les images proviennent des annotations textuelles des "
                      "illustrations SVG ({refs}), et non d'une analyse par vision par ordinateur.")


def photo_evidence(store: EvidenceStore) -> list[Evidence]:
    """Image evidence about what a photo shows or why it could not be read; the pHash evidence (photo reuse only)
    is left out: it says nothing about damage support."""
    return [e for e in store.by_source("image") if "phash" not in e.attributes]


def damage_images(store: EvidenceStore) -> list[Evidence]:
    """Photos that count as the photo modality of D-14. Vision photos with scratch-only detections
    (``support == "weak"``) show damage but do not count."""
    return [e for e in store.by_source("image") if e.attributes.get("damage_visible") is True
            and e.attributes.get("support") != "weak"]


def weak_damage_images(store: EvidenceStore) -> list[Evidence]:
    """Vision photos whose only detections above threshold are weak classes (scratch)."""
    return [e for e in store.by_source("image") if e.attributes.get("damage_visible") is True
            and e.attributes.get("support") == "weak"]
