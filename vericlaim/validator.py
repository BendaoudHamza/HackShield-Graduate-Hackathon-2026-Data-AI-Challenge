"""Citation validator: no decision leaves the pipeline with an invalid citation.

Checks: every `ev-*` citation exists in the EvidenceStore, every `C-0X` exists in the contract,
and the clause(s) required by the rule that fired are cited. On failure it records
`citation_invalid` and asks the arbiter to regenerate (at most `MAX_REGENERATIONS` times). If
the decision is still invalid it is replaced by an `undetermined` / `human_review` decision
that keeps only the valid citations.
"""

import re
from collections.abc import Callable

from pydantic import BaseModel, Field

from vericlaim.arbiter import decide, review_fallback
from vericlaim.models import Clause, Decision, ErrorState, EvidenceStore

MAX_REGENERATIONS = 2
CLAUSE_ID_RE = re.compile(r"^C-\d{2}$")
EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")

# Clause(s) each arbiter rule must cite (independent of the arbiter's own code).
REQUIRED_CLAUSES: dict[str, tuple[str, ...]] = {
    "R1_blocking_error": ("C-03",),
    "R2_excluded": ("C-02",),
    "R2_not_in_coverage": ("C-01",),
    "R3_outside_period": ("C-01",),
    "R3_period_unknown": ("C-01",),
    "R3_coverage_unknown": ("C-01",),
    "R4_missing_evidence": ("C-03",),
    "R5_fraud_review": ("C-01", "C-04"),
    "R6_human_review": ("C-04",),
    "R7_no_estimate": ("C-03",),
    "R7_covered": ("C-01", "C-05"),
}

# Safe human-review fallbacks built by the pipeline itself (no rule fired, so no clause required).
FALLBACK_RULES = frozenset({"citation_invalid", "arbiter_failed"})

Arbiter = Callable[[EvidenceStore, dict[str, Clause]], Decision]


class CitationReport(BaseModel):
    """Result of checking one decision's citations."""

    valid: bool
    unknown_evidence: list[str] = Field(default_factory=list)
    unknown_clauses: list[str] = Field(default_factory=list)
    malformed: list[str] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)


class ValidationOutcome(BaseModel):
    """Final validated decision plus the audit trail of the validation loop."""

    decision: Decision
    regenerations: int = 0
    reports: list[CitationReport] = Field(default_factory=list)
    forced_review: bool = False


def check_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> CitationReport:
    """Check that every citation exists and that the rule's required clauses are cited."""
    known_ev = store.ids()
    unknown_ev, unknown_cl, malformed = [], [], []
    for c in decision.citations:
        if EVIDENCE_ID_RE.match(c):
            if c not in known_ev:
                unknown_ev.append(c)
        elif CLAUSE_ID_RE.match(c):
            if c not in clause_ids:
                unknown_cl.append(c)
        else:
            malformed.append(c)
    required = REQUIRED_CLAUSES.get(decision.rule_fired, ())
    missing = [c for c in required if c not in decision.citations]
    if decision.rule_fired not in REQUIRED_CLAUSES and decision.rule_fired not in FALLBACK_RULES:
        missing.append(f"<no citation rule for {decision.rule_fired}>")
    return CitationReport(
        valid=not (unknown_ev or unknown_cl or malformed or missing),
        unknown_evidence=unknown_ev,
        unknown_clauses=unknown_cl,
        malformed=malformed,
        missing_required=missing,
    )


def validate_decision(
    store: EvidenceStore,
    clauses: dict[str, Clause],
    draft: Decision | None = None,
    arbiter: Arbiter = decide,
    max_regenerations: int = MAX_REGENERATIONS,
) -> ValidationOutcome:
    """Validate a draft decision, regenerating it with `arbiter` if its citations are invalid."""
    clause_ids = set(clauses)
    decision = draft if draft is not None else arbiter(store, clauses)
    reports = [check_citations(decision, store, clause_ids)]
    regenerations = 0
    while not reports[-1].valid and regenerations < max_regenerations:
        regenerations += 1
        decision = arbiter(store, clauses)
        reports.append(check_citations(decision, store, clause_ids))
    if reports[-1].valid:
        return ValidationOutcome(decision=decision, regenerations=regenerations, reports=reports)

    bad = set(reports[-1].unknown_evidence + reports[-1].unknown_clauses + reports[-1].malformed)
    kept = [c for c in decision.citations if c not in bad]
    if "C-03" in clause_ids and "C-03" not in kept:
        kept.append("C-03")
    forced = review_fallback(
        claim_id=decision.claim_id,
        rule="citation_invalid",
        explanation=(
            f"The draft decision cited references that do not exist ({', '.join(sorted(bad)) or 'none'})"
            f" or missed a required clause ({', '.join(reports[-1].missing_required) or 'none'}) after "
            f"{regenerations} regeneration(s). It was withheld and the claim is routed to human review."
        ),
        error_states=[*decision.error_states, ErrorState.CITATION_INVALID.value],
        citations=kept,
        fraud_score=decision.fraud_score,
        fraud_signals=decision.fraud_signals,
    )
    reports.append(check_citations(forced, store, clause_ids))
    return ValidationOutcome(
        decision=forced, regenerations=regenerations, reports=reports, forced_review=True
    )
