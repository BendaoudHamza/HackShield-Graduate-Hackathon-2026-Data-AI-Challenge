"""Deterministic orchestrator: runs every agent of one claim and returns a :class:`ClaimResult`.

Stages (each one is a step of the claim trace)::

    agent.intake -> agent.classifier
      -> [agent.form | agent.document | agent.image]     (asyncio.gather, per-agent timeout)
      -> agent.consistency -> agent.fraud -> agent.contract
      -> evidence_store (merge + JSON Schema check)
      -> agent.arbiter (blind) -> guardrails -> agent.writer

The contract agent runs after fraud because its queries depend on the analysis (C-04 is only
retrieved for suspicious claims); BM25 retrieval takes milliseconds, so nothing is lost.

Failure policy: an agent that raises or times out never stops the others. It is recorded as a
``failed`` / ``timeout`` step with an ``extraction_failed`` error, its output is replaced by a
neutral fallback, and the guardrails then prevent any automatic payment.
"""

from __future__ import annotations

import asyncio
import functools
import importlib
import importlib.util
import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, TypeVar

from vericlaim.agents import (
    ArbiterResult,
    ConsistencyResult,
    FraudResult,
    analysis_queries,
    apply_guardrails,
    arbitrate,
    claim_queries,
    classify_attachments,
    finding_queries,
    rule_based_decision,
    run_consistency_agent,
    run_contract_agent,
    run_document_agent,
    run_form_agent,
    run_fraud_agent,
    run_intake,
    template_letter,
    write_letter,
)
from vericlaim.agents.intake import ClaimFormat
from vericlaim.config import Settings, get_settings
from vericlaim.llm import LLMClient
from vericlaim.rag import ContractRetriever, build_retriever
from vericlaim.schemas import (
    AgentOutput,
    ClaimResult,
    ClassifiedFile,
    ConsistencyAssessment,
    Decision,
    ErrorRecord,
    Evidence,
    EvidenceStore,
    FraudAssessment,
    Letter,
    Policy,
)
from vericlaim.schemas.contract import assert_conforms
from vericlaim.tracing import StepRecorder, Tracer

logger = logging.getLogger(__name__)

T = TypeVar("T")

ORCHESTRATOR = "orchestrator"

#: Default time budget of one agent, in seconds (an LLM agent may retry several calls).
DEFAULT_AGENT_TIMEOUT_S = 90.0

ImageAgent = Callable[[Sequence[ClassifiedFile]], Awaitable[AgentOutput]]
"""Signature of the image agent (M6), see ``docs/integration-guide.md`` section 6."""

#: Module expected to provide ``run_image_agent`` (written by the image workstream).
IMAGE_AGENT_MODULE = "vericlaim.agents.image"


def load_image_agent() -> ImageAgent | None:
    """Return ``run_image_agent`` if the image module exists and imports, else ``None``."""
    if importlib.util.find_spec(IMAGE_AGENT_MODULE) is None:
        return None
    try:
        module = importlib.import_module(IMAGE_AGENT_MODULE)
    except Exception:  # a broken optional module must not break the pipeline
        logger.exception("image agent module failed to import; image step will be skipped")
        return None
    agent = getattr(module, "run_image_agent", None)
    return agent if callable(agent) else None


def merge_outputs(outputs: Iterable[AgentOutput]) -> tuple[list[Evidence], list[ErrorRecord]]:
    """Merge agent outputs in order; a duplicate evidence id is dropped and reported.

    Returns:
        ``(evidences, errors)``: the errors of every output plus one ``extraction_failed``
        record per dropped duplicate.
    """
    seen: set[str] = set()
    evidences: list[Evidence] = []
    errors: list[ErrorRecord] = []
    for output in outputs:
        errors.extend(output.errors)
        for evidence in output.evidences:
            if evidence.evidence_id in seen:
                errors.append(
                    ErrorRecord(
                        state="extraction_failed",
                        source=ORCHESTRATOR,
                        message=f"duplicate evidence id {evidence.evidence_id} from "
                        f"{output.agent} dropped",
                    )
                )
                continue
            seen.add(evidence.evidence_id)
            evidences.append(evidence)
    return evidences, errors


def _report(step: StepRecorder, output: AgentOutput) -> None:
    """Copy the first error of an agent output onto its trace step."""
    if output.errors:
        first = output.errors[0]
        step.set_error(first.state, first.message)


