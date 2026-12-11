"""Consistency auditor: cross-checks modalities (form vs document vs image) and records issues.

It also decides document relevance: a document unrelated to the declared loss (e.g. a body-work quote for an
engine failure) produces a ``relevance`` issue and is excluded from fraud signals and from the payable amount
(docs/DECISIONS.md D-09). Issues are facts, not accusations; scoring happens in the fraud aggregator.
"""

from __future__ import annotations

from datetime import date

from vericlaim.models import ConsistencyIssue, ConsistencyReport, Evidence, EvidenceStore, StageResult
from vericlaim.policy_logic import (
    damage_images,
    document_prefixes,
    photo_evidence,
    relevant_quotes,
    weak_damage_images,
)
from vericlaim.specialists.base import AGENT_VERSION
from vericlaim.textnorm import BODYWORK_ZONES, SEVERITY_RANK, zones_conflict

AGENT = f"consistency_auditor@{AGENT_VERSION}"
AMOUNT_MINOR_RATIO = 1.10
AMOUNT_MATERIAL_RATIO = 1.50
LATE_REPORT_DAYS = 30
PHOTO_DATE_TOLERANCE_DAYS = 1  # camera clocks and time zones: ignore a one-day gap
QUOTE_MAX_LAG_DAYS = 90  # a repair quote dated this long after the incident contradicts the declared date
NON_STATUS_KINDS = {"injection", "relevance"}  # recorded, but do not make a file ambiguous by themselves


