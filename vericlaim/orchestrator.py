"""Orchestrator: fixed-order pipeline that always ends with a usable, validated decision.

intake -> agents -> EvidenceStore -> consistency -> fraud -> arbiter -> validator -> outputs

Every step is timed and wrapped: an exception is recorded as an error state and the pipeline
continues with a safe default, so the arbiter (which sees store.errors) routes to human review.
Outputs go to results/<claim_id>/: decision.json, evidence-store.json, trace.json, letter.md,
plus vision/<stem>_pred.jpg (annotated photo) for every photo the YOLO detector analysed
(gitignored: VehiDE photos show licence plates).
"""

import json
import os
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TypeVar

from vericlaim import letter, vision
from vericlaim.agents import AudioAgent, DocumentAgent, FormAgent, ImageAgent, PolicyAgent
from vericlaim.agents.base import Agent, AgentResult
from vericlaim.arbiter import decide, review_fallback
from vericlaim.config import DAMAGE_MODEL_PATH, REPO_ROOT, RESULTS_DIR
from vericlaim.consistency import audit
from vericlaim.contract import Contract, load_contract
from vericlaim.evidence import build_evidence_store, store_to_dict, validate_store
from vericlaim.fraud import FraudResult, assess
from vericlaim.intake import IntakeResult, load_claim
from vericlaim.models import (
    ClaimInput,
    Consistency,
    Decision,
    ErrorState,
    EvidenceStore,
    FraudAssessment,
    StageError,
)
from vericlaim.validator import MAX_REGENERATIONS, ValidationOutcome, validate_decision
from vericlaim.writer import Backend, WriterResult, render_letter, write_natural

T = TypeVar("T")

# Per-agent time limit when the agents run in parallel: long enough for a cold speech-to-text model
# load plus a 60 s recording on CPU. An agent still running after it is recorded as failed
# (extraction_failed) and the claim goes on with the others; its thread is left to finish on its own.
AGENT_TIMEOUT_S = 180.0


def parallel_enabled() -> bool:
    """Agents run concurrently unless VERICLAIM_PARALLEL=0 (one after the other, for comparison)."""
    return os.environ.get("VERICLAIM_PARALLEL", "1").strip() != "0"


@dataclass
class StepRecord:
    """Status and timing of one pipeline step."""

    name: str
    status: str = "ok"
    duration_ms: float = 0.0
    detail: str = ""
    # start and end, in ms since the start of the run (the audit page draws them as a timeline)
    start_ms: float | None = None
    end_ms: float | None = None


@dataclass
class PipelineResult:
    """Everything the pipeline produced for one claim."""

    claim_id: str
    decision: Decision
    store: EvidenceStore
    trace: dict[str, Any]
    out_dir: Path | None = None
    files: dict[str, Path] = field(default_factory=dict)
    writer: WriterResult | None = None


def default_agents() -> list[Agent]:
    """The five specialists, in the fixed order their evidences are merged in."""
    return [FormAgent(), DocumentAgent(), ImageAgent(), AudioAgent(), PolicyAgent()]


def _display_path(path: Path) -> str:
    """Repo-relative path when possible, so outputs never contain absolute user paths."""
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return Path(path).name