def _output_of(result: object) -> AgentOutput | None:
    """The :class:`AgentOutput` of an agent result (itself, or its ``output`` field)."""
    if isinstance(result, AgentOutput):
        return result
    output = getattr(result, "output", None)
    return output if isinstance(output, AgentOutput) else None


class Pipeline:
    """Runs claims end to end. One instance can process many claims (also concurrently).

    Args:
        settings: Runtime settings; defaults to :func:`get_settings`.
        llm: LLM client; defaults to one built from ``settings``. When it is not available
            (disabled or no key), every agent uses its deterministic path.
        retriever: Contract retriever; built lazily from ``settings`` on first use.
        image_agent: The image agent, ``None`` to skip the image step, or ``"auto"`` to load
            ``vericlaim.agents.image.run_image_agent`` if it exists.
        agent_timeout_s: Time budget of each agent.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        llm: LLMClient | None = None,
        retriever: ContractRetriever | None = None,
        image_agent: ImageAgent | None | Literal["auto"] = "auto",
        agent_timeout_s: float = DEFAULT_AGENT_TIMEOUT_S,
    ) -> None:
        """Create a pipeline (cheap: models are loaded on the first claim)."""
        self.settings = settings or get_settings()
        self.llm = llm if llm is not None else LLMClient(self.settings)
        self._retriever = retriever
        self._retriever_lock = asyncio.Lock()
        if image_agent == "auto":
            image_agent = load_image_agent()
            # Give the agent the weights of *these* settings, not the process-wide ones.
            accepts_weights = image_agent is not None and (
                "weights_path" in inspect.signature(image_agent).parameters
            )
            if image_agent is not None and accepts_weights:
                image_agent = functools.partial(
                    image_agent, weights_path=self.settings.yolo_weights_path
                )
        self.image_agent = image_agent
        self.agent_timeout_s = agent_timeout_s

    # --- helpers -------------------------------------------------------------------------------

    @property
    def _llm(self) -> LLMClient | None:
        """The LLM client when it can be used, else ``None``."""
        return self.llm if self.llm.available else None

    @property
    def retrieval_method(self) -> str | None:
        """Retrieval mode in use (``bm25``, ``hybrid``…), ``None`` before the first claim."""
        return self._retriever.method if self._retriever is not None else None

    async def retriever(self) -> ContractRetriever:
        """The contract retriever, built once (in a thread: dense models are slow to load)."""
        async with self._retriever_lock:
            if self._retriever is None:
                self._retriever = await asyncio.to_thread(build_retriever, self.settings)
            return self._retriever

    async def _guarded(
        self,
        tracer: Tracer,
        name: str,
        factory: Callable[[], Awaitable[T]],
        annotate: Callable[[StepRecorder, T], None] | None = None,
    ) -> tuple[T | None, ErrorRecord | None]:
        """Run one agent in its own trace step with a timeout; never raises.

        Args:
            tracer: Trace of the claim.
            name: Step name (``agent.<name>``).
            factory: Builds the agent coroutine.
            annotate: Optional hook adding details (attempts, fallback) to the step on success.

        Returns:
            ``(result, None)`` on success, ``(None, error)`` on timeout or exception.
        """
        with tracer.step(name) as step:
            try:
                result = await asyncio.wait_for(factory(), timeout=self.agent_timeout_s)
            except TimeoutError:
                message = f"timed out after {self.agent_timeout_s:g} s"
                step.status = "timeout"
                step.set_error("extraction_failed", message)
                return None, ErrorRecord(state="extraction_failed", source=name, message=message)
            except Exception as exc:
                logger.exception("%s crashed", name)
                message = f"agent crashed ({type(exc).__name__})"
                step.status = "failed"
                step.set_error("extraction_failed", message)
                return None, ErrorRecord(state="extraction_failed", source=name, message=message)
            output = _output_of(result)
            if output is not None:
                _report(step, output)
            if annotate is not None:
                annotate(step, result)
            return result, None

    async def _run_image(
        self, tracer: Tracer, files: Sequence[ClassifiedFile]
    ) -> tuple[AgentOutput | None, ErrorRecord | None]:
        """Image step, skipped (and traced as such) when no image agent is installed."""
        agent = self.image_agent
        if agent is None:
            with tracer.step("agent.image") as step:
                step.skip("image agent not installed: damage photos are not analysed")
            return None, None
        return await self._guarded(tracer, "agent.image", lambda: agent(files))

    # --- entry points --------------------------------------------------------------------------

    async def run(
        self,
        raw: Mapping[str, Any],
        *,
        fmt: ClaimFormat,
        source_dir: Path | None = None,
        policies: Iterable[Mapping[str, Any] | Policy] = (),
    ) -> ClaimResult:
        """Process one raw claim (sample or synthetic format) and return its full result.

        Never raises for a bad claim or a failing agent: problems become error records, trace
        steps and a review route.
        """
        claim_id = str(raw.get("claim_id") or "unknown") if isinstance(raw, Mapping) else "unknown"
        tracer = Tracer(claim_id)
        errors: list[ErrorRecord] = []  # filled by the stages, kept if one of them crashes
        try:
            return await self._run(tracer, errors, raw, fmt, source_dir, list(policies))
        except Exception as exc:  # last line of defence: a bug must not lose the claim
            logger.exception("pipeline crashed on %s", claim_id)
            error = ErrorRecord(
                state="extraction_failed",
                source=ORCHESTRATOR,
                message=f"pipeline crashed ({type(exc).__name__}); manual review required",
            )
            return ClaimResult(claim_id=claim_id, errors=[*errors, error], trace=tracer.finish())

    async def run_synthetic(self, claim_id: str, dataset_dir: Path | None = None) -> ClaimResult:
        """Process one case of ``claims.json`` + ``policies.json``.

        Raises:
            KeyError: ``claim_id`` is not in ``claims.json``.
        """
        folder = dataset_dir or self.settings.data_dir / "synthetic-dataset"
        records = json.loads((folder / "claims.json").read_text(encoding="utf-8"))
        record = next((r for r in records if r.get("claim_id") == claim_id), None)
        if record is None:
            raise KeyError(f"unknown claim id: {claim_id}")
        policies = json.loads((folder / "policies.json").read_text(encoding="utf-8"))
        return await self.run(record, fmt="synthetic", source_dir=folder, policies=policies)

    async def run_sample(self, claim_dir: Path | None = None) -> ClaimResult:
        """Process the sample claim folder (``claim.json`` + attachments)."""
        folder = claim_dir or self.settings.data_dir / "sample-claim"
        raw = json.loads((folder / "claim.json").read_text(encoding="utf-8"))
        return await self.run(raw, fmt="sample", source_dir=folder)

    # --- stages --------------------------------------------------------------------------------

    async def _run(
        self,
        tracer: Tracer,
        errors: list[ErrorRecord],
        raw: Mapping[str, Any],
        fmt: ClaimFormat,
        source_dir: Path | None,
        policies: list[Mapping[str, Any] | Policy],
    ) -> ClaimResult:
        """The stages, in order; errors are appended to ``errors`` as they occur.

        Unexpected exceptions are handled by :meth:`run`.
        """
        # 1. Intake: a claim that cannot be parsed is rejected here.
        with tracer.step("agent.intake") as step:
            intake = run_intake(raw, fmt=fmt, source_dir=source_dir, policies=policies)
            _report(step, intake.output)
        errors.extend(intake.output.errors)
        claim = intake.claim
        if claim is None:
            return ClaimResult(claim_id=tracer.claim_id, errors=errors, trace=tracer.finish())

        # 2. Classification of the attachments (deterministic, fast).
        with tracer.step("agent.classifier") as step:
            classified = classify_attachments(claim)
            _report(step, classified.output)

        # 3. Independent extractors in parallel.
        llm = self._llm
        (form, form_err), (document, doc_err), (image, image_err) = await asyncio.gather(
            self._guarded(tracer, "agent.form", lambda: run_form_agent(claim)),
            self._guarded(
                tracer, "agent.document", lambda: run_document_agent(classified.files, llm=llm)
            ),
            self._run_image(tracer, classified.files),
        )
        errors.extend(e for e in (form_err, doc_err, image_err) if e is not None)
        outputs = [classified.output] + [o for o in (form, document, image) if o is not None]
        evidences, merge_errors = merge_outputs(outputs)
        errors.extend(merge_errors)

        # 4. Analysis: consistency, then fraud (built on the contradictions).
        consistency, cons_err = await self._guarded(
            tracer, "agent.consistency", lambda: run_consistency_agent(evidences)
        )
        if consistency is None:
            consistency = ConsistencyResult(
                assessment=ConsistencyAssessment(
                    status="ambiguous", issues=["The consistency check could not be completed."]
                )
            )
        checked = consistency
        fraud, fraud_err = await self._guarded(
            tracer, "agent.fraud", lambda: run_fraud_agent(evidences, checked)
        )
        if fraud is None:
            fraud = FraudResult(assessment=FraudAssessment(score=0.0), risk="unknown")
        errors.extend(e for e in (cons_err, fraud_err) if e is not None)
        errors.extend(consistency.output.errors + fraud.output.errors)

        # 5. Contract clauses for the claim, its findings and its analysis.
        queries = (
            claim_queries(claim)
            + finding_queries(evidences)
            + analysis_queries(consistency.assessment.status, fraud.risk)
        )
        retriever = await self.retriever()
        contract, contract_err = await self._guarded(
            tracer, "agent.contract", lambda: run_contract_agent(queries, retriever=retriever)
        )
        if contract_err is not None:
            errors.append(contract_err)
        if contract is not None:
            errors.extend(contract.errors)

        # 6. EvidenceStore: single writer, unique ids, official JSON Schema.
        with tracer.step("evidence_store") as step:
            store = EvidenceStore(
                claim_id=claim.claim_id,
                evidences=evidences + (contract.evidences if contract else []),
                fraud=fraud.assessment,
                consistency=consistency.assessment,
            )
            assert_conforms(store.to_contract_dict(), self.settings.schema_path)
            step.message = f"{len(store.evidences)} evidences"

        # 7. Blind arbiter (sees the store only) with citation validation.
        def annotate_arbiter(step: StepRecorder, result: ArbiterResult) -> None:
            step.set_attempts(max(1, result.attempts))
            if llm is not None and result.method == "rules":
                step.mark_fallback("rule-based decision used")
            elif result.citation_problems and result.output.ok:
                step.message = f"{len(result.citation_problems)} citation problem(s) regenerated"

        arbiter, arbiter_err = await self._guarded(
            tracer, "agent.arbiter", lambda: arbitrate(store, llm=llm), annotate_arbiter
        )
        if arbiter is None:
            rules = rule_based_decision(store)
            arbiter = ArbiterResult(decision=rules, rule_decision=rules, method="rules")
        errors.extend([arbiter_err] if arbiter_err else arbiter.output.errors)

        # 8. Deterministic guardrails (code has the last word).
        with tracer.step("guardrails") as step:
            reference = arbiter.rule_decision if arbiter.method == "llm" else None
            guarded = apply_guardrails(arbiter.decision, store, reference=reference, errors=errors)
            decision = guarded.decision
            if guarded.applied:
                step.message = ", ".join(guarded.applied)
                if decision.route == "human_review":
                    error = ErrorRecord(
                        state="needs_human_review",
                        source="guardrails",
                        message=f"rerouted by {', '.join(guarded.applied)}",
                    )
                    errors.append(error)
                    step.set_error(error.state, error.message)

        # 9. Letter to the policyholder.
        letter, letter_method = await self._write(tracer, decision, llm)

        return ClaimResult(
            claim_id=claim.claim_id,
            evidence_store=store,
            decision=decision,
            letter=letter,
            errors=errors,
            trace=tracer.finish(),
            contradictions=consistency.contradictions,
            fraud_signals=fraud.signals,
            arbiter_method=arbiter.method,
            rule_decision=arbiter.rule_decision,
            guardrails_applied=guarded.applied,
            letter_method=letter_method,
        )

    async def _write(
        self, tracer: Tracer, decision: Decision, llm: LLMClient | None
    ) -> tuple[Letter, Literal["template", "llm"]]:
        """Writer step; the template letter is used if the writer fails."""

        def annotate(step: StepRecorder, result: tuple[Letter, str]) -> None:
            if llm is not None and result[1] == "template":
                step.mark_fallback("LLM letter rejected or unavailable: template used")

        result, _ = await self._guarded(
            tracer, "agent.writer", lambda: write_letter(decision, llm=llm), annotate
        )
        if result is None:
            return template_letter(decision), "template"
        letter, method = result
        return letter, "llm" if method == "llm" else "template"
