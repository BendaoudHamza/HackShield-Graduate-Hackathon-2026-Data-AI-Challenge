"""Deterministic classification: decide which agents to run for a valid claim.

Classification sits between validation and the orchestrator. It never decides
coverage or fraud: it only turns the attachment types of an already-valid claim
into a fixed, ordered list of specialists.

Rules:

    form_agent   always (the claim form itself)
    image_agent  if at least one image attachment
    pdf_agent    if at least one pdf attachment
    audio_agent  if at least one audio attachment

Each call appends one JSON line to
``data/classification_logs/claim_logs.jsonl`` carrying the correlation ids and
the selected agents, but never the claim payload or attachment paths.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .validation import PROJECT_ROOT, ClaimRecord

CLASSIFICATION_SCHEMA_VERSION = 1

AgentName = Literal["form_agent", "image_agent", "pdf_agent", "audio_agent"]

LOG_PATH = PROJECT_ROOT / "data" / "classification_logs" / "claim_logs.jsonl"

# Insertion order defines the deterministic agent order.
_AGENT_BY_ATTACHMENT_TYPE: dict[str, AgentName] = {
    "image": "image_agent",
    "pdf": "pdf_agent",
    "audio": "audio_agent",
}

_LOG_LOCK = threading.Lock()


class ClassificationError(RuntimeError):
    """Raised when a record is not eligible for classification."""


class ClassificationLogWriteError(RuntimeError):
    """Raised when the classification audit line cannot be persisted."""


class Classification(BaseModel):
    """Execution plan produced from a valid claim."""

    model_config = ConfigDict(frozen=True)

    classification_id: str
    schema_version: int = CLASSIFICATION_SCHEMA_VERSION
    step: Literal["classification"] = "classification"
    classified_at: dt.datetime
    validation_id: str
    claim_id: str
    agents: list[AgentName] = Field(min_length=1)


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _select_agents(record: ClaimRecord) -> list[AgentName]:
    claim = record.claim
    assert claim is not None  # guarded by classify_claim

    present_types = {attachment.type for attachment in claim.attachments}
    agents: list[AgentName] = ["form_agent"]
    for attachment_type, agent in _AGENT_BY_ATTACHMENT_TYPE.items():
        if attachment_type in present_types:
            agents.append(agent)
    return agents


def _write_log(classification: Classification) -> None:
    """Append one JSON object per line, without claim data."""
    entry = {
        "schema_version": classification.schema_version,
        "step": classification.step,
        "classification_id": classification.classification_id,
        "classified_at": classification.classified_at.isoformat(),
        "validation_id": classification.validation_id,
        "claim_id": classification.claim_id,
        "agents": list(classification.agents),
    }
    try:
        with _LOG_LOCK:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with LOG_PATH.open("a", encoding="utf-8") as log_file:
                log_file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        raise ClassificationLogWriteError(
            f"could not append classification log entry to {LOG_PATH}: {exc}"
        ) from exc


def classify_claim(record: ClaimRecord) -> Classification:
    """Select the agents to run for a validated claim.

    Raises ``ClassificationError`` if the record was not accepted by validation,
    so the orchestrator cannot accidentally classify a rejected dossier.
    """
    if record.verdict != "valid":
        raise ClassificationError(
            f"cannot classify a claim with verdict {record.verdict!r}"
        )
    if record.claim is None:
        raise ClassificationError("cannot classify a record without a parsed claim")

    classification = Classification(
        classification_id=uuid.uuid4().hex,
        classified_at=_utcnow(),
        validation_id=record.validation_id,
        claim_id=record.claim.claim_id,
        agents=_select_agents(record),
    )
    _write_log(classification)
    return classification


def iter_classification_log(
    path: Path | str | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield classification log entries, tolerating unversioned legacy lines."""
    target = LOG_PATH if path is None else Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        entry = json.loads(line)
        entry.setdefault("schema_version", 0)
        yield entry


__all__ = [
    "AgentName",
    "Classification",
    "ClassificationError",
    "ClassificationLogWriteError",
    "CLASSIFICATION_SCHEMA_VERSION",
    "classify_claim",
    "iter_classification_log",
]