def _safe_dirname(claim_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", claim_id).strip("._") or "unknown-claim"


class _Run:
    """Mutable state of one pipeline run."""

    def __init__(self) -> None:
        self.steps: list[StepRecord] = []
        self.errors: list[StageError] = []
        self.started = time.perf_counter()

    def at(self, t: float) -> float:
        """A perf_counter() time as ms since the start of the run."""
        return round((t - self.started) * 1000, 2)

    def step(self, name: str, fn: Callable[[], T], fallback: T, state: ErrorState) -> T:
        """Run one step; on exception record `state` and return `fallback`."""
        rec = StepRecord(name=name)
        start = time.perf_counter()
        try:
            return fn()
        except Exception as exc:  # the pipeline must always reach a decision
            rec.status = "failed"
            rec.detail = f"{type(exc).__name__}: {exc}"[:500]
            self.errors.append(
                StageError(state=state, detail=f"{name} step failed: {rec.detail}", source=name)
            )
            return fallback
        finally:
            end = time.perf_counter()
            rec.duration_ms = round((end - start) * 1000, 2)
            rec.start_ms, rec.end_ms = self.at(start), self.at(end)
            self.steps.append(rec)

    def failed(self, name: str, detail: str, start: float, end: float) -> None:
        """Record a step that failed outside step() (an agent that raised or timed out in a thread)."""
        detail = detail[:500]
        self.steps.append(
            StepRecord(name, "failed", round((end - start) * 1000, 2), detail, self.at(start), self.at(end))
        )
        self.errors.append(
            StageError(
                state=ErrorState.EXTRACTION_FAILED, detail=f"{name} step failed: {detail}", source=name
            )
        )

    def agent_done(self, res: AgentResult) -> None:
        """An agent's status and errors on its step record (the last one appended)."""
        self.errors.extend(res.status.errors)
        self.steps[-1].status = res.status.status
        self.steps[-1].detail = res.status.detail[:500]


def _timed_run(agent: Agent, claim: ClaimInput) -> tuple[AgentResult, float, float]:
    start = time.perf_counter()
    res = agent.run(claim)
    return res, start, time.perf_counter()


def run_agents(
    run: _Run,
    claim: ClaimInput,
    agents: list[Agent],
    parallel: bool,
    timeout_s: float | None = None,
) -> list[AgentResult]:
    """Run the independent agents after intake, concurrently or one after the other.

    Either way the results, steps and errors are collected in the fixed agent order, so the
    EvidenceStore is byte-identical. In parallel each agent has `timeout_s` from submission; a failing
    or slow agent is recorded as failed and never blocks the others (no evidences from it).
    """
    timeout_s = AGENT_TIMEOUT_S if timeout_s is None else timeout_s
    results: list[AgentResult] = []
    if not parallel or len(agents) < 2:
        for agent in agents:
            res = run.step(
                f"agent:{agent.name}", lambda a=agent: a.run(claim), None, ErrorState.EXTRACTION_FAILED
            )
            if res is not None:
                results.append(res)
                run.agent_done(res)
        return results
    pool = ThreadPoolExecutor(max_workers=len(agents), thread_name_prefix="vericlaim-agent")
    submitted = time.perf_counter()
    try:
        futures = [pool.submit(_timed_run, agent, claim) for agent in agents]
        for agent, future in zip(agents, futures, strict=True):
            name = f"agent:{agent.name}"
            try:
                res, start, end = future.result(timeout=max(0.0, submitted + timeout_s - time.perf_counter()))
            except FutureTimeout:
                run.failed(name, f"timed out after {timeout_s:g} s", submitted, time.perf_counter())
                continue
            except Exception as exc:  # Agent.run never raises; a broken agent object still must not stop us
                run.failed(name, f"{type(exc).__name__}: {exc}", submitted, time.perf_counter())
                continue
            run.steps.append(StepRecord(name, duration_ms=round((end - start) * 1000, 2)))
            run.steps[-1].start_ms, run.steps[-1].end_ms = run.at(start), run.at(end)
            results.append(res)
            run.agent_done(res)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # a timed-out agent's thread is not waited for
    return results


def run_claim(
    claim_path: str | Path,
    claim_id: str | None = None,
    out_root: Path | None = RESULTS_DIR,
    agents: list[Agent] | None = None,
    contract: Contract | None = None,
    processing_date: date | None = None,
    llm: bool | None = None,
    llm_backend: Backend | None = None,
    parallel: bool | None = None,
) -> PipelineResult:
    """Process one claim end to end; never raises for bad input. `out_root=None` skips writing files.

    `processing_date` (default: today) is the date future incident dates are checked against.
    `llm` turns the optional natural-language writer on or off (None: `VERICLAIM_LLM=ollama`); it
    runs after the decision is final and never changes it. `llm_backend` replaces Ollama (tests).
    `parallel` runs the agents concurrently (None: VERICLAIM_PARALLEL, default on); the decision and
    the EvidenceStore are the same either way.
    """
    claim_path = Path(claim_path)
    run = _Run()

    # 1. Intake
    intake: IntakeResult | None = run.step(
        "intake",
        lambda: load_claim(claim_path, claim_id=claim_id, processing_date=processing_date),
        None,
        ErrorState.INVALID_INPUT,
    )
    claim: ClaimInput | None = intake.claim if intake else None
    if intake:
        run.errors.extend(intake.errors)
        run.steps[-1].status = intake.status
        run.steps[-1].detail = "; ".join(intake.warnings)[:500]
    cid = claim.claim_id if claim else (claim_id or f"invalid-{claim_path.stem}")

    # 2. Agents: independent of each other, concurrent by default (each catches its own exceptions)
    parallel = parallel_enabled() if parallel is None else parallel
    agent_results: list[AgentResult] = []
    if claim is not None:
        agent_list = agents if agents is not None else default_agents()
        agent_results = run_agents(run, claim, agent_list, parallel)  # timeout: AGENT_TIMEOUT_S

    # 3. Contract clauses (also stored as ev-contract-c-0X evidences)
    contract = run.step("contract", lambda: contract or load_contract(), None, ErrorState.EXTRACTION_FAILED)
    clauses = contract.as_dict() if contract else {}
    contract_evs = contract.to_evidences() if contract else []

    # 4. EvidenceStore (falls back to an evidence-less store that carries the errors)
    def _build() -> EvidenceStore:
        return build_evidence_store(cid, [*agent_results, contract_evs], errors=list(run.errors))

    store = run.step("evidence_store", _build, None, ErrorState.EXTRACTION_FAILED)
    if store is None:
        store = EvidenceStore(
            claim_id=cid,
            evidences=[],
            fraud=FraudAssessment(score=0.0, signals=[]),
            consistency=Consistency(status="ambiguous", issues=["evidence store could not be built"]),
            errors=list(run.errors),
        )

    # 5. Consistency (on failure: 'ambiguous', never a silent 'consistent')
    failed_consistency = Consistency(status="ambiguous", issues=["consistency audit failed"])
    consistency = run.step(
        "consistency", lambda: audit(store), failed_consistency, ErrorState.EXTRACTION_FAILED
    )
    store = store.model_copy(update={"consistency": consistency})

    # 6. Fraud
    fraud: FraudResult | None = run.step("fraud", lambda: assess(store), None, ErrorState.EXTRACTION_FAILED)
    if fraud is not None:
        store = store.model_copy(update={"fraud": fraud.to_assessment()})

    run.step("store_validation", lambda: validate_store(store), None, ErrorState.EXTRACTION_FAILED)
    # Errors raised after the store was built must reach the blind arbiter through the store.
    known = {(e.state, e.detail) for e in store.errors}
    late = [e for e in run.errors if (e.state, e.detail) not in known]
    if late:
        store = store.model_copy(update={"errors": [*store.errors, *late]})

    # 7. Blind arbiter, then 8. citation validator
    draft: Decision | None = run.step(
        "arbiter", lambda: decide(store, clauses), None, ErrorState.NEEDS_HUMAN_REVIEW
    )
    # A failed arbiter must not be silently replaced by a regenerated decision: its human-review
    # fallback names the failure and is validated as is (no regeneration).
    arbiter_failed = draft is None
    if draft is None:
        draft = review_fallback(
            cid,
            "arbiter_failed",
            f"The decision step failed ({run.steps[-1].detail}); the claim is routed to human review.",
            [e.state.value for e in run.errors],
        )
    outcome = run.step(
        "validator",
        lambda: validate_decision(
            store, clauses, draft=draft, max_regenerations=0 if arbiter_failed else MAX_REGENERATIONS
        ),
        ValidationOutcome(decision=_strip_citations(draft), forced_review=True),
        ErrorState.CITATION_INVALID,
    )
    draft_invalid = bool(outcome.reports) and not outcome.reports[0].valid
    if draft_invalid:
        run.errors.append(
            StageError(
                state=ErrorState.CITATION_INVALID,
                detail=f"draft citations invalid; {outcome.regenerations} regeneration(s)"
                + ("; forced human review" if outcome.forced_review else ""),
                source="validator",
            )
        )
    decision = outcome.decision

    # 9. Optional natural-language writer: after the decision is final, from the decision, the
    # cited evidences and clauses only. It handles its own failures (never an error state here).
    writer_start = time.perf_counter()
    written = write_natural(decision, store, clauses, backend=llm_backend, enabled=llm)
    if written.enabled:
        end = time.perf_counter()
        run.steps.append(
            StepRecord(
                "writer",
                written.outcome,
                round((end - writer_start) * 1000, 2),
                "",
                run.at(writer_start),
                run.at(end),
            )
        )

    trace = _trace(run, cid, claim_path, claim, intake, agent_results, outcome, store)
    trace["agents_parallel"] = bool(parallel and claim is not None)
    trace["writer"] = written.to_trace()
    result = PipelineResult(claim_id=cid, decision=decision, store=store, trace=trace, writer=written)
    if out_root is not None:
        _write_outputs(result, Path(out_root), clauses, run, claim)
    return result


def _strip_citations(decision: Decision) -> Decision:
    """Validator crashed: keep the decision safe by routing to review without unverified citations."""
    return review_fallback(
        decision.claim_id,
        "citation_invalid",
        "Citations could not be validated; the claim is routed to human review.",
        [*decision.error_states, ErrorState.CITATION_INVALID.value],
    )


def _vision_summary(store: EvidenceStore, image_status: AgentResult | None) -> dict[str, Any]:
    methods = sorted({str(e.attributes.get("method")) for e in store.evidences if e.source_type == "image"})
    detail = image_status.status.detail if image_status else "image agent not run"
    timing = dict(image_status.status.metrics) if image_status else {}
    if timing:
        # model_load_ms: load time paid inside this run (about 0 when the model was already loaded or
        # warmed up); process_model_load: the one-off load and warm-up of this process.
        timing["process_model_load"] = vision.load_stats()
    return {
        "model_file_present": DAMAGE_MODEL_PATH.is_file(),
        "device": vision.device(),
        "methods_used": methods,
        "vision_model_used": any(m.startswith("yolo") for m in methods),
        "vision_model_unavailable": bool(image_status)
        and image_status.status.status == "vision_model_unavailable",
        "fallback_used": "svg_text_metadata" in methods,
        "detail": detail,
        "timing": timing,
        "annotated_images": [],
    }


def _trace(
    run: _Run,
    cid: str,
    claim_path: Path,
    claim: ClaimInput | None,
    intake: IntakeResult | None,
    agent_results: list[AgentResult],
    outcome: ValidationOutcome,
    store: EvidenceStore,
) -> dict[str, Any]:
    image_res = next((r for r in agent_results if r.status.agent == "image"), None)
    return {
        "claim_id": cid,
        "source": _display_path(claim_path),
        "source_format": claim.source_format if claim else None,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "intake": {
            "status": intake.status if intake else "failed",
            "warnings": intake.warnings if intake else [],
        },
        "steps": [s.__dict__ for s in run.steps],
        "agents": [r.status.model_dump(mode="json") for r in agent_results],
        "errors": [e.model_dump(mode="json") for e in run.errors],
        "validation": {
            "regenerations": outcome.regenerations,
            "forced_review": outcome.forced_review,
            "reports": [r.model_dump() for r in outcome.reports],
        },
        "vision": _vision_summary(store, image_res),
        "evidence_count": len(store.evidences),
        "total_duration_ms": round((time.perf_counter() - run.started) * 1000, 2),
    }


def _write_annotated(result: PipelineResult, claim: ClaimInput | None, out_dir: Path) -> dict[str, Path]:
    """Annotated copy of each photo analysed by the vision model: vision/<stem>_pred.jpg.

    The VehiDE stamp (licence plate, timestamp) is blurred by vision.draw_detections.
    """
    if claim is None:
        return {}
    sources = {a.path.name: a.path for a in claim.attachments if a.exists and a.readable}
    written: dict[str, Path] = {}
    for ev in result.store.evidences:
        if ev.source_type != "image" or ev.attributes.get("method") != vision.METHOD:
            continue
        src = sources.get((ev.source_ref or "").split("#")[0])
        if src is None:
            continue
        dst = out_dir / "vision" / f"{src.stem}_pred.jpg"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(vision.draw_detections(src.read_bytes(), ev.attributes.get("detections") or []))
        written[f"vision:{src.stem}"] = dst
    return written


def _write_outputs(
    result: PipelineResult,
    out_root: Path,
    clauses: dict[str, Any],
    run: _Run,
    claim: ClaimInput | None = None,
) -> None:
    out_dir = out_root / _safe_dirname(result.claim_id)
    start = time.perf_counter()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        files = {
            "decision": out_dir / "decision.json",
            "evidence_store": out_dir / "evidence-store.json",
            "letter": out_dir / "letter.md",
            "trace": out_dir / "trace.json",
        }
        decision_data = result.decision.model_dump(mode="json")
        natural_letter = out_dir / "letter_natural.md"
        written = result.writer
        if written is not None and written.accepted:
            # Optional extra fields; every canonical field above is unchanged.
            decision_data["explanation_natural"] = written.explanation
            decision_data["letter_natural"] = written.letter
            natural_letter.write_text(render_letter(result.decision, written), encoding="utf-8")
            files["letter_natural"] = natural_letter
        elif natural_letter.exists():  # never leave a stale LLM letter next to a new decision
            natural_letter.unlink()
        _dump(files["decision"], decision_data)
        _dump(files["evidence_store"], store_to_dict(result.store))
        files["letter"].write_text(letter.render(result.decision, clauses), encoding="utf-8")
        try:  # annotated photos are optional: a failure is recorded, the decision files stay
            annotated = _write_annotated(result, claim, out_dir)
        except Exception as exc:
            annotated = {}
            result.trace["vision"]["annotated_images_error"] = f"{type(exc).__name__}: {exc}"[:500]
        result.trace["vision"]["annotated_images"] = [_display_path(p) for p in annotated.values()]
        end = time.perf_counter()
        result.trace["steps"].append(
            StepRecord(
                "outputs", "ok", round((end - start) * 1000, 2), "", run.at(start), run.at(end)
            ).__dict__
        )
        result.trace["total_duration_ms"] = round((time.perf_counter() - run.started) * 1000, 2)
        _dump(files["trace"], result.trace)
        result.out_dir, result.files = out_dir, {**files, **annotated}
    except Exception as exc:  # report (the CLI exits non-zero when out_dir is None), never crash
        detail = f"{type(exc).__name__}: {exc}"[:500]
        result.trace["steps"].append(StepRecord("outputs", "failed", detail=detail).__dict__)


def _dump(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def apply_assessments(store: EvidenceStore) -> EvidenceStore:
    """Consistency then fraud written into the store, then schema-validated (library helper).

    Same order as `run_claim`: fraud is assessed on the store that already carries the
    consistency verdict. consistency.py and fraud.py stay pure (no schema file access).
    """
    with_consistency = store.model_copy(update={"consistency": audit(store)})
    updated = with_consistency.model_copy(update={"fraud": assess(with_consistency).to_assessment()})
    validate_store(updated)
    return updated
