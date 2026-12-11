"""Reviewer queue: pending claims and decision capture.

The queue is derived from stored runs: every claim routed to human or fraud review is
listed. Reviewer decisions are appended to a local JSONL log that is never rewritten —
an audit trail for the prototype, not a production workflow.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

OUTCOMES = ("covered", "not_covered", "request_more")


class ReviewEntry(BaseModel):
    """One reviewer decision on one claim."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    reviewer: str = Field(min_length=1)
    outcome: str
    reason: str = Field(min_length=1)
    created_at: str = Field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc).isoformat(
            timespec="seconds"
        )
    )


def pending_reviews(runs: list[dict]) -> list[dict]:
    """Claims routed to human or fraud review, newest first."""
    pending = [
        run
        for run in runs
        if run.get("route") in ("human_review", "fraud_review")
    ]
    return sorted(
        pending,
        key=lambda run: str(run.get("created_at", "")),
        reverse=True,
    )


def record_review(path: Path, entry: ReviewEntry) -> None:
    """Append one reviewer decision to the local review log."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if entry.outcome not in OUTCOMES:
        raise ValueError(f"unknown review outcome: {entry.outcome}")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(entry.model_dump_json() + "\n")


def load_reviews(path: Path) -> list[ReviewEntry]:
    """Read the reviewer log; empty when the file does not exist."""
    path = Path(path)
    if not path.is_file():
        return []
    return [
        ReviewEntry.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
