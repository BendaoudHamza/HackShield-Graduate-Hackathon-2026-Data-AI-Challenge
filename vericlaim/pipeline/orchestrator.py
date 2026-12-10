"""Orchestrator: intake -> extraction agents -> one validated EvidenceStore per claim (Task 04).

Deterministic, offline Python: no LLM, no network. The orchestrator only
coordinates existing components through their public interfaces:

* intake: ``vericlaim.intake.intake_claim`` (Task 02);
* extraction: ``form_policy.run`` and ``document.run`` (Task 03; the document
  agent handles PDF text and the scanned-PDF OCR fallback itself);
* image analysis: no agent yet. The step is recorded as skipped, and an
  image extractor can be plugged in later with the same ``Extractor`` shape;
* contract analysis (Task 05, opt-in): ``contract_analyzer`` runs coverage
  rules and clause retrieval on the validated store and appends the
  ``ev-contract-c-0x`` evidences. Off by default, so the default pipeline is
  unchanged; enable it with ``ContractAnalyzer.default()`` or ``--contract``.

Every component can be replaced (dependency injection) so tests can simulate
failures that the synthetic data never produces. One failing extractor never
discards the evidence of the others; failures are recorded, never hidden.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from vericlaim.agents import document, form_policy
from vericlaim.agents.common import slug
from vericlaim.agents.estimate import LABEL_TEXT, REQUIRED_FIELDS
from vericlaim.config import DATA_DIR, Settings, get_settings
from vericlaim.contract.analysis import ContractAnalyzer
from vericlaim.intake import ClaimFileError, intake_claim, load_claim_file, load_policies, required_items
from vericlaim.intake.loader import display_path
from vericlaim.models.claim import Policy
from vericlaim.models.decision import ErrorState
from vericlaim.models.evidence import Evidence, EvidenceStatus
from vericlaim.models.intake import (
    AttachmentKind,
    AttachmentStatus,
    IntakeIssue,
    IntakeResult,
    IntakeStatus,
    IssueCode,
    RequiredItem,
)
from vericlaim.models.processing import (
    AttachmentSummary,
    MissingInformation,
    ProcessingIssue,
    ProcessingResult,
    ProcessingStatus,
    StepRecord,
    StepStatus,
)
from vericlaim.pipeline.store import assemble_store_dict, check_model, check_schema

log = logging.getLogger("vericlaim.pipeline")

STEP_LOADING = "claim_loading"
STEP_INTAKE = "intake"
STEP_FORM_POLICY = "form_policy_extraction"
STEP_DOCUMENT = "document_extraction"
STEP_IMAGE = "image_analysis"
STEP_COLLECTION = "evidence_collection"
STEP_ASSEMBLY = "store_assembly"
STEP_MODEL = "model_validation"
STEP_SCHEMA = "schema_validation"
STEP_CONTRACT = "contract_analysis"

IMAGE_AGENT_SKIPPED = "skipped: image agent not implemented"

IntakeService = Callable[..., IntakeResult]  # same keyword interface as vericlaim.intake.intake_claim


@dataclass(frozen=True)
class Extractor:
    """One extraction step: a name for the log and ``run(intake) -> list[Evidence]``."""

    name: str
    run: Callable[[IntakeResult], list[Evidence]]


def default_extractors(settings: Settings) -> list[Extractor]:
    """The real Task 03 agents, in a fixed order (form/policy facts first, then documents)."""
    return [
        Extractor(STEP_FORM_POLICY, form_policy.run),
        Extractor(STEP_DOCUMENT, partial(document.run, settings=settings)),
    ]


class _Steps:
    """Runs steps, times them, logs them and records a ``StepRecord`` for each."""

    def __init__(self, claim_label: str, steps: list[StepRecord] | None = None):
        self.label = claim_label
        self.records: list[StepRecord] = list(steps or [])

    def record(self, name: str, status: StepStatus, duration_ms: float = 0.0, message: str | None = None) -> None:
        self.records.append(StepRecord(name=name, status=status, duration_ms=round(duration_ms, 3), message=message))
        level = logging.WARNING if status == StepStatus.FAILED else logging.INFO
        log.log(level, "[%s] %s: %s%s (%.1f ms)", self.label, name, status.value,
                f" - {message}" if message else "", duration_ms)

    def run(self, name: str, fn: Callable[[], Any]) -> tuple[bool, Any, float]:
        """Call ``fn``; returns (succeeded, value or exception, duration in ms). Never raises."""
        start = time.perf_counter()
        try:
            value = fn()
        except Exception as exc:  # a component failure is recorded, not propagated
            return False, exc, (time.perf_counter() - start) * 1000
        return True, value, (time.perf_counter() - start) * 1000

    def skip_all(self, names: Iterable[str], reason: str) -> None:
        for name in names:
            self.record(name, StepStatus.SKIPPED, message=reason)


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _issue(source: str, issue: IntakeIssue) -> ProcessingIssue:
    return ProcessingIssue(source=source, code=issue.code.value, message=issue.message, location=issue.location)


def _dedupe(states: Iterable[ErrorState]) -> list[ErrorState]:
    return list(dict.fromkeys(states))


class Orchestrator:
    """Coordinates intake and extraction and assembles one EvidenceStore per claim.

    All arguments are optional; the defaults are the real Task 02/03 components.

    * ``policies``: policy registry (loaded once, lazily, from the default file);
    * ``settings``: OCR and output settings (``get_settings()``);
    * ``intake``: intake service with ``intake_claim``'s keyword interface;
    * ``extractors``: extraction steps, run in order on every processable claim;
    * ``image_extractor``: the future image agent; ``None`` records the step as skipped;
    * ``contract_analyzer``: Task 05 contract analysis on the validated store; ``None`` = not run;
    * ``allowed_root``: attachments must stay inside this directory (intake rule).
    """

    def __init__(
        self,
        *,
        policies: Mapping[str, Policy] | None = None,
        settings: Settings | None = None,
        intake: IntakeService = intake_claim,
        extractors: Iterable[Extractor] | None = None,
        image_extractor: Extractor | None = None,
        contract_analyzer: ContractAnalyzer | None = None,
        allowed_root: str | Path = DATA_DIR,
    ):
        self.settings = settings or get_settings()
        self._policies = policies
        self.intake = intake
        self.extractors = list(extractors) if extractors is not None else default_extractors(self.settings)
        self.image_extractor = image_extractor
        self.contract_analyzer = contract_analyzer
        self.allowed_root = Path(allowed_root)

    @property
    def policies(self) -> Mapping[str, Policy]:
        """The policy registry. A broken registry is a setup error: ``PolicyFileError`` propagates."""
        if self._policies is None:
            self._policies = load_policies()
        return self._policies

    # --- Entry points -------------------------------------------------------------

    def process_file(self, path: str | Path) -> list[ProcessingResult]:
        """Process every claim of a claim file (one object or a list), each independently."""
        path = Path(path)
        policies = self.policies  # fail fast on a broken registry, before any claim
        start = time.perf_counter()
        try:
            raw_claims = load_claim_file(path)
        except ClaimFileError as exc:
            steps = _Steps(display_path(path))
            steps.record(STEP_LOADING, StepStatus.FAILED, (time.perf_counter() - start) * 1000, str(exc))
            intake = IntakeResult(claim_id=None, source_ref=display_path(path), status=IntakeStatus.INVALID_INPUT,
                                  errors=[IntakeIssue(code=IssueCode.MALFORMED_FILE, message=str(exc))])
            return [self._finish_invalid(intake, steps)]
        load_ms = (time.perf_counter() - start) * 1000

        results = []
        for raw_claim in raw_claims:
            label = self._label(raw_claim.data, raw_claim.source_ref)
            steps = _Steps(label)
            steps.record(STEP_LOADING, StepStatus.OK, load_ms, f"{len(raw_claims)} claim(s) read from {display_path(path)}")
            results.append(self._from_raw(raw_claim.data, raw_claim.base_dir, raw_claim.source_ref, steps, policies))
        return results

    def process_claim(
        self,
        claim: dict[str, Any] | IntakeResult,
        *,
        base_dir: str | Path | None = None,
        source_ref: str = "<memory>",
    ) -> ProcessingResult:
        """Process one claim: a raw claim dict (intake runs) or an existing ``IntakeResult``.

        ``base_dir`` is where relative attachment paths are resolved (default: ``allowed_root``).
        """
        if isinstance(claim, IntakeResult):
            steps = _Steps(claim.claim_id or claim.source_ref)
            steps.record(STEP_INTAKE, StepStatus.SKIPPED, message="IntakeResult supplied by the caller")
            return self._safely(claim.claim_id, claim.source_ref, steps, lambda: self.process_intake(claim, steps))
        steps = _Steps(self._label(claim, source_ref))
        return self._from_raw(claim, Path(base_dir) if base_dir else self.allowed_root, source_ref, steps,
                              self.policies)

    # --- Pipeline -------------------------------------------------------------------

    def _from_raw(self, raw: Any, base_dir: Path, source_ref: str, steps: _Steps,
                  policies: Mapping[str, Policy]) -> ProcessingResult:
        claim_id = self._raw_claim_id(raw)
        ok, value, ms = steps.run(STEP_INTAKE, lambda: self.intake(
            raw, policies=policies, base_dir=base_dir, allowed_root=self.allowed_root, source_ref=source_ref))
        if ok and not isinstance(value, IntakeResult):
            ok, value = False, TypeError(f"intake service returned {type(value).__name__}, expected IntakeResult")
        if not ok:
            steps.record(STEP_INTAKE, StepStatus.FAILED, ms, _describe(value))
            return self._failed(claim_id, source_ref, steps, STEP_INTAKE, value)
        steps.record(STEP_INTAKE, StepStatus.OK, ms, f"status {value.status.value}")
        return self._safely(value.claim_id, source_ref, steps, lambda: self.process_intake(value, steps))

    def process_intake(self, intake: IntakeResult, steps: _Steps | None = None) -> ProcessingResult:
        """Run extraction, assembly and validation on an intake outcome."""
        steps = steps or _Steps(intake.claim_id or intake.source_ref)
        if not intake.can_proceed:
            return self._finish_invalid(intake, steps)

        warnings = [_issue("intake", w) for w in intake.warnings]
        errors: list[ProcessingIssue] = []
        evidence_lists: list[list[Evidence]] = []
        failed_steps: dict[str, str] = {}

        for extractor in self._steps_to_run():
            if extractor is None:  # no image agent yet: record the step, invent nothing
                self._skip_images(intake, steps, warnings)
                continue
            ok, value, ms = steps.run(extractor.name, lambda ex=extractor: ex.run(intake))
            if ok and not (isinstance(value, list) and all(isinstance(e, Evidence) for e in value)):
                ok, value = False, TypeError(f"returned {type(value).__name__}, expected list[Evidence]")
            if not ok:
                steps.record(extractor.name, StepStatus.FAILED, ms, _describe(value))
                errors.append(ProcessingIssue(source=extractor.name, code="step_failed", message=_describe(value)))
                failed_steps[extractor.name] = _describe(value)
                continue
            steps.record(extractor.name, StepStatus.OK, ms, f"{len(value)} evidence(s)")
            evidence_lists.append(value)

        # Collection: concatenate in step order, keep every record as produced.
        start = time.perf_counter()
        evidences = [e for batch in evidence_lists for e in batch]
        warnings += self._evidence_warnings(evidences)
        if not evidences:
            warnings.append(ProcessingIssue(source=STEP_COLLECTION, code="no_evidence",
                                            message="no evidence was extracted for this claim"))
        steps.record(STEP_COLLECTION, StepStatus.OK, (time.perf_counter() - start) * 1000,
                     f"{len(evidences)} evidence(s) from {len(evidence_lists)} step(s)")

        missing = self._missing_information(intake, evidences, failed_steps)
        store, rejected, store_errors = self._assemble_and_validate(intake, evidences, steps)
        errors += store_errors
        if self.contract_analyzer is not None:
            if store is None:
                steps.record(STEP_CONTRACT, StepStatus.SKIPPED, message="no valid EvidenceStore to analyse")
            else:
                store, contract_issues, contract_failure = self._analyse_contract(store, steps)
                warnings += contract_issues
                if contract_failure:
                    errors.append(ProcessingIssue(source=STEP_CONTRACT, code="step_failed", message=contract_failure))
                    failed_steps[STEP_CONTRACT] = contract_failure

        if store is None:
            status = ProcessingStatus.STORE_INVALID
        elif failed_steps:
            status = ProcessingStatus.PARTIAL
        else:
            status = ProcessingStatus.COMPLETED
        error_states = list(intake.error_states)
        if set(failed_steps) - {STEP_CONTRACT} or any(e.status == EvidenceStatus.EXTRACTION_FAILED for e in evidences):
            error_states.append(ErrorState.EXTRACTION_FAILED)
        if any(e.status == EvidenceStatus.LOW_QUALITY for e in evidences):
            error_states.append(ErrorState.LOW_QUALITY)

        result = ProcessingResult(
            claim_id=intake.claim_id, source_ref=intake.source_ref, intake_status=intake.status,
            processing_status=status, analysis_complete=False, evidence_store=store,
            evidence_count=len(store.evidences) if store is not None else len(evidences), attachments=self._attachments(intake), missing_information=missing,
            warnings=warnings, errors=errors, error_states=_dedupe(error_states), steps=steps.records,
            rejected_store=rejected, intake=intake,
        )
        log.info("[%s] processing %s: %d evidence(s), %d missing item(s), %d warning(s), %d error(s)",
                 steps.label, status.value, len(evidences), len(missing), len(warnings), len(errors))
        return result

    def _steps_to_run(self) -> list[Extractor | None]:
        """Extraction steps in order; the image step comes last (``None`` while no image agent exists)."""
        return [*self.extractors, self.image_extractor]

    @staticmethod
    def _skip_images(intake: IntakeResult, steps: _Steps, warnings: list[ProcessingIssue]) -> None:
        images = intake.usable_attachments(AttachmentKind.IMAGE)
        steps.record(STEP_IMAGE, StepStatus.SKIPPED,
                     message=f"{IMAGE_AGENT_SKIPPED} ({len(images)} usable image attachment(s) not analysed)")
        if images:
            warnings.append(ProcessingIssue(
                source=STEP_IMAGE, code="image_analysis_skipped",
                message=f"{IMAGE_AGENT_SKIPPED}; not analysed: {', '.join(a.path for a in images)}"))

    def _assemble_and_validate(
        self, intake: IntakeResult, evidences: list[Evidence], steps: _Steps,
    ) -> tuple[Any, dict[str, Any] | None, list[ProcessingIssue]]:
        """Returns (validated store or None, rejected raw store or None, errors)."""
        errors: list[ProcessingIssue] = []
        ok, raw, ms = steps.run(STEP_ASSEMBLY, lambda: assemble_store_dict(intake.claim_id, evidences))
        if not ok:
            steps.record(STEP_ASSEMBLY, StepStatus.FAILED, ms, _describe(raw))
            errors.append(ProcessingIssue(source=STEP_ASSEMBLY, code="assembly_failed", message=_describe(raw)))
            steps.skip_all([STEP_MODEL, STEP_SCHEMA], "store could not be assembled")
            return None, None, errors
        if intake.claim is not None and intake.claim.claim_id != intake.claim_id:
            message = f"intake claim_id '{intake.claim_id}' differs from the claim's '{intake.claim.claim_id}'"
            errors.append(ProcessingIssue(source=STEP_ASSEMBLY, code="claim_id_mismatch", message=message))
            steps.record(STEP_ASSEMBLY, StepStatus.FAILED, ms, message)
        else:
            steps.record(STEP_ASSEMBLY, StepStatus.OK, ms, f"{len(evidences)} evidence(s), provisional fraud and "
                                                          "consistency blocks")

        # Both validations always run, so the report lists every problem at once.
        ok, model, ms = steps.run(STEP_MODEL, lambda: check_model(raw))
        model_errors = model.errors if ok else [_describe(model)]
        steps.record(STEP_MODEL, StepStatus.OK if ok and not model_errors else StepStatus.FAILED, ms,
                     "; ".join(model_errors) or None)
        errors += [ProcessingIssue(source=STEP_MODEL, code="model_validation", message=m) for m in model_errors]

        ok, schema_errs, ms = steps.run(STEP_SCHEMA, lambda: check_schema(raw))
        schema_errs = schema_errs if ok else [_describe(schema_errs)]
        steps.record(STEP_SCHEMA, StepStatus.OK if not schema_errs else StepStatus.FAILED, ms,
                     "; ".join(schema_errs) or None)
        errors += [ProcessingIssue(source=STEP_SCHEMA, code="schema_validation", message=m) for m in schema_errs]

        if errors:
            return None, raw, errors
        return model.store, None, errors

    # --- Reporting helpers -----------------------------------------------------------

    def _analyse_contract(self, store: Any, steps: _Steps) -> tuple[Any, list[ProcessingIssue], str | None]:
        """Returns (store to keep, warnings, failure message or None). A failure keeps the extraction store."""
        def run() -> Any:
            enriched, analysis = self.contract_analyzer.apply(store)
            problems = check_schema(enriched.to_json_dict())
            if problems:
                raise ValueError("enriched store breaks the official schema: " + "; ".join(problems))
            return enriched, analysis
        ok, value, ms = steps.run(STEP_CONTRACT, run)
        if not ok:
            steps.record(STEP_CONTRACT, StepStatus.FAILED, ms, _describe(value))
            return store, [], _describe(value)
        enriched, analysis = value
        clauses = ", ".join(analysis.coverage.applicable_clauses) or "none"
        steps.record(STEP_CONTRACT, StepStatus.OK, ms,
                     f"{len(analysis.evidences)} clause evidence(s) ({clauses}), retrieval {analysis.retrieval_mode}")
        issues = [ProcessingIssue(source=STEP_CONTRACT, code=w.split(":", 1)[0], message=w.split(":", 1)[-1].strip())
                  for w in analysis.warnings]
        return enriched, issues, None

    @staticmethod
    def _evidence_warnings(evidences: list[Evidence]) -> list[ProcessingIssue]:
        warnings = []
        for e in evidences:
            attributes = e.attributes or {}
            if e.status in (EvidenceStatus.EXTRACTION_FAILED, EvidenceStatus.LOW_QUALITY):
                warnings.append(ProcessingIssue(source="evidence", code=e.status.value, evidence_id=e.evidence_id,
                                                message=str(attributes.get("reason") or e.claim),
                                                location=e.source_ref))
            if attributes.get("ocr_warning"):
                warnings.append(ProcessingIssue(source="evidence", code="ocr_warning", evidence_id=e.evidence_id,
                                                message=str(attributes["ocr_warning"]), location=e.source_ref))
        return warnings

    @staticmethod
    def _missing_information(intake: IntakeResult, evidences: list[Evidence],
                             failed_steps: Mapping[str, str]) -> list[MissingInformation]:
        """Required items the claim does not usably provide. Never creates evidence."""
        by_id = {e.evidence_id: e for e in evidences}
        missing = []
        for item in intake.missing:
            unusable = [a.path for a in intake.attachments if a.status not in (AttachmentStatus.OK,)
                        and a.kind is not None and _kind_for(item) == a.kind]
            reason = "not provided" if not unusable else f"attachment(s) unusable: {', '.join(unusable)}"
            evidence_id = f"ev-form-missing-{slug(item.value)}"
            missing.append(MissingInformation(item=item.value, reason=reason,
                                              evidence_ids=[evidence_id] if evidence_id in by_id else []))

        if intake.claim is None or RequiredItem.REPAIR_ESTIMATE not in required_items(intake.claim) \
                or RequiredItem.REPAIR_ESTIMATE in intake.missing:
            return missing
        # Intake accepted a usable document as the estimate; check what the document agent made of it.
        documents = [e for e in evidences if re.fullmatch(r"ev-pdf-document(-d\d+)?", e.evidence_id)]
        estimates = [d for d in documents if d.status != EvidenceStatus.EXTRACTION_FAILED
                     and (d.attributes or {}).get("document_type") == "repair_estimate"]
        if not estimates:
            if STEP_DOCUMENT in failed_steps and not documents:
                reason = f"document extraction failed: {failed_steps[STEP_DOCUMENT]}"
            elif any((d.attributes or {}).get("document_type") == "unknown" for d in documents):
                reason = "the document(s) provided were not recognised as a repair estimate"
            elif documents:
                reasons = "; ".join(str((d.attributes or {}).get("reason", "unreadable")) for d in documents)
                reason = f"the estimate document(s) could not be read: {reasons}"
            else:
                reason = "no estimate evidence was extracted from the document(s) provided"
            missing.append(MissingInformation(item=RequiredItem.REPAIR_ESTIMATE.value, reason=reason,
                                              evidence_ids=[d.evidence_id for d in documents]))
            return missing
        for name in REQUIRED_FIELDS:
            pattern = re.compile(rf"ev-pdf-estimate-{name}(-d\d+)?(-v\d+)?")
            facts = [e for e in evidences if pattern.fullmatch(e.evidence_id)]
            if not any(f.status != EvidenceStatus.EXTRACTION_FAILED for f in facts):
                missing.append(MissingInformation(
                    item=f"{RequiredItem.REPAIR_ESTIMATE.value}.{name}",
                    reason=f"the estimate field '{LABEL_TEXT[name]}' could not be extracted",
                    evidence_ids=[f.evidence_id for f in facts]))
        return missing

    @staticmethod
    def _attachments(intake: IntakeResult) -> list[AttachmentSummary]:
        return [AttachmentSummary(path=a.path, kind=a.kind, status=a.status) for a in intake.attachments]

    # --- Terminal results ----------------------------------------------------------------

    def _finish_invalid(self, intake: IntakeResult, steps: _Steps) -> ProcessingResult:
        reason = f"intake status {intake.status.value}: extraction not run"
        names = [*(e.name for e in self.extractors), STEP_IMAGE, STEP_COLLECTION, STEP_ASSEMBLY, STEP_MODEL,
                 STEP_SCHEMA, *self._optional_steps()]
        steps.skip_all(names, reason)
        log.info("[%s] processing invalid_input: %d intake error(s)", steps.label, len(intake.errors))
        return ProcessingResult(
            claim_id=intake.claim_id, source_ref=intake.source_ref, intake_status=intake.status,
            processing_status=ProcessingStatus.INVALID_INPUT, attachments=self._attachments(intake),
            warnings=[_issue("intake", w) for w in intake.warnings],
            errors=[_issue("intake", e) for e in intake.errors], error_states=intake.error_states,
            steps=steps.records, intake=intake,
        )

    def _failed(self, claim_id: str | None, source_ref: str, steps: _Steps, source: str,
                exc: BaseException) -> ProcessingResult:
        done = {s.name for s in steps.records}
        names = [n for n in [*(e.name for e in self.extractors), STEP_IMAGE, STEP_COLLECTION, STEP_ASSEMBLY,
                             STEP_MODEL, STEP_SCHEMA, *self._optional_steps()] if n not in done]
        steps.skip_all(names, f"pipeline stopped after {source} failed")
        log.error("[%s] processing failed at %s: %s", steps.label, source, _describe(exc))
        return ProcessingResult(
            claim_id=claim_id, source_ref=source_ref, intake_status=None, processing_status=ProcessingStatus.FAILED,
            errors=[ProcessingIssue(source=source, code="step_failed", message=_describe(exc))],
            steps=steps.records,
        )

    def _optional_steps(self) -> list[str]:
        return [STEP_CONTRACT] if self.contract_analyzer is not None else []

    def _safely(self, claim_id: str | None, source_ref: str, steps: _Steps,
                fn: Callable[[], ProcessingResult]) -> ProcessingResult:
        """Last line of defence: an orchestrator bug fails this claim only, never the whole file."""
        try:
            return fn()
        except Exception as exc:
            return self._failed(claim_id, source_ref, steps, "orchestrator", exc)

    @staticmethod
    def _raw_claim_id(raw: Any) -> str | None:
        value = raw.get("claim_id") if isinstance(raw, dict) else None
        return value if isinstance(value, str) and value else None

    def _label(self, raw: Any, source_ref: str) -> str:
        return self._raw_claim_id(raw) or source_ref


def _kind_for(item: RequiredItem) -> AttachmentKind | None:
    return {RequiredItem.DAMAGE_PHOTO: AttachmentKind.IMAGE, RequiredItem.REPAIR_ESTIMATE: AttachmentKind.DOCUMENT}.get(item)


def process_file(path: str | Path, **orchestrator_options: Any) -> list[ProcessingResult]:
    """Convenience wrapper: ``Orchestrator(**options).process_file(path)``."""
    return Orchestrator(**orchestrator_options).process_file(path)


def process_claim(claim: dict[str, Any] | IntakeResult, *, base_dir: str | Path | None = None,
                  source_ref: str = "<memory>", **orchestrator_options: Any) -> ProcessingResult:
    """Convenience wrapper: ``Orchestrator(**options).process_claim(claim, ...)``."""
    return Orchestrator(**orchestrator_options).process_claim(claim, base_dir=base_dir, source_ref=source_ref)
