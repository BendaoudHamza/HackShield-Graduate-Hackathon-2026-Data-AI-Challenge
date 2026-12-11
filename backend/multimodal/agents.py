"""SpecialistAgent implementations for Douaa's orchestrator (contract 1.1.0).

    from backend.multimodal.agents import FormAgent, DocumentAgent, VisionAgent, AudioAgent
    result = await VisionAgent().analyze(agent_input)   # -> AgentResult

Each agent:
  * never mutates the received AgentInput;
  * routes attachments on their real content (magic bytes), not on media_type;
  * returns a typed AgentResult (never a free dict); errors stay in `errors`;
  * puts no local path into any evidence (only source_ref_base#locator).
`report()` additionally returns UI artifacts (OCR text, masks...) that never
cross the agent boundary and are never given to the arbiter.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from backend.multimodal.common.security import check_file
from backend.multimodal.compat import AgentInput, AgentResult, AttachmentRef
from backend.multimodal.contracts import AgentReport, ClaimFile, TaskInput, Usage, err, finalize
from backend.multimodal.audio.agent import run_audio_agent
from backend.multimodal.document.agent import run_document_agent
from backend.multimodal.form.agent import run_form_agent
from backend.multimodal.vision.agent import run_vision_agent

IMAGE_KINDS = {"svg", "png", "jpeg", "webp"}
DOC_KINDS = {"pdf", "text"}
AUDIO_KINDS = {"audio"}
_DECLARED = {"image": "image", "pdf": "pdf", "document": "document", "audio": "audio", "form": "form"}


def _claim_file(att: AttachmentRef) -> ClaimFile:
    filename = att.filename or Path(att.path).name
    return ClaimFile(
        file_id=att.attachment_id,
        path=Path(att.path),
        declared_type=_DECLARED.get(att.media_type, "unknown"),  # type: ignore[arg-type]
        original_name=filename,
        sha256=att.sha256,
        size_bytes=att.size_bytes,
        source_ref_base=att.source_ref_base or filename,
    )


def select_attachments(agent_input: AgentInput, kinds: set[str]) -> tuple[list[ClaimFile], list]:
    """Keep the attachments whose sniffed content belongs to `kinds`."""
    files, errors = [], []
    for att in agent_input.attachments:
        cf = _claim_file(att)
        try:
            kind = check_file(cf.path).kind
        except (FileNotFoundError, ValueError) as exc:
            if att.media_type in ({"image"} if kinds is IMAGE_KINDS else {"audio"} if kinds is AUDIO_KINDS else {"pdf", "document"}):
                errors.append(err("invalid_input", str(exc), cf.original_name))
            continue
        if kind in kinds:
            files.append(cf)
    return files, errors


class _Base:
    name = ""
    kinds: set[str] = set()

    def _task(self, agent_input: AgentInput) -> tuple[TaskInput, list]:
        files, errors = select_attachments(agent_input, self.kinds) if self.kinds else ([], [])
        return TaskInput(claim_id=agent_input.claim_id, run_id=agent_input.run_id, files=files), errors

    def _run(self, task: TaskInput) -> AgentReport:  # pragma: no cover - abstract
        raise NotImplementedError

    def report(self, agent_input: AgentInput) -> AgentReport:
        started = time.perf_counter()
        try:
            task, pre_errors = self._task(agent_input)
            rep = self._run(task)
            if pre_errors:
                res = rep.result
                errors = list(res.errors) + pre_errors
                status = res.status if res.status != "success" else "partial"
                if status == "skipped":
                    status = "failure"
                rep.result = res.model_copy(update={"errors": errors, "status": status})
            return rep
        except Exception as exc:  # last-resort guard: an agent never raises across the boundary
            return finalize(self.name, "n/a", agent_input.claim_id, [],  # type: ignore[arg-type]
                            [err("internal_error", f"Erreur interne de l'agent {self.name}: {type(exc).__name__}")],
                            Usage(), started)

    async def analyze(self, agent_input: AgentInput) -> AgentResult:
        return (await asyncio.to_thread(self.report, agent_input)).result


class FormAgent(_Base):
    name = "form"

    def __init__(self, form_ref_base: str = "form_data", form_source_id: str | None = None):
        self.form_ref_base = form_ref_base
        self.form_source_id = form_source_id

    def _task(self, agent_input: AgentInput) -> tuple[TaskInput, list]:
        return TaskInput(claim_id=agent_input.claim_id, run_id=agent_input.run_id,
                         form=dict(agent_input.form_data), form_ref_base=self.form_ref_base,
                         form_source_id=self.form_source_id), []

    def _run(self, task: TaskInput) -> AgentReport:
        return run_form_agent(task)


class DocumentAgent(_Base):
    name = "document"
    kinds = DOC_KINDS

    def _run(self, task: TaskInput) -> AgentReport:
        return run_document_agent(task)


class VisionAgent(_Base):
    name = "vision"
    kinds = IMAGE_KINDS

    def _run(self, task: TaskInput) -> AgentReport:
        return run_vision_agent(task)


class AudioAgent(_Base):
    """Timestamped transcription and explicitly spoken facts; never emotion or credibility."""

    name = "audio"
    kinds = AUDIO_KINDS

    def _run(self, task: TaskInput) -> AgentReport:
        return run_audio_agent(task)


ALL_AGENTS = (FormAgent, DocumentAgent, VisionAgent, AudioAgent)
