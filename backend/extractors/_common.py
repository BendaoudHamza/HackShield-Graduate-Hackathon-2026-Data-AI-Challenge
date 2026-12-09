"""Helpers shared by the v1 extraction agents (claimshield.agents contract)."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import date, datetime

from claimshield.agents import AgentMetrics, AgentRequest, AgentResult, Observation

# The adapter owns asset access. Production passes
# lambda r: claimshield.db.load_attachment(session, r.claim_id, r.asset_id),
# which raises LookupError("missing_document") for an unknown asset.
AssetLoader = Callable[[AgentRequest], bytes]

_DMY = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def to_iso_date(raw: object) -> str | None:
    """Normalize an ISO date/datetime or a European DD/MM/YYYY date to YYYY-MM-DD.

    Returns None when the value is not an unambiguous calendar date.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    match = _DMY.match(text)
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    return None


class Run:
    """Collects observations and error codes, then builds a valid AgentResult."""

    def __init__(self, agent: str) -> None:
        self.agent = agent
        self.started = time.perf_counter()
        self.evidences: list[Observation] = []
        self.errors: list[str] = []

    def error(self, code: str) -> None:
        if code not in self.errors:
            self.errors.append(code)

    def fail(self, code: str) -> AgentResult:
        self.evidences.clear()
        self.error(code)
        return self.finish()

    def finish(self) -> AgentResult:
        if self.evidences:
            status = "partial" if self.errors else "success"
        else:
            status = "failed"
            if not self.errors:
                self.errors.append("extraction_failed")
        return AgentResult(
            agent=self.agent,
            status=status,
            evidences=self.evidences,
            errors=self.errors,
            metrics=AgentMetrics(
                duration_ms=round((time.perf_counter() - self.started) * 1000, 3),
                model=None,  # deterministic parsers use no model
                input_tokens=0,
                output_tokens=0,
                estimated_cost_usd=0,
            ),
        )


def load(loader: AssetLoader, request: AgentRequest, run: Run) -> bytes | None:
    try:
        return loader(request)
    except (LookupError, FileNotFoundError):
        run.error("missing_document")
    except OSError:
        run.error("invalid_input")
    return None
