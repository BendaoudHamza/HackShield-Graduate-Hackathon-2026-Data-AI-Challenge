"""Typed citation-support validator (Task 06).

A decision is only accepted when every citation is real AND relevant:

* existence: each ``ev-*`` id is in the EvidenceStore, each ``C-xx`` id is a
  contract clause (a fabricated ``ev-fake-999`` or ``C-99`` is rejected);
* typed support: each explanation statement carries the citations its kind
  requires (``amount`` -> estimate amount + deductible + C-05, ``chronology``
  -> incident date + estimate date + C-04, ``exclusion`` -> incident type +
  C-02...), and nothing outside what that kind may cite (a real but irrelevant
  id such as ``ev-form-reported-by`` on an ``amount`` statement is rejected);
* the cited facts say what the statement says (the eligible amount is the
  cited estimate minus the cited deductible, the cited estimate date really
  precedes the cited incident date...);
* the decision's ``citations`` list is exactly the ids its statements use.

Pure functions of the decision and the store: no file, network or model access.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from datetime import date

from vericlaim.consistency import _ESTIMATE_AMOUNT, _ESTIMATE_DATE, _attribute, _date_value, _number_value
from vericlaim.contract.coverage import (
    CLAUSE_COLLISION,
    CLAUSE_DEDUCTIBLE,
    CLAUSE_EVIDENCE,
    CLAUSE_FRAUD_REVIEW,
    CLAUSE_MECHANICAL_EXCLUSION,
    DOCUMENT,
    EXCLUSIONS,
    GUARANTEE_CLAUSE,
    REQUIRED_GUARANTEE,
)
from vericlaim.models.decision import (
    CLAUSE_ID_PATTERN,
    CitationProblem,
    CitationProblemCode,
    CoverageDecision,
    Decision,
    ExplanationStatement,
    Route,
    StatementKind,
)
from vericlaim.models.evidence import EvidenceStatus, EvidenceStore, SourceType

# Clauses the deterministic rules know. A caller may pass the parsed contract's ids instead.
RULE_CLAUSES = frozenset({CLAUSE_COLLISION, CLAUSE_MECHANICAL_EXCLUSION, CLAUSE_EVIDENCE,
                          CLAUSE_FRAUD_REVIEW, CLAUSE_DEDUCTIBLE})
KEY_CONFIDENCE_MIN = 0.70  # below this, a key fact needs a human look (precedence rule 6)
AMOUNT_TOLERANCE_EUR = 0.01

INCIDENT_DATE = "ev-form-incident-date"
INCIDENT_TYPE = "ev-form-incident-type"
POLICY_FROM = "ev-policy-effective-from"
POLICY_TO = "ev-policy-effective-to"
POLICY_COVERAGE = "ev-policy-coverage"
POLICY_DEDUCTIBLE = "ev-policy-deductible"
CONTRACT_EVIDENCE = re.compile(r"ev-contract-(c-\d{2})")

_ISSUE_LINE = re.compile(r"\[(minor|material)\]\s+(.+?)\s+\[([a-z0-9, -]+)\]")
_SIGNAL_LINE = re.compile(r"([a-z0-9_]+) \(\+([0-9.]+)\): (.+?) \[([a-z0-9, -]+)\]")


# --- the store's fraud and consistency blocks, read back ------------------------------------------

@dataclass(frozen=True)
class StoreIssue:
    """One line of ``store.consistency.issues`` (``[severity] description [id, id]``)."""

    severity: str
    description: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class StoreSignal:
    """One line of ``store.fraud.signals`` (``name (+weight): description [id, id]``)."""

    name: str
    weight: float
    description: str
    evidence_ids: tuple[str, ...]


def _ids(text: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in text.split(",") if part.strip())


def parse_issue(line: str) -> StoreIssue | None:
    match = _ISSUE_LINE.fullmatch(line.strip())
    return StoreIssue(match[1], match[2], _ids(match[3])) if match else None


def parse_signal(line: str) -> StoreSignal | None:
    match = _SIGNAL_LINE.fullmatch(line.strip())
    return StoreSignal(match[1], float(match[2]), match[3], _ids(match[4])) if match else None


def store_issues(store: EvidenceStore) -> list[StoreIssue]:
    return [issue for line in store.consistency.issues if (issue := parse_issue(line)) is not None]


def store_signals(store: EvidenceStore) -> list[StoreSignal]:
    return [signal for line in store.fraud.signals if (signal := parse_signal(line)) is not None]


def known_clause_ids(store: EvidenceStore, contract_clauses: Collection[str] | None = None) -> frozenset[str]:
    """Clause ids a decision may cite: the contract's (or the rules' clauses) plus clause evidences in the store."""
    in_store = {match[1].upper() for e in store.evidences if (match := CONTRACT_EVIDENCE.fullmatch(e.evidence_id))}
    return frozenset(contract_clauses if contract_clauses is not None else RULE_CLAUSES) | in_store


# --- support rules per statement kind -------------------------------------------------------------

@dataclass(frozen=True)
class Need:
    """One citation a statement kind requires (any id matching ``accepts``)."""

    label: str
    accepts: Callable[[str], bool]


def _exact(evidence_id: str) -> Need:
    return Need(evidence_id, lambda cite: cite == evidence_id)


def _pattern(label: str, pattern: re.Pattern[str]) -> Need:
    return Need(label, lambda cite: pattern.fullmatch(cite) is not None)


def _clause(clause_id: str) -> Need:
    return Need(clause_id, lambda cite: cite == clause_id)


@dataclass(frozen=True)
class SupportRule:
    required: tuple[Need, ...]
    clauses: frozenset[str]  # clauses this kind may cite (required ones included)
    relevant: Callable[[str, EvidenceStore], bool]  # may this ev-* id support this kind?
    min_evidence: int = 0  # at least this many relevant ev-* ids


def _among(*ids: str, patterns: tuple[re.Pattern[str], ...] = ()) -> Callable[[str, EvidenceStore], bool]:
    allowed = set(ids)
    return lambda cite, _store: cite in allowed or any(p.fullmatch(cite) for p in patterns)


def _gap_evidence(cite: str, store: EvidenceStore) -> bool:
    evidence = store.get(cite)
    if evidence is None:
        return False
    return (evidence.status != EvidenceStatus.OK or cite.startswith("ev-form-missing-")
            or DOCUMENT.fullmatch(cite) is not None or _ESTIMATE_AMOUNT.fullmatch(cite) is not None
            or _ESTIMATE_DATE.fullmatch(cite) is not None)


def _low_confidence(cite: str, store: EvidenceStore) -> bool:
    evidence = store.get(cite)
    return evidence is not None and (evidence.confidence < KEY_CONFIDENCE_MIN
                                     or evidence.status == EvidenceStatus.LOW_QUALITY)


def _signal_evidence(cite: str, store: EvidenceStore) -> bool:
    return any(cite in signal.evidence_ids for signal in store_signals(store))


def _issue_evidence(cite: str, store: EvidenceStore) -> bool:
    return any(cite in issue.evidence_ids for issue in store_issues(store)) or _signal_evidence(cite, store)


def _coverage_fact(cite: str, store: EvidenceStore) -> bool:
    evidence = store.get(cite)
    return (cite.startswith(("ev-policy-", "ev-form-incident-", "ev-form-missing-"))
            or DOCUMENT.fullmatch(cite) is not None or _ESTIMATE_AMOUNT.fullmatch(cite) is not None
            or (evidence is not None and evidence.source_type == SourceType.IMAGE
                and evidence.status == EvidenceStatus.SKIPPED))


ESTIMATE_AMOUNT_NEED = _pattern("ev-pdf-estimate-amount", _ESTIMATE_AMOUNT)
ESTIMATE_DATE_NEED = _pattern("ev-pdf-estimate-date", _ESTIMATE_DATE)

SUPPORT_RULES: dict[StatementKind, SupportRule] = {
    StatementKind.COVERAGE: SupportRule(
        (_clause(CLAUSE_COLLISION), _exact(INCIDENT_DATE), _exact(POLICY_FROM), _exact(POLICY_TO)),
        frozenset({CLAUSE_COLLISION}),
        _among(INCIDENT_DATE, POLICY_FROM, POLICY_TO, INCIDENT_TYPE, POLICY_COVERAGE, "ev-policy-reference")),
    StatementKind.GUARANTEE: SupportRule(
        (_clause(CLAUSE_COLLISION), _exact(INCIDENT_TYPE), _exact(POLICY_COVERAGE)),
        frozenset({CLAUSE_COLLISION}),
        _among(INCIDENT_TYPE, POLICY_COVERAGE, "ev-policy-reference", "ev-policy-product")),
    StatementKind.EXCLUSION: SupportRule(
        (_clause(CLAUSE_MECHANICAL_EXCLUSION), _exact(INCIDENT_TYPE)),
        frozenset({CLAUSE_MECHANICAL_EXCLUSION}),
        _among(INCIDENT_TYPE, "ev-form-description", POLICY_COVERAGE)),
    StatementKind.EVIDENCE_GAP: SupportRule(
        (_clause(CLAUSE_EVIDENCE),), frozenset({CLAUSE_EVIDENCE}), _gap_evidence, min_evidence=1),
    StatementKind.CHRONOLOGY: SupportRule(
        (_clause(CLAUSE_FRAUD_REVIEW), _exact(INCIDENT_DATE), ESTIMATE_DATE_NEED),
        frozenset({CLAUSE_FRAUD_REVIEW}), _among(INCIDENT_DATE, patterns=(_ESTIMATE_DATE,))),
    StatementKind.DISCREPANCY: SupportRule(
        (_clause(CLAUSE_FRAUD_REVIEW),), frozenset({CLAUSE_FRAUD_REVIEW}), _issue_evidence, min_evidence=1),
    StatementKind.FRAUD_RISK: SupportRule(
        (_clause(CLAUSE_FRAUD_REVIEW),), frozenset({CLAUSE_FRAUD_REVIEW}), _signal_evidence, min_evidence=1),
    StatementKind.AMBIGUITY: SupportRule((), frozenset(), _issue_evidence, min_evidence=1),
    StatementKind.LOW_CONFIDENCE: SupportRule((), frozenset(), _low_confidence, min_evidence=1),
    StatementKind.UNVERIFIED: SupportRule((), frozenset({CLAUSE_COLLISION}), _coverage_fact, min_evidence=1),
    StatementKind.AMOUNT: SupportRule(
        (_clause(CLAUSE_DEDUCTIBLE), ESTIMATE_AMOUNT_NEED, _exact(POLICY_DEDUCTIBLE)),
        frozenset({CLAUSE_DEDUCTIBLE}), _among(POLICY_DEDUCTIBLE, patterns=(_ESTIMATE_AMOUNT,))),
}

# Statement kinds a decision needs, by outcome. ``None`` = no requirement.
_FRAUD_REVIEW_KINDS = {StatementKind.CHRONOLOGY, StatementKind.DISCREPANCY, StatementKind.FRAUD_RISK}
_HUMAN_REVIEW_KINDS = {StatementKind.EVIDENCE_GAP, StatementKind.AMBIGUITY, StatementKind.LOW_CONFIDENCE,
                       StatementKind.UNVERIFIED, StatementKind.FRAUD_RISK, StatementKind.DISCREPANCY}
_NOT_COVERED_KINDS = {StatementKind.EXCLUSION, StatementKind.GUARANTEE, StatementKind.COVERAGE}


# --- the report -----------------------------------------------------------------------------------

@dataclass
class CitationReport:
    problems: list[CitationProblem] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.problems

    def codes(self) -> set[CitationProblemCode]:
        return {p.code for p in self.problems}

    def add(self, code: CitationProblemCode, message: str, citation: str | None = None,
            statement_index: int | None = None) -> None:
        problem = CitationProblem(code=code, message=message, citation=citation, statement_index=statement_index)
        if problem not in self.problems:
            self.problems.append(problem)


def _is_clause(cite: str) -> bool:
    return re.fullmatch(CLAUSE_ID_PATTERN, cite) is not None


def _check_exists(cites: Iterable[str], store: EvidenceStore, clauses: frozenset[str], report: CitationReport,
                  index: int | None) -> set[str]:
    """Report fabricated ids; return the cites that exist."""
    real = set()
    for cite in cites:
        if _is_clause(cite):
            if cite not in clauses:
                report.add(CitationProblemCode.UNKNOWN_CLAUSE, f"{cite} is not a clause of the contract", cite, index)
                continue
        elif store.get(cite) is None:
            report.add(CitationProblemCode.UNKNOWN_EVIDENCE, f"{cite} is not in the EvidenceStore", cite, index)
            continue
        real.add(cite)
    return real


def _clause_of(cite: str) -> str | None:
    if _is_clause(cite):
        return cite
    match = CONTRACT_EVIDENCE.fullmatch(cite)
    return match[1].upper() if match else None


def _values(store: EvidenceStore, cites: Iterable[str], accepts: Callable[[str], bool], key: str,
            reader: Callable) -> list:
    """The usable values under ``key`` of the cited evidences ``accepts`` selects."""
    return [value for cite in cites if accepts(cite) and (value := reader(store.get(cite), key)) is not None]


def _check_facts(statement: ExplanationStatement, index: int, decision: Decision, store: EvidenceStore,
                 report: CitationReport) -> None:
    """Do the cited facts show what the statement (and the decision) say?"""
    cites = statement.cites
    kind = statement.kind

    def fail(message: str) -> None:
        report.add(CitationProblemCode.CONTRADICTED, message, None, index)

    if kind == StatementKind.COVERAGE:
        incident = _date_value(store.get(INCIDENT_DATE), "incident_date")
        start = _date_value(store.get(POLICY_FROM), "effective_from")
        end = _date_value(store.get(POLICY_TO), "effective_to")
        if None in (incident, start, end):
            fail("the cited incident date or policy dates are not usable")
            return
        active = start <= incident <= end
        if decision.decision == CoverageDecision.COVERED and not active:
            fail(f"a covered decision cites an incident date {incident} outside the policy period {start} to {end}")
        if decision.decision == CoverageDecision.NOT_COVERED and active and not any(
                s.kind in (StatementKind.EXCLUSION, StatementKind.GUARANTEE) for s in decision.reasoning):
            fail(f"the incident date {incident} is inside the policy period {start} to {end}")
    elif kind == StatementKind.CHRONOLOGY:
        incident = _date_value(store.get(INCIDENT_DATE), "incident_date")
        estimates: list[date] = _values(store, cites, ESTIMATE_DATE_NEED.accepts, "estimate_date", _date_value)
        if incident is None or not estimates or not any(d < incident for d in estimates):
            fail("the cited estimate date does not precede the cited incident date")
    elif kind == StatementKind.EXCLUSION:
        incident_type = _attribute(store.get(INCIDENT_TYPE), "incident_type")
        if incident_type not in EXCLUSIONS:
            fail(f"incident type {incident_type!r} is not excluded by the contract")
    elif kind == StatementKind.GUARANTEE:
        incident_type = _attribute(store.get(INCIDENT_TYPE), "incident_type")
        guarantees = _attribute(store.get(POLICY_COVERAGE), "coverage")
        needed = REQUIRED_GUARANTEE.get(incident_type, incident_type)
        if needed not in GUARANTEE_CLAUSE or not isinstance(guarantees, list) or needed in guarantees:
            fail("the cited policy guarantees do not show a missing guarantee for this incident type")
    elif kind == StatementKind.AMOUNT and decision.decision == CoverageDecision.COVERED:
        amounts = set(_values(store, cites, ESTIMATE_AMOUNT_NEED.accepts, "amount_eur", _number_value))
        deductible = _number_value(store.get(POLICY_DEDUCTIBLE), "deductible_eur")
        if len(amounts) != 1 or deductible is None:
            fail("the cited estimate amount or deductible is not a single usable value")
        elif decision.eligible_amount_eur is None or abs(
                decision.eligible_amount_eur - max(0.0, amounts.pop() - deductible)) > AMOUNT_TOLERANCE_EUR:
            fail("the eligible amount is not the cited estimate minus the cited deductible")


def _check_statement(statement: ExplanationStatement, index: int, decision: Decision, store: EvidenceStore,
                     clauses: frozenset[str], report: CitationReport) -> None:
    rule = SUPPORT_RULES[statement.kind]
    real = _check_exists(statement.cites, store, clauses, report, index)
    relevant_evidence = 0
    for cite in statement.cites:
        if cite not in real:
            continue
        clause = _clause_of(cite)
        if clause is not None:
            ok = clause in rule.clauses
        else:
            ok = rule.relevant(cite, store)
            relevant_evidence += ok
        if not ok:
            report.add(CitationProblemCode.IRRELEVANT,
                       f"{cite} does not support a '{statement.kind}' statement", cite, index)
    for need in rule.required:
        if not any(need.accepts(cite) for cite in real):
            report.add(CitationProblemCode.MISSING_SUPPORT,
                       f"a '{statement.kind}' statement must cite {need.label}", need.label, index)
    if relevant_evidence < rule.min_evidence:
        report.add(CitationProblemCode.MISSING_SUPPORT,
                   f"a '{statement.kind}' statement must cite at least {rule.min_evidence} supporting evidence(s)",
                   None, index)
    if statement.kind in (StatementKind.DISCREPANCY, StatementKind.AMBIGUITY):
        _check_same_conflict(statement, index, store, report)
    if all(p.statement_index != index for p in report.problems):  # facts only once the citations hold
        _check_facts(statement, index, decision, store, report)


def _check_same_conflict(statement: ExplanationStatement, index: int, store: EvidenceStore,
                         report: CitationReport) -> None:
    """A conflict statement cites ids recorded together in one consistency issue or fraud signal."""
    cited = {c for c in statement.cites if not _is_clause(c) and _clause_of(c) is None}
    groups = [set(i.evidence_ids) for i in store_issues(store)] + [set(s.evidence_ids) for s in store_signals(store)]
    if cited and not any(cited <= group and len(cited) >= min(2, len(group)) for group in groups):
        report.add(CitationProblemCode.IRRELEVANT,
                   "the cited ids are not recorded together in one consistency issue or fraud signal", None, index)


def validate_citations(decision: Decision, store: EvidenceStore,
                       contract_clauses: Collection[str] | None = None) -> CitationReport:
    """Check that the decision's citations exist and support its statements and outcome."""
    report = CitationReport()
    clauses = known_clause_ids(store, contract_clauses)
    if decision.claim_id != store.claim_id:
        report.add(CitationProblemCode.CONTRADICTED,
                   f"decision for {decision.claim_id} checked against the store of {store.claim_id}")

    for index, statement in enumerate(decision.reasoning):
        _check_statement(statement, index, decision, store, clauses, report)

    real_top = _check_exists(decision.citations, store, clauses, report, None)
    explained = {cite for statement in decision.reasoning for cite in statement.cites}
    for cite in decision.citations:
        if cite in real_top and cite not in explained:
            report.add(CitationProblemCode.NOT_EXPLAINED,
                       f"{cite} is cited by the decision but supports none of its statements", cite)
    for index, statement in enumerate(decision.reasoning):
        for cite in statement.cites:
            if cite not in decision.citations:
                report.add(CitationProblemCode.NOT_LISTED,
                           f"{cite} supports a statement but is missing from the decision's citations", cite, index)

    _check_outcome(decision, report)
    return report


