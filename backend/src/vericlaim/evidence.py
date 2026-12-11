"""One evidence record, in the shape of contracts/evidence-store.schema.json.

Every agent writes its findings as Evidence records: one short sentence (`claim`), where it comes from
(`source_type`, `source_ref`), how sure the agent is (`confidence`) and the details (`attributes`).
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

SourceType = Literal["form", "image", "pdf", "audio", "contract"]

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
_NOT_ID_CHARS = re.compile(r"[^a-z0-9]+")


class Evidence(BaseModel):
    """One fact found by an agent, as the EvidenceStore contract defines it."""

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    source_ref: str | None = None
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


def evidence_id(*parts: str | int) -> str:
    """Build a valid evidence id from its parts: evidence_id("image", "damage_closeup", "dent", 1) gives
    "ev-image-damage-closeup-dent-1". Letters are put in lower case and anything else becomes "-".
    """
    slugs = (_NOT_ID_CHARS.sub("-", str(part).lower()).strip("-") for part in parts)
    return "ev-" + "-".join(slug for slug in slugs if slug)
