"""Cross-document consistency audit over the evidence store.

The auditor works exclusively on structured evidence: each check looks up entries by
identifier and compares typed attributes, so it can run on the store alone. Contradictions
are reported as critical findings and make the claim inconsistent; missing required
evidence is a warning — per the policy's evidence clause it requires human review rather
than a fraud conclusion.
"""

from __future__ import annotations

import datetime as dt
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.zones import zones_in_text
from vericlaim.contracts.evidence import ConsistencyStatus, EvidenceStore


class AuditSeverity(str, Enum):
    """How strongly a finding affects the claim."""

    WARNING = "warning"
    CRITICAL = "critical"


class AuditFinding(BaseModel):
    """One factual inconsistency or evidence gap."""

    model_config = ConfigDict(extra="forbid")

    code: str
    severity: AuditSeverity
    message: str
    evidence_ids: list[str] = Field(default_factory=list)


class AuditReport(BaseModel):
    """The complete audit of one evidence store."""

    model_config = ConfigDict(extra="forbid")

    findings: list[AuditFinding] = Field(default_factory=list)

    @property
    def status(self) -> ConsistencyStatus:
        if any(finding.severity is AuditSeverity.CRITICAL for finding in self.findings):
            return ConsistencyStatus.INCONSISTENT
        if self.findings:
            return ConsistencyStatus.AMBIGUOUS
        return ConsistencyStatus.CONSISTENT

    @property
    def codes(self) -> set[str]:
        return {finding.code for finding in self.findings}

    def issue_strings(self) -> list[str]:
        """Human-readable issues, as required by the store's consistency section."""
        return [finding.message for finding in self.findings]


def _attribute(store: EvidenceStore, evidence_id: str, name: str) -> object | None:
    entry = store.get(evidence_id)
    if entry is None:
        return None
    return entry.attributes.get(name)


def _as_date(value: object) -> dt.date | None:
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _as_datetime_date(value: object) -> dt.date | None:
    if isinstance(value, str):
        try:
            return dt.datetime.fromisoformat(value).date()
        except ValueError:
            return None
    return None


def audit_dates(store: EvidenceStore) -> list[AuditFinding]:
    """Chronology checks: estimate/declaration order and the policy window."""
    findings: list[AuditFinding] = []
    incident_id = "ev-form-incident-date"
    estimate_id = "ev-pdf-estimate-date"
    incident = _as_date(_attribute(store, incident_id, "incident_date"))
    estimate = _as_date(_attribute(store, estimate_id, "date"))
    declared = _as_datetime_date(
        _attribute(store, "ev-form-declared-at", "declared_at")
    )

    if incident and estimate and estimate < incident:
        findings.append(
            AuditFinding(
                code="estimate_before_incident",
                severity=AuditSeverity.CRITICAL,
                message=(
                    f"Le devis ({estimate.isoformat()}) precede la date du "
                    f"sinistre ({incident.isoformat()})."
                ),
                evidence_ids=[incident_id, estimate_id],
            )
        )

    if incident and declared and declared < incident:
        findings.append(
            AuditFinding(
                code="declaration_before_incident",
                severity=AuditSeverity.CRITICAL,
                message=(
                    f"La declaration ({declared.isoformat()}) precede la date "
                    f"du sinistre ({incident.isoformat()})."
                ),
                evidence_ids=[incident_id, "ev-form-declared-at"],
            )
        )

    effective_from = _as_date(
        _attribute(store, "ev-policy-effective-dates", "effective_from")
    )
    effective_to = _as_date(
        _attribute(store, "ev-policy-effective-dates", "effective_to")
    )
    if (
        incident
        and effective_from
        and effective_to
        and not effective_from <= incident <= effective_to
    ):
        findings.append(
            AuditFinding(
                code="incident_outside_policy_window",
                severity=AuditSeverity.CRITICAL,
                message=(
                    f"La date du sinistre ({incident.isoformat()}) sort de la "
                    f"periode de couverture ({effective_from.isoformat()} - "
                    f"{effective_to.isoformat()})."
                ),
                evidence_ids=[incident_id, "ev-policy-effective-dates"],
            )
        )
    return findings


