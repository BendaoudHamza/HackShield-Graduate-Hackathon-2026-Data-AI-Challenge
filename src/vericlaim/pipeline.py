"""Deterministic pipeline orchestration.

The coordinator is code: stages are fixed, specialists run concurrently, retries and
error states are explicit, and every outcome is serializable — including unreadable
claim folders. A pipeline instance holds the clause registry and policy book and can
process many claims.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.consistency import AuditReport, apply_audit, audit_store
from vericlaim.agents.audio_agent import process_audio
from vericlaim.agents.documents import process_estimate, process_scanned_estimate
from vericlaim.agents.form_agent import process_form
from vericlaim.agents.image_agent_photo import process_photo
from vericlaim.agents.image_agent_svg import process_vector_image
from vericlaim.config import Settings, load_settings
from vericlaim.contracts.claim import AttachmentKind, ClaimFolder
from vericlaim.contracts.decision import ClaimDecision, DecisionKind, Route
from vericlaim.contracts.evidence import EvidenceStore, FraudSummary
from vericlaim.contracts.errors import ClaimLoadError, ValidationIssue
from vericlaim.decision.arbiter import Arbiter
from vericlaim.decision.brief import build_brief
from vericlaim.decision.letter import draft_letter
from vericlaim.decision.router import finalize_decision
from vericlaim.fraud.aggregator import FraudAssessment, assess_fraud
from vericlaim.ingest.loader import load_claim_folder
from vericlaim.ingest.policy import PolicyBook
from vericlaim.ingest.validation import validate_folder
from vericlaim.llm import LLMClient, LLMError, LLMUnavailable
from vericlaim.persistence import RunStore, append_jsonl
from vericlaim.reasoning.citation_validator import CitationValidator
from vericlaim.reasoning.clauses import ClauseRegistry


def _milliseconds(started: float) -> float:
    return round((time.perf_counter() - started) * 1000.0, 2)


class PipelineResult(BaseModel):
    """Everything one pipeline run produced."""

    model_config = ConfigDict(extra="forbid")

    decision: ClaimDecision
    store: EvidenceStore | None = None
    audit: AuditReport | None = None
    fraud: FraudAssessment | None = None
    issues: list[ValidationIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    run_id: str | None = None


def _process_raster_image(
    attachment,
    taken: set[str],
    timeout_s: float,
    model_path: str | None,
    confidence: float,
):
    """Try a scanned estimate first; fall back to damage-photo assessment."""
    scan = process_scanned_estimate(attachment, taken)
    if scan.evidence or scan.issues:
        return scan
    return process_photo(
        attachment,
        taken,
        timeout_s=timeout_s,
        model_path=model_path,
        confidence=confidence,
    )


class Pipeline:
    """The deterministic coordinator for claim processing."""

    def __init__(
        self,
        registry: ClauseRegistry,
        policy_book: PolicyBook | None = None,
        settings: Settings | None = None,
        llm: LLMClient | None = None,
    ) -> None:
        self.registry = registry
        self.policy_book = policy_book
        self.settings = settings or load_settings()
        self.llm = llm or LLMClient(self.settings)

    def run_sync(self, source: Path | ClaimFolder) -> PipelineResult:
        """Synchronous entry point for scripts and tests."""
        return asyncio.run(self.run(source))

    async def run(self, source: Path | ClaimFolder) -> PipelineResult:
        """Process one claim folder (path or already-parsed folder)."""
        started = time.perf_counter()
        timings: dict[str, float] = {}

        stage = time.perf_counter()
        if isinstance(source, ClaimFolder):
            folder = self._attach_policy(source)
        else:
            try:
                folder = load_claim_folder(source, self.policy_book)
            except ClaimLoadError as exc:
                timings["load"] = _milliseconds(stage)
                timings["total"] = _milliseconds(started)
                return self._load_error(exc, source, timings)
        issues = validate_folder(folder)
        timings["load"] = _milliseconds(stage)

        stage = time.perf_counter()
        taken: set[str] = set()
        form_result = process_form(folder, taken)
        issues.extend(form_result.issues)
        evidences = list(form_result.evidence)
        tasks = []
        for attachment in folder.attachments:
            if attachment.kind is AttachmentKind.IMAGE:
                if attachment.path.suffix.lower() == ".svg":
                    tasks.append(
                        asyncio.to_thread(
                            process_vector_image, attachment, taken
                        )
                    )
                else:
                    tasks.append(
                        asyncio.to_thread(
                            _process_raster_image,
                            attachment,
                            taken,
                            self.settings.image_detect_timeout_s,
                            self.settings.image_model_path or None,
                            self.settings.image_detect_confidence,
                        )
                    )
            elif attachment.kind in (AttachmentKind.DOCUMENT, AttachmentKind.PDF):
                tasks.append(
                    asyncio.to_thread(process_estimate, attachment, taken)
                )
            elif attachment.kind is AttachmentKind.AUDIO:
                tasks.append(
                    asyncio.to_thread(
                        process_audio,
                        attachment,
                        taken,
                        model_name=self.settings.audio_model,
                        timeout_s=self.settings.audio_timeout_s,
                    )
                )
        for result in await asyncio.gather(*tasks):
            evidences.extend(result.evidence)
            issues.extend(result.issues)
        timings["agents"] = _milliseconds(stage)

        stage = time.perf_counter()
        store = EvidenceStore(claim_id=folder.form.claim_id, evidences=evidences)
        audit = audit_store(store)
        timings["audit"] = _milliseconds(stage)

        stage = time.perf_counter()
        fraud = assess_fraud(store, folder.policy)
        store = apply_audit(store, audit)
        store = EvidenceStore(
            claim_id=store.claim_id,
            evidences=store.evidences,
            fraud=FraudSummary(score=fraud.score, signals=fraud.summary()),
            consistency=store.consistency,
        )
        timings["fraud"] = _milliseconds(stage)

        stage = time.perf_counter()
        brief = build_brief(store, self.registry, folder.policy, audit, fraud)
        validator = CitationValidator(store, self.registry)
        proposal = None
        basis = "deterministic_fallback"
        notes: list[str] = []
        tokens = {"prompt": 0, "completion": 0}
        try:
            arbiter_result = await asyncio.to_thread(
                Arbiter(self.llm).propose, brief, validator
            )
            tokens = {
                "prompt": arbiter_result.prompt_tokens,
                "completion": arbiter_result.completion_tokens,
            }
            if arbiter_result.proposal is not None:
                proposal = arbiter_result.proposal
                basis = "arbiter"
            else:
                notes.extend(arbiter_result.errors)
        except LLMUnavailable:
            pass
        except LLMError as exc:
            notes.append(f"fournisseur indisponible: {exc}")
        timings["arbiter"] = _milliseconds(stage)

        stage = time.perf_counter()
        outcome = finalize_decision(brief, fraud, proposal, basis, notes)
        timings["decision"] = _milliseconds(stage)
        timings["total"] = _milliseconds(started)
        decision = outcome.decision.model_copy(
            update={
                "letter": draft_letter(outcome.decision),
                "timings_ms": dict(timings),
                "token_usage": tokens,
            }
        )
        run_id: str | None = None
        if self.settings.var_dir:
            with RunStore(self.settings.var_dir / "vericlaim.db") as run_store:
                run_id = run_store.record(decision)
            append_jsonl(
                self.settings.var_dir / "logs" / f"{decision.claim_id}.jsonl",
                {
                    "run_id": run_id,
                    "decision": decision.model_dump(mode="json"),
                    "timings_ms": timings,
                    "issues": [issue.model_dump(mode="json") for issue in issues],
                },
            )
        return PipelineResult(
            decision=decision,
            store=store,
            audit=audit,
            fraud=fraud,
            issues=issues,
            notes=outcome.notes,
            timings_ms=timings,
            run_id=run_id,
        )

    def _attach_policy(self, folder: ClaimFolder) -> ClaimFolder:
        if folder.policy is not None or self.policy_book is None:
            return folder
        resolved = self.policy_book.get(folder.form.effective_policy_id)
        if resolved is None:
            return folder
        return folder.model_copy(update={"policy": resolved})

    def _load_error(
        self,
        exc: ClaimLoadError,
        source: Path | ClaimFolder,
        timings: dict[str, float],
    ) -> PipelineResult:
        claim_id = (
            source.name if isinstance(source, Path) else source.form.claim_id
        )
        decision = ClaimDecision(
            claim_id=str(claim_id),
            decision=DecisionKind.UNDETERMINED,
            route=Route.HUMAN_REVIEW,
            fraud_score=0.05,
            fraud_status="insufficient_data",
            citations=[],
            confidence=0.0,
            needs_human_review=True,
            explanation=f"Dossier inexploitable ({exc.state.value}): {exc}",
            decision_basis="invalid_input",
            timings_ms=dict(timings),
        )
        return PipelineResult(
            decision=decision,
            timings_ms=timings,
            notes=[f"{exc.code}: {exc}"],
        )
