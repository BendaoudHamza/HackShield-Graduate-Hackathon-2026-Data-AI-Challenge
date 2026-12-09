"""Deterministic citation verification against the EvidenceStore."""

from __future__ import annotations

from backend.schemas import EvidenceStore


def validate_citations(
    cited_ids: list[str],
    store: EvidenceStore,
) -> tuple[bool, list[str]]:
    """Verify cited IDs are non-empty and every ID exists in store.evidences."""
    if not cited_ids:
        return False, []

    valid_ids = {item.evidence_id for item in store.evidences}
    invalid_ids = list(
        dict.fromkeys(cid for cid in cited_ids if cid not in valid_ids)
    )
    if invalid_ids:
        return False, invalid_ids
    return True, []