def _check_outcome(decision: Decision, report: CitationReport) -> None:
    """The decision has the statement kinds its outcome needs (a covered decision explains its amount...)."""
    if not decision.reasoning:
        report.add(CitationProblemCode.INCOMPLETE_DECISION, "the decision has no structured explanation")
        return
    kinds = {statement.kind for statement in decision.reasoning}
    needs: list[tuple[set[StatementKind], str]] = []
    if decision.decision == CoverageDecision.COVERED:
        needs += [({StatementKind.COVERAGE}, "a covered decision needs a 'coverage' statement"),
                  ({StatementKind.AMOUNT}, "a covered decision needs an 'amount' statement")]
        if decision.eligible_amount_eur is None:
            report.add(CitationProblemCode.INCOMPLETE_DECISION, "a covered decision needs an eligible amount")
    if decision.decision == CoverageDecision.NOT_COVERED:
        needs.append((_NOT_COVERED_KINDS, "a not_covered decision needs an exclusion, guarantee or coverage statement"))
    if decision.route == Route.FRAUD_REVIEW:
        needs.append((_FRAUD_REVIEW_KINDS,
                      "a fraud_review route needs a chronology, discrepancy or fraud_risk statement"))
    if decision.route == Route.HUMAN_REVIEW:
        needs.append((_HUMAN_REVIEW_KINDS, "a human_review route needs a statement giving the review reason"))
    for allowed, message in needs:
        if not kinds & allowed:
            report.add(CitationProblemCode.INCOMPLETE_DECISION, message)
