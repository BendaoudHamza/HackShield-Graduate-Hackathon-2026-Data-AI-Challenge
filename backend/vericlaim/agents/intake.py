"""Intake agent: parses a raw claim file into a canonical ``Claim`` and checks it is usable.

* Parsing errors -> the claim is **rejected** with ``invalid_input``.
* Listed attachment missing on disk -> ``invalid_input`` for that file, processing continues.
* Policy id not found -> ``needs_human_review`` (coverage cannot be checked automatically).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError

from vericlaim.schemas import AgentOutput, Claim, ErrorRecord, Policy, StrictModel

AGENT = "agent.intake"

ClaimFormat = Literal["sample", "synthetic"]


class IntakeResult(StrictModel):
    """Outcome of intake: the canonical claim (if usable) and the agent output."""

    claim: Claim | None = None
    output: AgentOutput = Field(default_factory=lambda: AgentOutput(agent=AGENT))

    @property
    def accepted(self) -> bool:
        """True when a claim could be built and processing may continue."""
        return self.claim is not None


def _validation_message(exc: ValidationError) -> str:
    """Compact, readable summary of a Pydantic validation error."""
    parts = [f"{'.'.join(map(str, e['loc'])) or '<root>'}: {e['msg']}" for e in exc.errors()]
    return "; ".join(parts[:5])


def run_intake(
    raw: Mapping[str, Any],
    *,
    fmt: ClaimFormat,
    source_dir: Path | None = None,
    policies: Iterable[Mapping[str, Any] | Policy] = (),
) -> IntakeResult:
    """Parse and check one raw claim.

    Args:
        raw: Parsed JSON of the claim (sample ``claim.json`` or one ``claims.json`` record).
        fmt: Which raw format ``raw`` follows.
        source_dir: Folder the attachment paths are relative to.
        policies: Known policies (synthetic format only).

    Returns:
        An :class:`IntakeResult`; ``accepted`` is False when the claim is unusable.
    """
    errors: list[ErrorRecord] = []
    try:
        claim = (
            Claim.from_sample(raw, source_dir=source_dir)
            if fmt == "sample"
            else Claim.from_synthetic(raw, policies, source_dir=source_dir)
        )
    except ValidationError as exc:
        errors.append(
            ErrorRecord(
                state="invalid_input",
                source=AGENT,
                message=f"claim rejected: {_validation_message(exc)}",
            )
        )
        return IntakeResult(claim=None, output=AgentOutput(agent=AGENT, errors=errors))

    for attachment, path in zip(claim.attachments, claim.attachment_paths(), strict=True):
        if not path.is_file():
            errors.append(
                ErrorRecord(
                    state="invalid_input",
                    source=AGENT,
                    message=f"attachment not found: {Path(attachment.path).name}",
                )
            )
    if not claim.attachments:
        errors.append(
            ErrorRecord(state="needs_human_review", source=AGENT, message="no attachment provided")
        )
    if claim.policy is None:
        errors.append(
            ErrorRecord(
                state="needs_human_review",
                source=AGENT,
                message=f"policy {claim.policy_id} not found: coverage cannot be checked",
            )
        )
    return IntakeResult(claim=claim, output=AgentOutput(agent=AGENT, errors=errors))


def _read_json(path: Path) -> Any:
    """Read a UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_sample_claim(claim_dir: Path) -> IntakeResult:
    """Run intake on ``<claim_dir>/claim.json`` (sample format)."""
    return run_intake(_read_json(claim_dir / "claim.json"), fmt="sample", source_dir=claim_dir)


def load_synthetic_case(claim_id: str, dataset_dir: Path) -> IntakeResult:
    """Run intake on one case of ``claims.json`` + ``policies.json`` (synthetic format).

    Raises:
        KeyError: ``claim_id`` is not in ``claims.json``.
    """
    records = _read_json(dataset_dir / "claims.json")
    record = next((r for r in records if r.get("claim_id") == claim_id), None)
    if record is None:
        raise KeyError(f"unknown claim id: {claim_id}")
    policies = _read_json(dataset_dir / "policies.json")
    return run_intake(record, fmt="synthetic", source_dir=dataset_dir, policies=policies)
