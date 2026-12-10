"""Cross-modal consistency auditor (owner: AI). Deterministic.

Compares form x estimate x image x policy and emits coded issues. The fraud scorer and
the arbiter consume these issues; nothing here reads raw files.
"""
from __future__ import annotations

from datetime import date

from .schemas import Consistency, EvidenceStore, Issue

AMOUNT_TOLERANCE = 0.10  # 10 %
HARD_CODES = {"DATE_ORDER", "AMOUNT_MISMATCH", "PHOTO_REUSE"}  # soft: IMAGE_NO_DAMAGE, AMOUNT_VS_SEVERITY, DATE_YEAR_TYPO
# ASSUMPTION (to calibrate with insurer cost data): highest plausible repair cost per visible severity, in EUR.
SEVERITY_CAPS_EUR = {"minor": 2500.0, "moderate": 7000.0, "severe": 25000.0}
SEVERITY_ORDER = ["minor", "moderate", "severe"]
MIN_SEVERITY_CONF = 0.6
YEAR_TYPO_DAYS = (335, 395)  # estimate dated ~1 year before the incident: probably a typo, not fraud


def severity_evidence(store: EvidenceStore):
    """(severity, evidence_id) of the most severe trustworthy image evidence, or None."""
    best = None
    for e in store.evidences:
        sv = e.attributes.get("severity")
        if e.source_type == "image" and not e.attributes.get("error") and sv in SEVERITY_ORDER and e.confidence >= MIN_SEVERITY_CONF:
            if best is None or SEVERITY_ORDER.index(sv) > SEVERITY_ORDER.index(best[0]):
                best = (sv, e.evidence_id)
    return best


def audit(store: EvidenceStore) -> Consistency:
    issues: list[Issue] = []
    inc = store.attr("ev-form-incident-date", "incident_date")
    declared = store.attr("ev-form-declared-amount", "amount_eur")
    est_amount = store.attr("ev-pdf-estimate-amount", "amount_eur")
    est_date = store.attr("ev-pdf-estimate-date", "estimate_date")

    if inc and est_date and date.fromisoformat(est_date) < date.fromisoformat(inc):
        gap = (date.fromisoformat(inc) - date.fromisoformat(est_date)).days
        if YEAR_TYPO_DAYS[0] <= gap <= YEAR_TYPO_DAYS[1]:
            issues.append(Issue(code="DATE_YEAR_TYPO",
                                message=f"Le devis ({est_date}) est date environ un an avant le sinistre ({inc}) : "
                                        "faute de frappe probable sur l'annee, a confirmer.",
                                evidence_ids=["ev-pdf-estimate-date", "ev-form-incident-date"]))
        else:
            issues.append(Issue(code="DATE_ORDER",
                                message=f"Le devis ({est_date}) est date avant le sinistre declare ({inc}).",
                                evidence_ids=["ev-pdf-estimate-date", "ev-form-incident-date"]))
    if declared and est_amount and abs(est_amount - declared) / declared > AMOUNT_TOLERANCE:
        issues.append(Issue(code="AMOUNT_MISMATCH",
                            message=f"Montant declare ({declared:g} EUR) different du devis ({est_amount:g} EUR).",
                            evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"]))

    imgs = [e for e in store.evidences if e.source_type == "image" and not e.attributes.get("error")]
    if imgs and all(e.attributes.get("severity") == "none" for e in imgs) \
            and store.attr("ev-form-incident-type", "incident_type") == "collision":
        issues.append(Issue(code="IMAGE_NO_DAMAGE",
                            message="Collision declaree mais aucune image ne montre de dommage.",
                            evidence_ids=[e.evidence_id for e in imgs]))

    for e in store.evidences:
        if e.source_type == "image" and e.attributes.get("reused_in"):
            issues.append(Issue(code="PHOTO_REUSE",
                                message=f"La photo {e.source_ref} est deja jointe au(x) dossier(s) {', '.join(e.attributes['reused_in'])}.",
                                evidence_ids=[e.evidence_id]))
    sev = severity_evidence(store)
    amount = est_amount or declared
    if sev and amount and amount > SEVERITY_CAPS_EUR[sev[0]]:
        issues.append(Issue(code="AMOUNT_VS_SEVERITY",
                            message=f"Montant de {amount:g} EUR superieur au plafond plausible ({SEVERITY_CAPS_EUR[sev[0]]:g} EUR) "
                                    f"pour un dommage de gravite '{sev[0]}' visible sur la photo.",
                            evidence_ids=[sev[1], "ev-pdf-estimate-amount" if est_amount else "ev-form-declared-amount"]))

    start, end = store.attr("ev-policy-period", "effective_from"), store.attr("ev-policy-period", "effective_to")
    if inc and start and end and not (date.fromisoformat(start) <= date.fromisoformat(inc) <= date.fromisoformat(end)):
        issues.append(Issue(code="OUT_OF_PERIOD",
                            message=f"Le sinistre ({inc}) est hors de la periode de la police ({start} -> {end}).",
                            evidence_ids=["ev-form-incident-date", "ev-policy-period"]))

    for e in store.evidences:
        if e.attributes.get("missing"):
            issues.append(Issue(code="MISSING_DOCUMENT", message=e.claim, evidence_ids=[e.evidence_id]))
        elif e.attributes.get("error"):
            issues.append(Issue(code="EXTRACTION_PROBLEM", message=e.claim, evidence_ids=[e.evidence_id]))

    if any(i.code in HARD_CODES for i in issues):
        status = "inconsistent"
    elif issues:
        status = "ambiguous"
    else:
        status = "consistent"
    return Consistency(status=status, issues=[i.message for i in issues], details=issues)
