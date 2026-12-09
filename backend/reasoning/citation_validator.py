"""Deterministic citation verification against the EvidenceStore."""

from __future__ import annotations

import re
from typing import Optional

from backend.schemas import EvidenceStore

_EVIDENCE_ID_TOKEN_RE = re.compile(r"\b(ev-[a-z0-9-]+)\b")


def validate_citations(
    cited_ids: list[str],
    store: EvidenceStore,
    *,
    draft_letter: Optional[str] = None,
) -> tuple[bool, list[str]]:
    """Verify cited IDs and any ev-* references in draft_letter exist in store.evidences."""
    valid_ids = {item.evidence_id for item in store.evidences}
    invalid_from_list = [cid for cid in cited_ids if cid not in valid_ids]

    invalid_from_letter: list[str] = []
    if draft_letter:
        letter_tokens = _EVIDENCE_ID_TOKEN_RE.findall(draft_letter)
        invalid_from_letter = [tok for tok in letter_tokens if tok not in valid_ids]

    invalid_ids = list(dict.fromkeys([*invalid_from_list, *invalid_from_letter]))
    if invalid_ids:
        return False, invalid_ids
    if not cited_ids:
        return False, []
    return True, []
