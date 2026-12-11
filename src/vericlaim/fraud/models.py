"""Strict immutable Pydantic v2 contracts for business-level fraud assessment (Milestone 3).

Keeps ``vericlaim.schemas.evidence.FraudAssessment`` completely untouched while providing
a rich, auditable ``ClaimFraudAssessment`` contract and an explicit compatibility mapper.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.coverage.models import EvidenceId
from vericlaim.policy.models import ClauseId
from vericlaim.schemas.evidence import (
    FraudAssessment as LegacyStoreFraudAssessment,
    NonEmptyStr,
    UnitScore,
)

FraudAssessmentLevel = Literal["basic", "full"]
FraudRiskBand = Literal["low", "medium", "high", "unknown"]
FraudSignalSeverity = Literal["info", "medium", "high"]
FraudSignalKind = Literal[
    "material_contradiction",
    "non_material_inconsistency",
    "temporal_anomaly",
    "duplicate_artifact",
    "form_inconsistency",
    "document_manipulation",
    "declared_amount_alert",
    "other",
]
FraudCheckStatus = Literal[
    "completed_clear",
    "signal_raised",
    "unavailable_optional",
    "blocked_missing_evidence",
    "not_applicable",
]

FraudSignalId = Annotated[str, Field(pattern=r"^fs-[a-z0-9-]+$")]


def _assert_unique(values: tuple[str, ...], *, label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate entries are not allowed in {label}: {values!r}")


class FraudSignal(BaseModel):
    """Single explainable fraud indicator grounded in deterministic rules and sources.

    A fraud signal is an indicator warranting review, never proof of fraud.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    signal_id: FraudSignalId
    rule_id: NonEmptyStr
    kind: FraudSignalKind
    severity: FraudSignalSeverity
    description: NonEmptyStr
    clause_ids: tuple[ClauseId, ...] = ()
    evidence_ids: tuple[EvidenceId, ...] = ()
    source_refs: tuple[NonEmptyStr, ...] = ()

    @model_validator(mode="after")
    def _validate_signal_provenance(self) -> "FraudSignal":
        _assert_unique(self.clause_ids, label="signal.clause_ids")
        _assert_unique(self.evidence_ids, label="signal.evidence_ids")
        _assert_unique(self.source_refs, label="signal.source_refs")
        if self.kind == "material_contradiction" and not self.evidence_ids:
            raise ValueError(
                f"Material contradiction signal {self.signal_id!r} must cite at least one evidence_id."
            )
        if self.severity == "high" and not self.evidence_ids and not self.source_refs:
            raise ValueError(
                f"High-severity fraud signal {self.signal_id!r} must include evidence_ids or source_refs."
            )
        return self


class FraudCheckRecord(BaseModel):
    """Observable execution record of one deterministic fraud check."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    check_id: NonEmptyStr
    status: FraudCheckStatus
    mandatory: bool
    detail: NonEmptyStr
    evidence_ids: tuple[EvidenceId, ...] = ()

    @model_validator(mode="after")
    def _validate_check_ids(self) -> "FraudCheckRecord":
        _assert_unique(self.evidence_ids, label="check.evidence_ids")
        return self


class ClaimFraudAssessment(BaseModel):
    """Business-level fraud risk assessment separated from coverage and official EvidenceStore schema."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    level: FraudAssessmentLevel
    risk: FraudRiskBand
    score: UnitScore | None = None
    signals: tuple[FraudSignal, ...] = ()
    checks: tuple[FraudCheckRecord, ...] = ()
    applicable_clause_ids: tuple[ClauseId, ...] = ()
    supporting_evidence_ids: tuple[EvidenceId, ...] = ()
    source_refs: tuple[NonEmptyStr, ...] = ()
    limitations: tuple[NonEmptyStr, ...] = ()
    unknown_reasons: tuple[NonEmptyStr, ...] = ()
    investigation_recommended: bool
    escalation_required: bool
    explanation: NonEmptyStr

    @model_validator(mode="after")
    def _validate_assessment_invariants(self) -> "ClaimFraudAssessment":
        _assert_unique(self.applicable_clause_ids, label="applicable_clause_ids")
        _assert_unique(self.supporting_evidence_ids, label="supporting_evidence_ids")
        _assert_unique(self.source_refs, label="source_refs")
        signal_ids = tuple(sig.signal_id for sig in self.signals)
        _assert_unique(signal_ids, label="signals.signal_id")

        has_high = any(sig.severity == "high" for sig in self.signals)
        has_medium = any(sig.severity == "medium" for sig in self.signals)

        if self.risk == "high":
            if not has_high:
                raise ValueError("risk='high' requires at least one high-severity FraudSignal.")
            if not self.escalation_required or not self.investigation_recommended:
                raise ValueError(
                    "risk='high' requires escalation_required=True and investigation_recommended=True."
                )
        elif self.risk == "medium":
            if not has_medium:
                raise ValueError("risk='medium' requires at least one medium-severity FraudSignal.")
            if has_high:
                raise ValueError("risk='medium' is inconsistent with a high-severity FraudSignal.")
        elif self.risk == "low":
            if has_high or has_medium:
                raise ValueError(
                    "risk='low' cannot be combined with medium or high severity FraudSignals."
                )
        elif self.risk == "unknown":
            if not self.unknown_reasons:
                raise ValueError("risk='unknown' requires at least one explicit unknown_reason.")

        return self

    def to_store_fraud_assessment(self) -> LegacyStoreFraudAssessment:
        """Explicit compatibility projection to official ``schemas.evidence.FraudAssessment``.

        Does not fabricate a calibrated ML score: uses ``self.score`` when explicitly computed
        or neutral ``0.0`` otherwise, and projects human-readable signal/status strings.
        Never use the projected legacy object as the source of truth for routing.
        """
        projected_signals = [sig.description for sig in self.signals]
        if not projected_signals and self.risk == "unknown":
            projected_signals = [
                f"Fraud risk unknown (not assessed as low): {'; '.join(self.unknown_reasons)}"
            ]
        return LegacyStoreFraudAssessment(
            score=self.score if self.score is not None else 0.0,
            signals=projected_signals,
        )