def _d(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _relevance_evidence(store: EvidenceStore, prefix: str, incident_type: str) -> Evidence:
    doc = store.get(f"{prefix}-document")
    zone = store.get(f"{prefix}-zone")
    zones = set(zone.attributes.get("zones", [])) if zone else set()
    kind = doc.attributes.get("document_kind") if doc else "unknown_document"
    if kind not in ("repair_quote", "invoice"):
        relevant, reason = False, f"document kind '{kind}' is not a repair cost document"
    elif incident_type == "mechanical_failure" and zones and not ({"engine"} & zones):
        relevant, reason = False, (f"the document concerns body work ({', '.join(sorted(zones))}) while the declared "
                                   "loss is a mechanical failure")
    elif incident_type in ("collision", "glass", "vandalism") and zones and not (zones & BODYWORK_ZONES):
        relevant, reason = False, "the document concerns mechanical parts while the declared loss is body damage"
    else:
        relevant, reason = True, ("the document concerns the declared type of loss" if zones else
                                  "no repair zone stated; assumed related to the declared loss")
    based_on = [i for i in (f"{prefix}-document", f"{prefix}-zone", "ev-form-incident-type") if store.get(i)]
    return Evidence(
        evidence_id=f"ev-audit-relevance-{prefix.removeprefix('ev-')}", source_type="pdf",
        source_ref=f"{doc.source_ref.split('#')[0] if doc else prefix}#relevance",
        claim=f"{'Relevant' if relevant else 'Unrelated'} document: {reason}.",
        confidence=0.9 if zones else 0.7, produced_by=AGENT, method="rule",
        attributes={"prefix": prefix, "relevant": relevant, "reason": reason, "based_on": based_on})


def run_auditor(store: EvidenceStore) -> tuple[list[Evidence], ConsistencyReport, StageResult]:
    type_ev = store.get("ev-form-incident-type")
    incident_type = str(type_ev.attributes.get("incident_type")) if type_ev else "unknown"
    derived = [_relevance_evidence(store, p, incident_type) for p in document_prefixes(store)]
    view = store.model_copy(update={"evidences": store.evidences + derived})

    issues: list[ConsistencyIssue] = []

    def add(kind, materiality, description, ids, code=None):
        """``code`` names the check in the issue id (iss-NN-<code>); the fraud aggregator maps codes to signals."""
        ids = [i for i in ids if view.get(i)]
        if ids:
            issues.append(ConsistencyIssue(issue_id=f"iss-{len(issues) + 1:02d}-{code or kind}", kind=kind,
                                           materiality=materiality, description=description, evidence_ids=ids))

    for rel in derived:
        if not rel.attributes["relevant"]:
            add("relevance", "minor", f"Unrelated document ignored for amounts and fraud signals: "
                f"{rel.attributes['reason']}.", [rel.evidence_id, *rel.attributes["based_on"]])

    inc_date = _d(view.get("ev-form-incident-date").attributes["incident_date"]) \
        if view.get("ev-form-incident-date") else None
    desc = view.get("ev-form-description")
    est = view.get("ev-form-estimated-amount")
    images = damage_images(view)

    for p in relevant_quotes(view):
        qd, qa, qz = view.get(f"{p}-date"), view.get(f"{p}-amount"), view.get(f"{p}-zone")
        if qd and inc_date and (doc_date := _d(qd.attributes.get("document_date"))) and doc_date < inc_date:
            add("temporal", "material", f"The repair quote is dated {doc_date}, {(inc_date - doc_date).days} day(s) "
                f"before the declared incident ({inc_date}).", [qd.evidence_id, "ev-form-incident-date"],
                "quote-before-incident")
        elif qd and inc_date and (doc_date := _d(qd.attributes.get("document_date"))) \
                and (doc_date - inc_date).days > QUOTE_MAX_LAG_DAYS:
            add("temporal", "material", f"The repair quote is dated {doc_date}, {(doc_date - inc_date).days} days "
                f"after the declared incident ({inc_date}); the declared date is not supported by the document.",
                [qd.evidence_id, "ev-form-incident-date"], "quote-long-after-incident")
        if qa and est and qa.attributes.get("amount_eur"):
            ratio = float(est.attributes["amount_eur"]) / float(qa.attributes["amount_eur"])
            if ratio > AMOUNT_MINOR_RATIO:
                mat = "material" if ratio > AMOUNT_MATERIAL_RATIO else "minor"
                add("amount", mat, f"The claimed amount ({est.attributes['amount_eur']:g} EUR) is {ratio:.1f}x the "
                    f"repair quote ({qa.attributes['amount_eur']:g} EUR).", [est.evidence_id, qa.evidence_id])
        if qz:
            qzones = set(qz.attributes.get("zones", []))
            for img in images:
                izones = set(img.attributes.get("zones", []))
                if zones_conflict(qzones, izones):
                    add("zone", "material", f"The quote's repair zone ({qz.attributes.get('zone_text')}) does not "
                        f"match the damage zone in {img.source_ref.split('#')[0]} ({', '.join(sorted(izones))}).",
                        [qz.evidence_id, img.evidence_id])
            if desc and zones_conflict(qzones, set(desc.attributes.get("zones", []))):
                add("zone", "minor", "The quote's repair zone differs from the zone in the claimant's description.",
                    [qz.evidence_id, desc.evidence_id])

    if desc:
        dzones, dsev = set(desc.attributes.get("zones", [])), desc.attributes.get("severity")
        for img in images:
            if zones_conflict(dzones, set(img.attributes.get("zones", []))):
                add("zone", "minor", f"The damage zone in {img.source_ref.split('#')[0]} differs from the description.",
                    [img.evidence_id, desc.evidence_id])
            isev = img.attributes.get("severity")
            if dsev == "major" and isev in SEVERITY_RANK and SEVERITY_RANK[isev] < SEVERITY_RANK["major"]:
                add("severity", "minor", f"The description reports major damage but {img.source_ref.split('#')[0]} "
                    f"shows {isev} damage.", [desc.evidence_id, img.evidence_id])
        if not desc.attributes.get("has_description"):
            add("missing", "minor", "The claim has no incident description.", [desc.evidence_id])

    for img in view.by_source("image"):  # EXIF capture date of raster photos (D-20); SVGs have none
        cd = _d(img.attributes.get("capture_date"))
        if cd and inc_date and (inc_date - cd).days > PHOTO_DATE_TOLERANCE_DAYS:
            add("temporal", "material", f"{img.source_ref.split('#')[0]} was taken on {cd} (EXIF), "
                f"{(inc_date - cd).days} days before the declared incident ({inc_date}).",
                [img.evidence_id, "ev-form-incident-date"], "photo-before-incident")

    declared = view.get("ev-form-declared-at")
    if declared and inc_date and (dd := _d(declared.attributes.get("declared_at"))):
        if (dd - inc_date).days > LATE_REPORT_DAYS:
            add("temporal", "minor", f"The claim was declared {(dd - inc_date).days} days after the incident.",
                [declared.evidence_id, "ev-form-incident-date"], "late-reporting")

    if not relevant_quotes(view):
        add("missing", "minor", "No readable repair quote related to the declared loss was provided.",
            ["ev-form-attachments"])
    if not images:
        add("missing", "minor", "No photo with strong damage evidence was provided (the detector found only "
            "scratches, which is weak evidence)." if weak_damage_images(view) else
            "No photo showing the declared damage was provided.",
            [e.evidence_id for e in photo_evidence(view)] or ["ev-form-attachments"])

    for e in view.evidences:
        if e.evidence_id.endswith("-injection"):
            add("injection", "minor", "A document contains instructions addressed to an automated system; they "
                "were ignored.", [e.evidence_id])
        if e.attributes.get("readable") is False or e.attributes.get("quality_ok") is False:
            add("quality", "minor", f"Unusable attachment: {e.claim}", [e.evidence_id])

    status = ("inconsistent" if any(i.materiality == "material" for i in issues) else
              "ambiguous" if any(i.kind not in NON_STATUS_KINDS for i in issues) else "consistent")
    report = ConsistencyReport(status=status, issues=[i.description for i in issues], issue_details=issues)
    stage = StageResult(stage="consistency_auditor", status="ok", message=f"{status}, {len(issues)} issue(s)")
    return derived, report, stage
