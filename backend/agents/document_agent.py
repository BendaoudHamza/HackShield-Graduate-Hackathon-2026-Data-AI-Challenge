"""Document and repair-estimate specialist agent (Day-1 fixture stub)."""

from __future__ import annotations

from typing import Optional

from backend.schemas import ErrorState, EvidenceItem

_REPAIR_ESTIMATE_EVIDENCE = EvidenceItem(
    evidence_id="ev-pdf-estimate-amount",
    source_type="pdf",
    source_ref="repair-estimate.txt#Montant total TTC",
    claim=(
        "Repair estimate DEV-001 reports 1850 EUR TTC dated 2026-11-18 "
        "for front-left fender and front-left door."
    ),
    confidence=0.99,
    attributes={
        "reference": "DEV-001",
        "vehicle": "modele fictif VC-01",
        "zone": "aile avant gauche et portiere avant gauche",
        "amount_eur": 1850,
        "estimate_date": "2026-11-18",
    },
)

_DOCUMENT_FIXTURES: dict[str, list[EvidenceItem]] = {
    "CLM-DEMO-001": [_REPAIR_ESTIMATE_EVIDENCE],
    "CLM-SYN-001": [_REPAIR_ESTIMATE_EVIDENCE],
    "CLM-SYN-002": [],
    "CLM-SYN-003": [_REPAIR_ESTIMATE_EVIDENCE],
    "CLM-SYN-004": [_REPAIR_ESTIMATE_EVIDENCE],
}


async def analyze_document(
    claim_id: str,
    doc_path: Optional[str],
) -> tuple[list[EvidenceItem], Optional[ErrorState]]:
    """Extract structured findings from a repair estimate or PDF attachment."""
    # TODO(track-b): Replace fixture lookup with PyMuPDF text extraction +
    # structured LLM extraction via Ollama (LLM_MODEL).
    if claim_id not in _DOCUMENT_FIXTURES:
        return [], "extraction_failed"

    if doc_path is None or claim_id == "CLM-SYN-002":
        return [], "needs_human_review"

    return list(_DOCUMENT_FIXTURES[claim_id]), None
