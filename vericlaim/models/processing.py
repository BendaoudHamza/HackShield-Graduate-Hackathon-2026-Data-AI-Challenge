"""Processing result: what the orchestrator returns for one claim (Task 04).

The EvidenceStore stays the only input of the later analysis steps; this
record wraps it with how it was produced: intake status, step log, missing
information, warnings and errors.

Processing status answers "did the pipeline work?", not "is the claim
complete?". A claim with missing documents can be ``completed``: its gaps are
listed in ``missing_information``.

With analysis enabled (Task 09), the record also says whether the claim was
decided: ``decision_status`` plus the in-memory ``decision`` or
``rejected_decision`` (written to ``decision.json`` / ``decision.rejected.json``).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.models.decision import Decision, ErrorState, RejectedDecision
from vericlaim.models.evidence import EvidenceStore
from vericlaim.models.intake import AttachmentKind, AttachmentStatus, IntakeResult, IntakeStatus


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProcessingStatus(StrEnum):
    COMPLETED = "completed"  # every step ran; the store is valid (the claim itself may have gaps)
    PARTIAL = "partial"  # the store is valid, but at least one extraction step failed
    INVALID_INPUT = "invalid_input"  # intake rejected the claim; nothing was extracted
    STORE_INVALID = "store_invalid"  # the assembled store broke the contract; it is not passed on
    FAILED = "failed"  # an unexpected error stopped the pipeline (e.g. the intake service crashed)


class DecisionStatus(StrEnum):
    NOT_RUN = "not_run"  # analysis disabled, no valid store, or an assessment step failed
    DECIDED = "decided"  # a decision passed the citation validator
    CITATION_INVALID = "citation_invalid"  # the decision was rejected by the citation validator
    REFUSED = "refused"  # the adjudicator refused the store (precedence rule 1, unreadable block)


class StepStatus(StrEnum):
    OK = "ok"
    FAILED = "failed"
    SKIPPED = "skipped"


class StepRecord(_Strict):
    name: str
    status: StepStatus
    duration_ms: float = Field(ge=0)
    message: str | None = None  # why a step failed or was skipped, or a short outcome note


class ProcessingIssue(_Strict):
    """One warning or error, with where it came from."""

    source: str  # "intake", a step name, or "evidence"
    code: str
    message: str = Field(min_length=1)
    location: str | None = None  # field path, attachment path...
    evidence_id: str | None = None


class MissingInformation(_Strict):
    """A required item the claim does not (usably) provide. Reported, never turned into evidence."""

    item: str  # a RequiredItem value, or "repair_estimate.<field>" for an unreadable required field
    reason: str
    evidence_ids: list[str] = Field(default_factory=list)  # evidences that document the gap, if any


class AttachmentSummary(_Strict):
    path: str
    kind: AttachmentKind | None
    status: AttachmentStatus


class ProcessingResult(_Strict):
    claim_id: str | None
    source_ref: str
    intake_status: IntakeStatus | None  # None when intake itself could not run
    processing_status: ProcessingStatus
    analysis_complete: bool = False  # False: fraud and consistency not run, the store's blocks are provisional
    decision_status: DecisionStatus = DecisionStatus.NOT_RUN
    evidence_store: EvidenceStore | None = None  # only a validated store; None when invalid or not built
    evidence_count: int = Field(default=0, ge=0)  # evidences collected, even if the store was rejected
    attachments: list[AttachmentSummary] = Field(default_factory=list)
    missing_information: list[MissingInformation] = Field(default_factory=list)
    warnings: list[ProcessingIssue] = Field(default_factory=list)
    errors: list[ProcessingIssue] = Field(default_factory=list)
    error_states: list[ErrorState] = Field(default_factory=list)  # ARCHITECTURE.md error states observed
    steps: list[StepRecord] = Field(default_factory=list)
    rejected_store: dict[str, Any] | None = None  # the invalid store, kept for diagnosis only
    # In-memory only: the intake outcome, for later steps (e.g. the image agent reads its attachments).
    intake: IntakeResult | None = Field(default=None, exclude=True, repr=False)
    # In-memory only: persisted as decision.json / decision.rejected.json, not inside result.json.
    decision: Decision | None = Field(default=None, exclude=True, repr=False)
    rejected_decision: RejectedDecision | None = Field(default=None, exclude=True, repr=False)

    @model_validator(mode="after")
    def _coherent(self) -> ProcessingResult:
        has_store = self.evidence_store is not None
        if self.processing_status in (ProcessingStatus.COMPLETED, ProcessingStatus.PARTIAL) and not has_store:
            raise ValueError(f"processing_status '{self.processing_status}' requires a validated evidence_store")
        if self.processing_status not in (ProcessingStatus.COMPLETED, ProcessingStatus.PARTIAL) and has_store:
            raise ValueError(f"processing_status '{self.processing_status}' must not carry an evidence_store")
        if has_store and self.evidence_store.claim_id != self.claim_id:
            raise ValueError("evidence_store.claim_id must match claim_id")
        if self.processing_status != ProcessingStatus.COMPLETED and not self.errors:
            raise ValueError(f"processing_status '{self.processing_status}' requires at least one error")
        return self

    @property
    def ok(self) -> bool:
        """True when a validated store is available for the next steps."""
        return self.evidence_store is not None

    def step(self, name: str) -> StepRecord | None:
        return next((s for s in self.steps if s.name == name), None)

    def to_json_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude={"evidence_store", "intake"})
        data["evidence_store"] = self.evidence_store.to_json_dict() if self.evidence_store else None
        return data
