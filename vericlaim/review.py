"""Human review: the final say on claims the pipeline did not settle automatically.

Reviews are appended to a JSON Lines log (one line per review, never rewritten), so every human decision and
its reason stay traceable next to the pipeline's own decision.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent
Verdict = Literal["covered", "not_covered", "more_info"]


def reviews_path() -> Path:
    return Path(os.getenv("VERICLAIM_REVIEWS", ROOT / "results" / "reviews.jsonl"))


class Review(BaseModel):
    claim_id: str = Field(pattern=r"\S")
    reviewer: str = Field(pattern=r"\S")
    verdict: Verdict
    amount_eur: float | None = Field(default=None, ge=0)
    note: str = Field(min_length=3)  # a human decision always says why
    pipeline_decision: str
    pipeline_route: str
    reviewed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    @model_validator(mode="after")
    def amount_only_when_covered(self) -> Review:
        if (self.verdict == "covered") != (self.amount_eur is not None):
            raise ValueError("an amount is required for 'covered' and not allowed otherwise")
        return self


def needs_review(decision: dict) -> bool:
    return decision["route"] != "automatic"


def record(review: Review, path: Path | None = None) -> None:
    path = path or reviews_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(review.model_dump_json() + "\n")


def load(path: Path | None = None) -> list[Review]:
    path = path or reviews_path()
    if not path.is_file():
        return []
    return [Review.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def latest(reviews: list[Review]) -> dict[str, Review]:
    """The most recent review per claim (later lines win)."""
    return {r.claim_id: r for r in reviews}
