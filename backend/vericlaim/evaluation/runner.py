"""Run the pipeline on a labelled split, with optional fault injection, and write reports.

Faults simulate an unavailable component to measure the degraded behavior asked by
``RESULTS_EXPECTATIONS.md`` ("comportement lorsqu'une image, un document ou le modele est
indisponible"):

* ``document_down``: the document agent raises on every claim;
* ``llm_down``: an LLM is configured but every call fails (provider outage);
* ``image_down``: the image agent raises on every claim.

The expected safe behavior is the same for all of them: no automatic payment that the label
does not allow (``unsafe_payments == 0``).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Literal
from unittest import mock

from pydantic import BaseModel, SecretStr

import vericlaim.orchestrator.pipeline as pipeline_module
from vericlaim.config import REPO_ROOT, Settings
from vericlaim.evaluation.generator import CaseLabel
from vericlaim.evaluation.metrics import CaseOutcome, EvalMetrics, compute_metrics
from vericlaim.llm import LLMClient
from vericlaim.orchestrator import Pipeline
from vericlaim.schemas import AgentOutput, ClaimResult

Fault = Literal["none", "document_down", "llm_down", "image_down"]
FAULTS: tuple[Fault, ...] = ("none", "document_down", "llm_down", "image_down")

#: Amounts fixed by the brief but absent from the kit's ``expected-results.json``.
REFERENCE_AMOUNTS = {"CLM-SYN-001": 1550.0}


class RunConfig(BaseModel):
    """What was run, recorded at the top of every report."""

    split: str
    dataset: str
    seed: int | None
    mode: Literal["llm", "rules"]
    model: str | None
    retrieval: str
    fault: Fault
    commit: str | None
    started_at: str


class EvalReport(BaseModel):
    config: RunConfig
    metrics: EvalMetrics
    outcomes: list[CaseOutcome]


def load_labels(dataset_dir: Path) -> list[CaseLabel]:
    """Labels of a split; the kit's file is accepted too (perturbation = ``reference``)."""
    records = json.loads((dataset_dir / "expected-results.json").read_text(encoding="utf-8"))
    labels = []
    for record in records:
        record = {"perturbation": "reference", **record}
        if record.get("eligible_amount_eur") is None and record["claim_id"] in REFERENCE_AMOUNTS:
            record["eligible_amount_eur"] = REFERENCE_AMOUNTS[record["claim_id"]]
        labels.append(CaseLabel.model_validate(record))
    return labels


def outcome_of(label: CaseLabel, result: ClaimResult | None, latency_ms: float) -> CaseOutcome:
    """Compare one pipeline result with its label (``result=None`` means it crashed)."""
    base: dict[str, Any] = {
        "claim_id": label.claim_id,
        "perturbation": label.perturbation,
        "expected_decision": label.coverage_decision,
        "expected_route": label.route,
        "expected_risk": label.fraud_risk,
        "required_clauses": label.required_citations,
        "expected_amount": label.eligible_amount_eur,
        "latency_ms": latency_ms,
    }
    if result is None:
        return CaseOutcome(**base, crashed=True, error_states=["crash"])
    decision, store, trace = result.decision, result.evidence_store, result.trace
    arbiter = next((s for s in trace.steps if s.name == "agent.arbiter"), None)
    base |= {
        "route": result.final_route,
        "error_states": list(dict.fromkeys(e.state for e in result.errors)),
        "failed_steps": [s.name for s in trace.steps if s.status in ("failed", "timeout")],
        "guardrails": result.guardrails_applied,
        "arbiter_method": result.arbiter_method,
        "cost_usd": trace.total_cost_usd,
        "tokens": trace.total_tokens,
        "regenerations": max(arbiter.attempts - 1, 0)
        if arbiter and result.arbiter_method == "llm"
        else 0,
        "fraud_score": store.fraud.score if store else None,
    }
    if decision is None or store is None:
        return CaseOutcome(**base)
    cited = decision.cited_evidence_ids
    required_evidence = {f"ev-contract-{c.lower()}" for c in label.required_citations}
    return CaseOutcome(
        **base,
        decision=decision.coverage_decision,
        risk=decision.fraud_risk,
        clauses=decision.clause_ids,
        amount=decision.eligible_amount_eur,
        confidence=decision.confidence,
        cited_ids=len(cited),
        unknown_cited_ids=len(decision.unknown_evidence_ids(store)),
        clause_evidence_cited=required_evidence <= cited if required_evidence else None,
    )


