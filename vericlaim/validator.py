"""Citation validator (BUILD_GUIDE S3b): reject any decision that cannot be traced.

``validate_decision(decision, store, clauses)`` returns a list of violation
messages; an empty list means the decision is valid. It never raises on a bad
decision and never mutates its inputs.

What is checked
---------------
1. **Traceability.** Every id cited at decision level or inside a conclusion
   must be an evidence id in the store, or the id of an *applicable* clause.
   A clause is applicable when it is listed in ``store.clause_ids`` (set by the
   contract agent) *and* exists in ``clauses``. Retrieved-but-not-applicable
   clauses cannot be cited.
2. **Structure.** The decision has at least one citation and one conclusion;
   every conclusion has at least one citation, and all of them also appear in
   ``decision.citations``.
3. **Support rules.** What a citation set must contain, per conclusion kind
   (see ``SUPPORT_RULES``). Real but irrelevant evidence does not count.
   The decision itself must be backed by a conclusion of the matching kind
   (``covered``, ``not_covered``, or ``fraud_review`` for that route).
4. **Routing consistency.** ``covered`` is automatic and has an eligible amount;
   a non-automatic route needs human review (and an automatic one does not);
   ``undetermined`` is never automatic; ``not_covered`` has amount 0 or ``None``;
   a ``covered`` decision cannot leave while the store has open errors.

Evidence families rely on the stable ids of BUILD_GUIDE section 3. Evidence
carrying ``attributes["missing"] is True`` (explicit gap placeholders) never
counts as support for a positive fact.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from vericlaim.schemas import Clause, Decision, EvidenceStore

__all__ = [
    "AMOUNT_EVIDENCE",
    "COVERAGE_TYPE_EVIDENCE",
    "DATE_EVIDENCE",
    "GENERIC_KINDS",
    "SUPPORT_RULES",
    "SupportRule",
    "validate_decision",
]

_CLAUSE_ID = re.compile(r"^C-\d{2,}$")

#: Evidence families (exact ids from BUILD_GUIDE section 3).
AMOUNT_EVIDENCE: frozenset[str] = frozenset({"ev-form-declared-amount", "ev-pdf-estimate-amount"})
DATE_EVIDENCE: frozenset[str] = frozenset({"ev-form-incident-date", "ev-policy-period"})
COVERAGE_TYPE_EVIDENCE: frozenset[str] = frozenset(
    {"ev-form-incident-type", "ev-policy-coverage", "ev-policy-period", "ev-contract-coverage-assessment"}
)

Predicate = Callable[[EvidenceStore, frozenset[str]], bool]


def _is_usable(store: EvidenceStore, evidence_id: str) -> bool:
    ev = store.get(evidence_id)
    return ev is not None and ev.attributes.get("missing") is not True


def _cites_family(family: frozenset[str]) -> Predicate:
    return lambda store, cited: any(i in family and _is_usable(store, i) for i in cited)


def _cites_gap(store: EvidenceStore, cited: frozenset[str]) -> bool:
    return any((ev := store.get(i)) is not None and ev.attributes.get("missing") is True for i in cited)


def _cites_signal_evidence(store: EvidenceStore, cited: frozenset[str]) -> bool:
    signalled = {
        evidence_id
        for signal in store.fraud.signal_details
        if not signal.informational
        for evidence_id in signal.evidence_ids
    }
    return bool(signalled & cited)


def _cites_intake_evidence(store: EvidenceStore, cited: frozenset[str]) -> bool:
    return any(i.startswith("ev-intake-") and store.get(i) is not None for i in cited)


@dataclass(frozen=True)
class SupportRule:
    """What the citations of one conclusion must contain."""

    required_clauses: frozenset[str] = frozenset()
    #: Required only when the clause is applicable to this claim (e.g. C-05 needs a deductible).
    required_if_applicable: frozenset[str] = frozenset()
    any_clauses: frozenset[str] = frozenset()
    evidence: tuple[tuple[str, Predicate], ...] = ()


SUPPORT_RULES: dict[str, SupportRule] = {
    "covered": SupportRule(
        required_clauses=frozenset({"C-01"}),
        required_if_applicable=frozenset({"C-05"}),
        evidence=(
            ("an amount evidence (declared or estimate)", _cites_family(AMOUNT_EVIDENCE)),
            ("a date evidence (incident date or policy period)", _cites_family(DATE_EVIDENCE)),
        ),
    ),
    "not_covered": SupportRule(
        any_clauses=frozenset({"C-02", "C-01"}),
        evidence=(("a coverage or incident-type evidence", _cites_family(COVERAGE_TYPE_EVIDENCE)),),
    ),
    "missing_evidence": SupportRule(
        required_clauses=frozenset({"C-03"}),
        evidence=(("the evidence that records the gap (attributes.missing)", _cites_gap),),
    ),
    "fraud_review": SupportRule(
        required_clauses=frozenset({"C-04"}),
        evidence=(("an evidence referenced by a non-informational fraud signal", _cites_signal_evidence),),
    ),
    "invalid_input": SupportRule(
        evidence=(("the intake validation evidence (ev-intake-...)", _cites_intake_evidence),),
    ),
}

#: Kinds that only need valid citations (no content rule). Any other kind is rejected.
GENERIC_KINDS: frozenset[str] = frozenset({"human_review", "low_confidence", "integrity_issue", "medium_risk"})


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #


def _unmet(
    rule: SupportRule, store: EvidenceStore, cited: frozenset[str], applicable: frozenset[str] = frozenset()
) -> list[str]:
    required = rule.required_clauses | (rule.required_if_applicable & applicable)
    unmet = [f"must cite clause {cid}" for cid in sorted(required - cited)]
    if rule.any_clauses and not rule.any_clauses & cited:
        unmet.append("must cite clause " + " or ".join(sorted(rule.any_clauses)))
    unmet.extend(f"must cite {label}" for label, predicate in rule.evidence if not predicate(store, cited))
    return unmet


def _id_problem(
    cited_id: str, valid_ids: set[str], known_clauses: set[str]
) -> str | None:
    if cited_id in valid_ids:
        return None
    if _CLAUSE_ID.match(cited_id):
        if cited_id in known_clauses:
            return f"clause {cited_id} is not applicable to this claim"
        return f"clause {cited_id} does not exist in the contract"
    return f"evidence id {cited_id!r} is not in the evidence store"


def validate_decision(decision: Decision, store: EvidenceStore, clauses: list[Clause]) -> list[str]:
    """Return the list of violations (``[]`` means the decision is valid)."""
    violations: list[str] = []

    known_clauses = {c.clause_id for c in clauses}
    applicable = known_clauses & set(store.clause_ids)
    valid_ids = store.ids() | applicable

    if decision.claim_id != store.claim_id:
        violations.append(f"decision is for claim {decision.claim_id!r} but the store is for {store.claim_id!r}")

    # 1. Traceability of every cited id.
    for cited_id in decision.citations:
        if (problem := _id_problem(cited_id, valid_ids, known_clauses)) is not None:
            violations.append(f"decision.citations: {problem}")
    for index, conclusion in enumerate(decision.reasoning):
        for cited_id in conclusion.citations:
            if (problem := _id_problem(cited_id, valid_ids, known_clauses)) is not None:
                violations.append(f"reasoning[{index}] ({conclusion.kind}): {problem}")

    # 2. Structure.
    if not decision.citations:
        violations.append("decision.citations: the decision cites nothing")
    if not decision.reasoning:
        violations.append("reasoning: the decision has no conclusion")
    top_level = set(decision.citations)

    # 3. Support rules per conclusion.
    for index, conclusion in enumerate(decision.reasoning):
        where = f"reasoning[{index}] ({conclusion.kind})"
        if not conclusion.citations:
            violations.append(f"{where}: conclusion has no citation")
        outside = [c for c in conclusion.citations if c not in top_level]
        if outside:
            violations.append(f"{where}: citations {outside} are missing from decision.citations")

        rule = SUPPORT_RULES.get(conclusion.kind)
        if rule is not None:
            cited_valid = frozenset(c for c in conclusion.citations if c in valid_ids)
            violations.extend(f"{where}: unsupported conclusion, {m}" for m in _unmet(rule, store, cited_valid, frozenset(applicable)))
        elif conclusion.kind not in GENERIC_KINDS:
            violations.append(f"{where}: unknown conclusion kind {conclusion.kind!r}")

    kinds = {c.kind for c in decision.reasoning}
    if decision.decision == "covered" and "covered" not in kinds:
        violations.append("decision 'covered' is not backed by a 'covered' conclusion")
    if decision.decision == "not_covered" and "not_covered" not in kinds:
        violations.append("decision 'not_covered' is not backed by a 'not_covered' conclusion")
    if decision.route == "fraud_review" and "fraud_review" not in kinds:
        violations.append("route 'fraud_review' is not backed by a 'fraud_review' conclusion")

    # 4. Routing consistency.
    if decision.decision == "covered":
        if decision.route != "automatic":
            violations.append(f"decision 'covered' must use route 'automatic', not {decision.route!r}")
        if decision.eligible_amount_eur is None:
            violations.append("decision 'covered' needs an eligible_amount_eur")
        if store.errors:
            states = sorted({e.state.value for e in store.errors})
            violations.append(f"decision 'covered' cannot be issued while the store has open errors {states}")
    if decision.decision == "undetermined" and decision.route == "automatic":
        violations.append("decision 'undetermined' cannot use route 'automatic'")
    if decision.route != "automatic" and not decision.needs_human_review:
        violations.append(f"route {decision.route!r} requires needs_human_review=true")
    if decision.route == "automatic" and decision.needs_human_review:
        violations.append("route 'automatic' contradicts needs_human_review=true")
    if decision.decision == "not_covered" and decision.eligible_amount_eur not in (None, 0):
        violations.append("decision 'not_covered' must have eligible_amount_eur 0 or null")

    return violations