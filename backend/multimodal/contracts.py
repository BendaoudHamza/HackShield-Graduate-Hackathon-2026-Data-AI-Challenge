"""Internal task model of the multimodal agents + conversion to contract v1.1.0.

Public boundary (Douaa's contract): `AgentInput -> AgentResult`, see
backend/multimodal/agents.py and backend/multimodal/compat.py.

Internally each agent produces an `AgentReport`: the contract `AgentResult`
plus UI-only `artifacts` (OCR lines, masks, sanitisation report...). Artifacts
never cross the agent boundary; they are written to results/multimodal and can
be served to the frontend separately. The arbiter never sees them.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import jsonschema
from pydantic import BaseModel, Field

from backend.multimodal.compat import AgentError, AgentMetrics, AgentResult, Evidence, EvidenceRelation

REPO_ROOT = Path(__file__).resolve().parents[2]
OFFICIAL_SCHEMA_PATH = REPO_ROOT / "contracts" / "evidence-store.schema.json"

AgentName = Literal["form", "document", "vision", "audio"]
DeclaredType = Literal["image", "pdf", "document", "audio", "form", "unknown"]
DIAGNOSTIC_SUFFIXES = ("-quality", "-out-of-domain")


class ClaimFile(BaseModel):
    """A resolved attachment, internal to the multimodal package."""

    file_id: str  # = AttachmentRef.attachment_id -> attributes.source_id
    path: Path  # internal only, never written into an evidence
    declared_type: DeclaredType = "unknown"
    original_name: str
    sha256: str | None = None
    size_bytes: int | None = None
    source_ref_base: str | None = None

    @property
    def ref_base(self) -> str:
        return self.source_ref_base or self.original_name

    def ref(self, locator: str) -> str:
        return f"{self.ref_base}#{locator}"

    def source_attrs(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"source_id": self.file_id}
        if self.sha256:
            attrs["source_sha256"] = self.sha256
        return attrs


class TaskInput(BaseModel):
    claim_id: str
    run_id: str | None = None
    files: list[ClaimFile] = Field(default_factory=list)
    form: dict[str, Any] | None = None
    form_ref_base: str = "form_data"
    form_source_id: str | None = None
    deadline_s: float = 60.0


@dataclass
class Usage:
    """Engine bookkeeping (merged into AgentMetrics)."""

    engines_tried: list[str] = field(default_factory=list)
    llm_calls: int = 0
    model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float | None = 0.0
    retries: int = 0


class AgentReport(BaseModel):
    agent: AgentName
    agent_version: str
    result: AgentResult
    artifacts: dict[str, Any] = Field(default_factory=dict)


def err(code: str, message: str, source_ref: str | None = None, retryable: bool = False, **details: Any) -> AgentError:
    if source_ref:
        details["source_ref"] = source_ref
    return AgentError(code=code, message=message, retryable=retryable, details=details)


@lru_cache(maxsize=1)
def _official_item_schema() -> dict[str, Any]:
    schema = json.loads(OFFICIAL_SCHEMA_PATH.read_text(encoding="utf-8"))
    return schema["properties"]["evidences"]["items"]


def validate_against_official_schema(evidence: Evidence) -> None:
    """Raise jsonschema.ValidationError if the evidence breaks the official contract."""
    jsonschema.validate(evidence.model_dump(mode="json", exclude_none=True), _official_item_schema())


def finalize(
    agent: AgentName,
    version: str,
    claim_id: str,
    evidences: list[Evidence],
    errors: list[AgentError],
    usage: Usage,
    started: float,
    artifacts: dict[str, Any] | None = None,
    relations: list[EvidenceRelation] | None = None,
    skipped: bool = False,
) -> AgentReport:
    """Validate evidences (official schema + provenance), dedupe ids, set status/metrics.

    Status rules (contract 1.1.0):
      success  - content evidence produced, no error
      partial  - content evidence produced, with errors
      failure  - no content evidence (diagnostic evidences such as '-quality'
                 do not count) ; always carries at least one error
      skipped  - the agent had nothing to process
    """
    valid: list[Evidence] = []
    seen: set[str] = set()
    for ev in evidences:
        try:
            validate_against_official_schema(ev)
            if not ev.source_ref:
                raise jsonschema.ValidationError("source_ref manquant (provenance obligatoire)")
        except jsonschema.ValidationError as exc:
            errors.append(err("extraction_failed", f"Preuve rejetée : {exc.message}", ev.source_ref))
            continue
        base, n = ev.evidence_id, 2
        while ev.evidence_id in seen:
            ev = ev.model_copy(update={"evidence_id": f"{base}-{n}"})
            n += 1
        seen.add(ev.evidence_id)
        valid.append(ev)

    content = [e for e in valid if not e.evidence_id.endswith(DIAGNOSTIC_SUFFIXES)]
    if skipped and not valid and not errors:
        status = "skipped"
    elif content and not errors:
        status = "success"
    elif content:
        status = "partial"
    else:
        status = "failure"
        if not errors:
            errors.append(err("extraction_failed", "Aucune preuve produite."))

    metrics = AgentMetrics(
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
        attempts=1 + usage.retries,
        model=usage.model,
        prompt_tokens=usage.prompt_tokens if usage.llm_calls else None,
        completion_tokens=usage.completion_tokens if usage.llm_calls else None,
        # None = unknown (no price configured, or no call); never an invented 0
        estimated_cost_usd=usage.cost_usd if usage.llm_calls and usage.cost_usd is not None else (0.0 if not usage.llm_calls else None),
    )
    result = AgentResult(
        agent_name=agent,
        claim_id=claim_id,
        status=status,
        evidences=valid,
        relations=relations or [],
        errors=errors,
        metrics=metrics,
    )
    arts = dict(artifacts or {})
    arts["engines_tried"] = list(dict.fromkeys(usage.engines_tried))
    arts["llm_calls"] = usage.llm_calls
    return AgentReport(agent=agent, agent_version=version, result=result, artifacts=arts)
