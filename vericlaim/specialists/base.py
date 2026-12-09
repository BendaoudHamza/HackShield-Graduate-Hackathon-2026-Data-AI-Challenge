from __future__ import annotations

import re
from dataclasses import dataclass, field

from vericlaim.models import Evidence, StageResult

AGENT_VERSION = "0.1"


@dataclass
class SpecialistOutput:
    stage: StageResult
    evidences: list[Evidence] = field(default_factory=list)


def slug(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:max_len].rstrip("-")) or "x"
