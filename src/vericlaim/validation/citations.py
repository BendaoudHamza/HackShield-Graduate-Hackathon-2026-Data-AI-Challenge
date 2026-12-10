"""3-Level Citation Validator preventing hallucinated or unsupported citations."""

from __future__ import annotations

import re

from vericlaim.schemas import CitationValidationReport, DecisionResult, ErrorState, EvidenceStore

CLAUSE_ID_RE = re.compile(r"^C-\d{2}$")
EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")


def validate_citations(
    decision: DecisionResult,
    evidence_store: EvidenceStore,
    valid_clause_ids: set[str],
) -> CitationValidationReport:
    """Validate citations across three strict levels:
    Level 1: Every cited ID must exist in EvidenceStore (`ev-*`) or loaded contract (`C-*`).
    Level 2: At least one evidence ID and (unless invalid_input early abort) one clause ID must be cited.
    Level 3: Decision semantics must match cited contract clauses & supporting evidence items.
    """
    issues: list[str] = []
    invalid_ids: list[str] = []
    known_ev_ids = evidence_store.evidence_ids()

    cited_ev_ids: list[str] = []
    cited_clause_ids: list[str] = []

    for cid in decision.citations:
        if EVIDENCE_ID_RE.match(cid):
            if cid not in known_ev_ids:
                invalid_ids.append(cid)
                issues.append(f"Level 1 failure: evidence_id '{cid}' does not exist in EvidenceStore.")
            else:
                cited_ev_ids.append(cid)
        elif CLAUSE_ID_RE.match(cid):
            if cid not in valid_clause_ids:
                invalid_ids.append(cid)
                issues.append(f"Level 1 failure: clause '{cid}' does not exist in contract.")
            else:
                cited_clause_ids.append(cid)
        else:
            invalid_ids.append(cid)
            issues.append(f"Level 1 failure: malformed citation identifier '{cid}'.")

    level1_ok = len(invalid_ids) == 0

    is_early_invalid = ErrorState.INVALID_INPUT in decision.error_states
    level2_ok = True
    if not cited_ev_ids:
        level2_ok = False
        issues.append("Level 2 failure: decision must cite at least one valid evidence_id.")
    if not is_early_invalid and not cited_clause_ids:
        level2_ok = False
        issues.append("Level 2 failure: decision must cite at least one valid contract clause.")

    level3_ok = True
    if not is_early_invalid:
        if decision.decision == "covered":
            if "C-01" not in cited_clause_ids:
                level3_ok = False
                issues.append("Level 3 failure: 'covered' collision decision must cite C-01.")
            if "C-05" not in cited_clause_ids:
                level3_ok = False
                issues.append("Level 3 failure: 'covered' decision applying deductible must cite C-05.")
            if decision.eligible_amount_eur is not None and decision.eligible_amount_eur < 0:
                level3_ok = False
                issues.append("Level 3 failure: eligible_amount_eur cannot be negative.")

        elif decision.decision == "not_covered":
            if not any(c in cited_clause_ids for c in ("C-01", "C-02")):
                level3_ok = False
                issues.append("Level 3 failure: 'not_covered' decision must cite C-01 or C-02.")

        elif decision.route == "fraud_review":
            if "C-04" not in cited_clause_ids:
                level3_ok = False
                issues.append("Level 3 failure: 'fraud_review' route must cite C-04.")

        elif decision.route == "human_review":
            if not any(c in cited_clause_ids for c in ("C-03", "C-04")):
                level3_ok = False
                issues.append("Level 3 failure: 'human_review' route must cite C-03 or C-04.")

    # Verify that cited evidence items have non-empty claims
    for ev_id in cited_ev_ids:
        item = evidence_store.get_evidence(ev_id)
        if item is None or not item.claim.strip():
            level3_ok = False
            issues.append(f"Level 3 failure: cited evidence '{ev_id}' has empty claim text.")

    valid = level1_ok and level2_ok and level3_ok
    return CitationValidationReport(
        valid=valid,
        level1_ok=level1_ok,
        level2_ok=level2_ok,
        level3_ok=level3_ok,
        invalid_ids=invalid_ids,
        issues=issues,
    )