_AMOUNT_MISMATCH_THRESHOLD = 0.30


def audit_amounts(store: EvidenceStore) -> list[AuditFinding]:
    """Declared amount vs repair estimate amount.

    A relative difference above 30 % is a material contradiction (policy clause C-04)
    and is reported as critical; smaller differences are normal negotiation noise.
    """
    findings: list[AuditFinding] = []
    claim_id = "ev-form-estimated-amount"
    estimate_id = "ev-pdf-estimate-amount"
    claim_amount = _attribute(store, claim_id, "amount_eur")
    estimate_amount = _attribute(store, estimate_id, "amount_eur")
    if not isinstance(claim_amount, (int, float)) or not isinstance(
        estimate_amount, (int, float)
    ):
        return findings
    largest = max(claim_amount, estimate_amount)
    if largest <= 0:
        return findings
    difference = abs(claim_amount - estimate_amount) / largest
    if difference > _AMOUNT_MISMATCH_THRESHOLD:
        findings.append(
            AuditFinding(
                code="amount_mismatch",
                severity=AuditSeverity.CRITICAL,
                message=(
                    f"Le montant declare ({claim_amount:.0f} EUR) differe du devis "
                    f"({estimate_amount:.0f} EUR) de {difference:.0%}."
                ),
                evidence_ids=[claim_id, estimate_id],
            )
        )
    return findings


def _image_zones(store: EvidenceStore) -> tuple[set[str], list[str]]:
    zones: set[str] = set()
    identifiers: list[str] = []
    for entry in store.evidences:
        if entry.source_type.value != "image":
            continue
        zone = entry.attributes.get("zone")
        if isinstance(zone, str) and zone and zone != "unknown":
            zones.add(zone)
            identifiers.append(entry.evidence_id)
    return zones, identifiers


def audit_zones(store: EvidenceStore) -> list[AuditFinding]:
    """Declared zones vs zones detected on the damage photos.

    A mismatch between the repair estimate and the images is a material contradiction;
    a mismatch with the free-text description is weaker and reported as a warning,
    because descriptions are often imprecise.
    """
    findings: list[AuditFinding] = []
    image_zones, image_ids = _image_zones(store)
    if not image_zones:
        return findings

    estimate_raw = _attribute(store, "ev-pdf-estimate-zone", "zone")
    estimate_zones = zones_in_text(str(estimate_raw)) if estimate_raw else set()
    if estimate_zones and not (estimate_zones & image_zones):
        findings.append(
            AuditFinding(
                code="zone_mismatch_estimate",
                severity=AuditSeverity.CRITICAL,
                message=(
                    "La zone du devis ("
                    + ", ".join(sorted(estimate_zones))
                    + ") ne correspond pas aux zones detectees sur les photos ("
                    + ", ".join(sorted(image_zones))
                    + ")."
                ),
                evidence_ids=["ev-pdf-estimate-zone", *image_ids],
            )
        )

    description_raw = _attribute(store, "ev-form-incident-description", "description")
    description_zones = zones_in_text(str(description_raw)) if description_raw else set()
    if description_zones and not (description_zones & image_zones):
        findings.append(
            AuditFinding(
                code="zone_mismatch_description",
                severity=AuditSeverity.WARNING,
                message=(
                    "La zone decrite dans la declaration ("
                    + ", ".join(sorted(description_zones))
                    + ") ne correspond pas aux zones detectees sur les photos ("
                    + ", ".join(sorted(image_zones))
                    + ")."
                ),
                evidence_ids=["ev-form-incident-description", *image_ids],
            )
        )
    return findings


