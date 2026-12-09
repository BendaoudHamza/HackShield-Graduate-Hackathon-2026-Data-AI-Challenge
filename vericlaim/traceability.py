"""Do a decision's citations actually support its conclusion? (metric only; never changes a decision)

For each arbiter rule, `rule_support` defines from the EvidenceStore facts:
- `supporting`: every evidence the rule's conclusion may legitimately rest on;
- `required`:   the evidence the conclusion cannot stand without;
- `clauses`:    the contract clauses the rule applies.

A decision's citations support its conclusion when
(a) every cited `ev-*` is in the supporting set (the clause evidences ev-contract-* of the rule's
    clauses count as supporting), and
(b) every required evidence and every rule clause is cited.

These sets are written here independently of the arbiter's citation lists, from the contract
reading in docs/design.md, but by the same author: the metric catches drift and missing or
irrelevant citations, not a wrong reading of the contract.
"""

from dataclasses import dataclass, field

from vericlaim.facts import (
    EXCLUDED_INCIDENT_TYPES,
    ClaimFacts,
    extract_facts,
    issue_evidence_ids,
    parse_signal,
)
from vericlaim.models import Decision, EvidenceStore


@dataclass(frozen=True)
class RuleSupport:
    """Evidence a rule depends on."""

    supporting: frozenset[str]
    required: frozenset[str]
    clauses: frozenset[str]
    extra_requirements: tuple[str, ...] = ()  # e.g. "a damaged image", checked separately


@dataclass
class SupportCheck:
    """Result of checking one decision."""

    claim_id: str
    rule: str
    supported: bool
    unsupported_citations: list[str] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)
    note: str = ""


def _ids(*ids: str | None) -> frozenset[str]:
    return frozenset(i for i in ids if i)


def rule_support(rule: str, store: EvidenceStore, f: ClaimFacts | None = None) -> RuleSupport | None:
    """Supporting and required evidence of `rule` on this store; None for fallback decisions."""
    f = f or extract_facts(store)
    images = _ids(*(i.evidence_id for i in f.images))
    damaged = _ids(*(i.evidence_id for i in f.damaged_images))
    if rule == "R1_blocking_error":
        # Rests on the store's error states (not evidences); the claim context is optional support.
        return RuleSupport(_ids(f.incident_type_id, f.description_id), frozenset(), frozenset({"C-03"}))
    if rule in {"R2_excluded", "R2_not_in_coverage"}:
        both = _ids(f.incident_type_id, f.coverage_id)
        clause = (
            "C-01"
            if rule == "R2_not_in_coverage"
            else EXCLUDED_INCIDENT_TYPES.get(f.incident_type_norm, "C-02")
        )
        return RuleSupport(both, both, frozenset({clause}))
    if rule in {"R3_outside_period", "R3_period_unknown"}:
        both = _ids(f.incident_date_id, f.period_id)
        return RuleSupport(both, both, frozenset({"C-01"}))
    if rule == "R3_coverage_unknown":
        return RuleSupport(
            _ids(f.incident_type_id, f.coverage_id, f.period_id),
            _ids(f.incident_type_id, f.coverage_id),
            frozenset({"C-01"}),
        )
    if rule == "R4_missing_evidence":
        # What is present (and therefore what is missing) under C-03.
        present = _ids(f.incident_type_id, f.description_id, f.estimate.amount_id) | images
        return RuleSupport(present, present, frozenset({"C-03"}))
    if rule in {"R5_fraud_review", "R6_human_review"}:
        signal_ids = {i for s in store.fraud.signals for i in parse_signal(s).evidence_ids}
        issue_ids = {i for issue in store.consistency.issues for i in issue_evidence_ids(issue)}
        ids = frozenset(signal_ids | issue_ids)
        clauses = frozenset({"C-01", "C-04"}) if rule == "R5_fraud_review" else frozenset({"C-04"})
        return RuleSupport(ids, ids, clauses)
    if rule == "R7_covered":
        required = _ids(
            f.period_id,
            f.coverage_id,
            f.incident_date_id,
            f.incident_type_id,
            f.estimate.amount_id,
            f.deductible_id,
        )
        return RuleSupport(
            required | damaged | _ids(f.declared_amount_id),
            required,
            frozenset({"C-01", "C-05"}),
            extra_requirements=("a damaged image",),
        )
    if rule == "R7_no_estimate":
        both = _ids(f.incident_type_id, f.coverage_id)
        return RuleSupport(both, both, frozenset({"C-03"}))
    return None


def check_support(decision: Decision | dict, store: EvidenceStore) -> SupportCheck:
    """Check criteria (a) and (b) for one decision."""
    d = decision if isinstance(decision, dict) else decision.model_dump(mode="json")
    f = extract_facts(store)
    rule = d["rule_fired"]
    support = rule_support(rule, store, f)
    if support is None:
        return SupportCheck(d["claim_id"], rule, True, note="fallback decision: no rule-specific evidence")
    citations = set(d["citations"])
    clause_evs = {f.clause_evidence_ids[c] for c in support.clauses if c in f.clause_evidence_ids}
    cited_ev = [c for c in d["citations"] if c.startswith("ev-")]
    unsupported = [c for c in cited_ev if c not in support.supporting and c not in clause_evs]
    missing = sorted(support.required - citations) + sorted(c for c in support.clauses if c not in citations)
    if "a damaged image" in support.extra_requirements and not citations & {
        i.evidence_id for i in f.damaged_images
    }:
        missing.append("a damaged image")
    return SupportCheck(d["claim_id"], rule, not unsupported and not missing, unsupported, missing)
