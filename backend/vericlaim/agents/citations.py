"""Citation validator: checks a ``Decision`` against the EvidenceStore it claims to rely on.

A decision is rejected when:

* it cites an ``evidence_id`` that does not exist in the store;
* it cites a clause (``C-XX``) that has no ``contract`` evidence in the store;
* it lists a clause without citing that clause's evidence (``ev-contract-c-xx``) in a statement;
* its ``eligible_amount_eur`` is not ``estimate total - deductible`` recomputed from the store;
* it says ``covered`` without citing any contract clause.
"""

from __future__ import annotations

from pydantic import Field

from vericlaim.schemas import Decision, EvidenceStore, StrictModel

#: Tolerance (EUR) when comparing the eligible amount with the recomputed value.
AMOUNT_TOLERANCE_EUR = 0.5


class CitationReport(StrictModel):
    """Result of :func:`validate_citations`."""

    valid: bool
    problems: list[str] = Field(default_factory=list)
    unknown_evidence_ids: list[str] = Field(default_factory=list)
    unknown_clause_ids: list[str] = Field(default_factory=list)


def clause_ids_in(store: EvidenceStore) -> set[str]:
    """Clause ids backed by a ``contract`` evidence of the store."""
    return {
        str(e.attributes["clause_id"])
        for e in store.evidences
        if e.source_type == "contract" and "clause_id" in e.attributes
    }


def expected_eligible_amount(store: EvidenceStore) -> float | None:
    """``estimate total - deductible`` (floored at 0), or ``None`` if a value is missing."""
    estimate = store.get("ev-pdf-estimate-amount")
    deductible = store.get("ev-policy-deductible")
    if estimate is None or deductible is None:
        return None
    total = estimate.attributes.get("amount_eur")
    ded = deductible.attributes.get("deductible_eur")
    if not isinstance(total, int | float) or not isinstance(ded, int | float):
        return None
    return max(float(total) - float(ded), 0.0)


def validate_citations(decision: Decision, store: EvidenceStore) -> CitationReport:
    """Check that every citation of ``decision`` exists and supports the amount."""
    problems: list[str] = []
    unknown_ids = sorted(decision.unknown_evidence_ids(store))
    if unknown_ids:
        problems.append(f"cited evidence ids not in the EvidenceStore: {unknown_ids}")
    unknown_clauses = sorted(set(decision.clause_ids) - clause_ids_in(store))
    if unknown_clauses:
        problems.append(f"cited clauses without contract evidence: {unknown_clauses}")
    unsupported = sorted(
        c
        for c in set(decision.clause_ids) - set(unknown_clauses)
        if f"ev-contract-{c.lower()}" not in decision.cited_evidence_ids
    )
    if unsupported:
        problems.append(f"clauses listed but their evidence is never cited: {unsupported}")
    if decision.coverage_decision == "covered" and not decision.clause_ids:
        problems.append("a 'covered' decision must cite at least one contract clause")
    if decision.eligible_amount_eur is not None:
        expected = expected_eligible_amount(store)
        if expected is None:
            problems.append("eligible amount given but estimate or deductible evidence is missing")
        elif abs(decision.eligible_amount_eur - expected) > AMOUNT_TOLERANCE_EUR:
            problems.append(
                f"eligible amount {decision.eligible_amount_eur:g} EUR does not match "
                f"estimate - deductible = {expected:g} EUR"
            )
    return CitationReport(
        valid=not problems,
        problems=problems,
        unknown_evidence_ids=unknown_ids,
        unknown_clause_ids=unknown_clauses,
    )
