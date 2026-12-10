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