def audit_required_evidence(store: EvidenceStore) -> list[AuditFinding]:
    """Evidence minimum for a collision claim: a repair estimate and a damage photo.

    Missing evidence is a warning, not an inconsistency: the policy's evidence clause
    requires human review, not a fraud conclusion. Other incident types (mechanical
    failure, theft, ...) are not covered by this rule.
    """
    findings: list[AuditFinding] = []
    incident_type = str(
        _attribute(store, "ev-form-incident-type", "incident_type") or ""
    ).lower()
    coverage = _attribute(store, "ev-policy-coverage", "coverage")
    coverage_list = [str(item) for item in coverage] if isinstance(coverage, list) else []
    is_collision = "collision" in incident_type or "collision_damage" in coverage_list

    has_estimate = any(
        entry.evidence_id.startswith("ev-pdf-estimate-")
        for entry in store.evidences
    )
    has_image = any(entry.source_type.value == "image" for entry in store.evidences)

    if is_collision and not has_estimate:
        findings.append(
            AuditFinding(
                code="missing_repair_estimate",
                severity=AuditSeverity.WARNING,
                message=(
                    "Aucun devis de reparation n'est fourni pour un sinistre de "
                    "type collision."
                ),
            )
        )
    if is_collision and not has_image:
        findings.append(
            AuditFinding(
                code="missing_damage_photo",
                severity=AuditSeverity.WARNING,
                message="Aucune photo de dommage n'est fournie pour ce sinistre.",
            )
        )
    return findings


def audit_audio(store: EvidenceStore) -> list[AuditFinding]:
    """Declared audio statement vs the form and the damage photos."""
    findings: list[AuditFinding] = []

    audio_date = _as_date(_attribute(store, "ev-audio-incident-date", "date"))
    incident = _as_date(
        _attribute(store, "ev-form-incident-date", "incident_date")
    )
    if audio_date and incident and audio_date != incident:
        findings.append(
            AuditFinding(
                code="audio_date_mismatch",
                severity=AuditSeverity.CRITICAL,
                message=(
                    f"La declaration audio mentionne le {audio_date.isoformat()} "
                    f"alors que le formulaire indique le {incident.isoformat()}."
                ),
                evidence_ids=[
                    "ev-audio-incident-date",
                    "ev-form-incident-date",
                ],
            )
        )

    audio_amount = _attribute(store, "ev-audio-amount", "amount_eur")
    form_amount = _attribute(
        store, "ev-form-estimated-amount", "amount_eur"
    )
    if isinstance(audio_amount, (int, float)) and isinstance(
        form_amount, (int, float)
    ):
        largest = max(audio_amount, form_amount)
        if largest > 0:
            ratio = abs(audio_amount - form_amount) / largest
            if ratio > 0.30:
                findings.append(
                    AuditFinding(
                        code="audio_amount_mismatch",
                        severity=AuditSeverity.CRITICAL,
                        message=(
                            f"Le montant audio ({audio_amount:.0f} EUR) differe "
                            f"du montant declare ({form_amount:.0f} EUR) de "
                            f"{ratio:.0%}."
                        ),
                        evidence_ids=[
                            "ev-audio-amount",
                            "ev-form-estimated-amount",
                        ],
                    )
                )

    audio_zones_raw = _attribute(store, "ev-audio-zone", "zones")
    audio_zones = (
        {str(zone) for zone in audio_zones_raw}
        if isinstance(audio_zones_raw, list)
        else set()
    )
    image_zones, image_ids = _image_zones(store)
    if audio_zones and image_zones and not (audio_zones & image_zones):
        findings.append(
            AuditFinding(
                code="audio_zone_mismatch",
                severity=AuditSeverity.WARNING,
                message=(
                    "La zone mentionnee dans la declaration audio ("
                    + ", ".join(sorted(audio_zones))
                    + ") ne correspond pas aux zones detectees ("
                    + ", ".join(sorted(image_zones))
                    + ")."
                ),
                evidence_ids=["ev-audio-zone", *image_ids],
            )
        )
    return findings


def audit_store(store: EvidenceStore) -> AuditReport:
    """Run every consistency check against an evidence store."""
    findings: list[AuditFinding] = []
    findings.extend(audit_dates(store))
    findings.extend(audit_amounts(store))
    findings.extend(audit_zones(store))
    findings.extend(audit_audio(store))
    findings.extend(audit_required_evidence(store))
    return AuditReport(findings=findings)


def apply_audit(store: EvidenceStore, report: AuditReport) -> EvidenceStore:
    """Return a copy of the store with its consistency section replaced."""
    updated = store.model_copy(deep=True)
    updated.consistency.status = report.status
    updated.consistency.issues = report.issue_strings()
    return updated