async def _boom(*_: Any, **__: Any) -> AgentOutput:
    raise RuntimeError("simulated outage")


async def _failing_completion(**_: Any) -> Any:
    raise ConnectionError("simulated provider outage")


@contextlib.contextmanager
def inject_fault(fault: Fault) -> Iterator[None]:
    """Patch the pipeline module for the duration of a run (evaluation only)."""
    if fault == "document_down":
        with mock.patch.object(pipeline_module, "run_document_agent", _boom):
            yield
    else:
        yield


def build_pipeline(settings: Settings, fault: Fault) -> Pipeline:
    """Pipeline for one run; ``llm_down`` and ``image_down`` are injected here."""
    llm = None
    if fault == "llm_down":
        outage = settings.model_copy(
            update={
                "llm_enabled": True,
                "llm_max_retries": 0,
                "llm_api_key": SecretStr("sk-simulated-outage"),
            }
        )
        llm = LLMClient(outage, completion_fn=_failing_completion, cost_fn=lambda _: 0.0)
    image: Any = _boom if fault == "image_down" else "auto"
    return Pipeline(settings, llm=llm, image_agent=image)


async def evaluate(
    dataset_dir: Path, pipeline: Pipeline, fault: Fault = "none"
) -> list[CaseOutcome]:
    """Run every labelled case of ``dataset_dir`` sequentially (clean latency figures)."""
    outcomes: list[CaseOutcome] = []
    with inject_fault(fault):
        for label in load_labels(dataset_dir):
            start = time.perf_counter()
            result: ClaimResult | None
            try:
                result = await pipeline.run_synthetic(label.claim_id, dataset_dir)
            except Exception:  # a crash is a failure, never a skipped case
                result = None
            outcomes.append(outcome_of(label, result, (time.perf_counter() - start) * 1000))
    return outcomes


def current_commit(repo: Path = REPO_ROOT) -> str | None:
    """Commit id read from ``.git`` files (no git command is run)."""
    head = repo / ".git" / "HEAD"
    try:
        content = head.read_text(encoding="utf-8").strip()
        if not content.startswith("ref: "):
            return content[:12]
        ref = content[5:]
        loose = repo / ".git" / ref
        if loose.is_file():
            return loose.read_text(encoding="utf-8").strip()[:12]
        packed = repo / ".git" / "packed-refs"
        for line in packed.read_text(encoding="utf-8").splitlines():
            if line.endswith(f" {ref}"):
                return line.split(" ", 1)[0][:12]
    except OSError:
        return None
    return None


def make_report(
    outcomes: Sequence[CaseOutcome],
    *,
    split: str,
    dataset_dir: Path,
    settings: Settings,
    pipeline: Pipeline,
    fault: Fault,
) -> EvalReport:
    """Bundle config, metrics and per-case outcomes."""
    manifest = dataset_dir / "manifest.json"
    seed = json.loads(manifest.read_text(encoding="utf-8"))["seed"] if manifest.is_file() else None
    llm_on = pipeline.llm.available
    config = RunConfig(
        split=split,
        dataset=dataset_dir.resolve().relative_to(REPO_ROOT).as_posix(),
        seed=seed,
        mode="llm" if llm_on else "rules",
        model=settings.llm_model if llm_on else None,
        retrieval=pipeline.retrieval_method or "unknown",
        fault=fault,
        commit=current_commit(),
        started_at=dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    )
    return EvalReport(config=config, metrics=compute_metrics(outcomes), outcomes=list(outcomes))


def report_stem(report: EvalReport) -> str:
    """File name without extension, e.g. ``eval-hidden-rules`` or ``eval-hidden-rules-llm_down``."""
    cfg = report.config
    suffix = "" if cfg.fault == "none" else f"-{cfg.fault}"
    return f"eval-{cfg.split}-{cfg.mode}{suffix}"
