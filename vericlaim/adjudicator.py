"""Blind adjudicator (Task 06): one EvidenceStore in, one Decision out.

The adjudicator is a pure function of the EvidenceStore. It never opens a claim
file, an attachment, the contract or the network (this module imports no file
or network library), so its decision can only rest on facts recorded in the
store, each of which it cites. It never branches on the claim id.

Precedence (first match wins):

1. ``invalid_input`` reported by intake, or a provisional store (fraud or
   consistency not analysed yet): refuse, never decide on placeholder values.
2. Exclusion (C-02): ``not_covered``, ``automatic``, fraud risk ``low``.
3. The contract does not cover the incident (outside the policy dates, or the
   policy lacks the required guarantee): ``not_covered``, ``automatic``, C-01.
   Material conflicts and a medium/high fraud band are still explained (C-04)
   so the reported ``fraud_risk`` is never left unexplained.
4. Required evidence missing or unreadable (C-03): ``undetermined``,
   ``human_review``, fraud risk ``unknown``.
5. Fraud ``high`` (score >= 0.60) or a material inconsistency (C-04, e.g. a
   backdated estimate even at score 0.35): ``undetermined``, ``fraud_review``,
   citing C-01 and C-04. Signals are reasons for review, never proof of fraud.
6. Fraud ``medium``, ``ambiguous`` consistency, a key fact read with confidence
   below 0.70, or a coverage condition the store cannot establish:
   ``undetermined``, ``human_review``.
7. Otherwise ``covered``, ``automatic``, eligible amount
   ``max(0, estimate - deductible)``, citing C-01, C-05 and the evidence ids.

Every decision carries a structured explanation (``Decision.reasoning``: one
``{statement, kind, cites}`` per reason). ``decide`` then runs the typed
citation validator (``vericlaim.citations``) and turns a decision with an
invalid citation into a ``RejectedDecision`` (error state ``citation_invalid``).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from vericlaim.citations import (
    INCIDENT_DATE,
    INCIDENT_TYPE,
    KEY_CONFIDENCE_MIN,
    POLICY_COVERAGE,
    POLICY_DEDUCTIBLE,
    POLICY_FROM,
    POLICY_TO,
    CitationReport,
    StoreIssue,
    StoreSignal,
    parse_issue,
    parse_signal,
    validate_citations,
)
from vericlaim.consistency import (
    _ESTIMATE_AMOUNT,
    _ESTIMATE_DATE,
    _ESTIMATE_ZONES,
    _attribute,
    _date_value,
    _number_value,
    _usable,
)
from vericlaim.contract.coverage import (
    CLAUSE_COLLISION,
    CLAUSE_DEDUCTIBLE,
    CLAUSE_EVIDENCE,
    CLAUSE_FRAUD_REVIEW,
    CLAUSE_MECHANICAL_EXCLUSION,
    EXCLUSIONS,
    REQUIRED_GUARANTEE,
    CoverageAssessment,
    assess,
)
from vericlaim.fraud import THRESHOLD_HIGH, THRESHOLD_MEDIUM, _required_evidence_unavailable
from vericlaim.models.decision import (
    CoverageDecision,
    Decision,
    ErrorState,
    ExplanationStatement,
    FraudRisk,
    Outcome,
    RejectedDecision,
    ReviewReason,
    Route,
    StatementKind,
)
from vericlaim.models.evidence import ConsistencyStatus, EvidenceStatus, EvidenceStore, SourceType, is_provisional

NOT_PROOF = "a signal for review, not proof of fraud"


class AdjudicationRefused(ValueError):
    """The store cannot be adjudicated (precedence rule 1, or an unreadable assessment block)."""

    def __init__(self, reason: str, error_state: ErrorState | None = None):
        self.reason = reason
        self.error_state = error_state
        super().__init__(reason)


class ProvisionalStoreError(AdjudicationRefused):
    """Fraud or consistency is still a ``not_assessed`` placeholder."""


def fraud_band(score: float) -> FraudRisk:
    """Score band: low < 0.30 <= medium < 0.60 <= high (thresholds from ``vericlaim.fraud``)."""
    if score >= THRESHOLD_HIGH:
        return FraudRisk.HIGH
    if score >= THRESHOLD_MEDIUM:
        return FraudRisk.MEDIUM
    return FraudRisk.LOW


def _fmt(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


@dataclass
class _Facts:
    """What the adjudicator reads from the store, parsed once."""

    store: EvidenceStore
    coverage: CoverageAssessment
    issues: list[StoreIssue]
    signals: list[StoreSignal]

    @classmethod
    def read(cls, store: EvidenceStore) -> _Facts:
        issues, signals = [], []
        for line in store.consistency.issues:
            if (issue := parse_issue(line)) is None:
                raise AdjudicationRefused(f"unreadable consistency issue: {line!r}")
            issues.append(issue)
        for line in store.fraud.signals:
            if (signal := parse_signal(line)) is None:
                raise AdjudicationRefused(f"unreadable fraud signal: {line!r}")
            signals.append(signal)
        status = store.consistency.status
        if status != ConsistencyStatus.CONSISTENT and not issues:
            raise AdjudicationRefused(f"consistency status '{status}' names no issue")
        if status == ConsistencyStatus.INCONSISTENT and not any(i.severity == "material" for i in issues):
            raise AdjudicationRefused("consistency status 'inconsistent' names no material issue")
        if fraud_band(store.fraud.score) != FraudRisk.LOW and not any(s.evidence_ids for s in signals):
            raise AdjudicationRefused(f"fraud score {store.fraud.score} names no signal")
        return cls(store, assess(store), issues, signals)

    @property
    def result(self):
        return self.coverage.result

    def value(self, evidence_id: str, key: str):
        return _attribute(self.store.get(evidence_id), key)

    def present(self, *ids: str) -> list[str]:
        return [i for i in ids if self.store.get(i) is not None]

    def estimate_amounts(self) -> list[tuple[str, float]]:
        return [(e.evidence_id, value) for e in self.store.evidences
                if _ESTIMATE_AMOUNT.fullmatch(e.evidence_id)
                and (value := _number_value(e, "amount_eur")) is not None]

    def evidence_gap(self) -> list[str] | None:
        """Ids documenting missing or unreadable required evidence, or ``None`` when there is no gap."""
        basis = self.coverage.bases.get(CLAUSE_EVIDENCE)
        if basis is not None and basis.evidence_ids:
            return list(basis.evidence_ids)
        if basis is not None or _required_evidence_unavailable(self.store):
            unusable = (EvidenceStatus.MISSING, EvidenceStatus.EXTRACTION_FAILED)
            return [e.evidence_id for e in self.store.evidences if e.status in unusable]
        return None


class _Reasons:
    """Collects explanation statements; cites keep their order, without duplicates."""

    def __init__(self) -> None:
        self.statements: list[ExplanationStatement] = []

    def add(self, kind: StatementKind, text: str, *cites: str) -> None:
        unique = list(dict.fromkeys(c for c in cites if c))
        self.statements.append(ExplanationStatement(statement=text, kind=kind, cites=unique))

    def citations(self) -> list[str]:
        return list(dict.fromkeys(c for s in self.statements for c in s.cites))


# --- statements -----------------------------------------------------------------------------------

def _coverage_statement(facts: _Facts, reasons: _Reasons, *, inside: bool) -> bool:
    """C-01 against the policy period. Returns False when the dates are not all usable."""
    incident = _date_value(facts.store.get(INCIDENT_DATE), "incident_date")
    start = _date_value(facts.store.get(POLICY_FROM), "effective_from")
    end = _date_value(facts.store.get(POLICY_TO), "effective_to")
    if None in (incident, start, end):
        return False
    if inside:
        incident_type = facts.value(INCIDENT_TYPE, "incident_type")
        guarantee = REQUIRED_GUARANTEE.get(incident_type, incident_type)
        reasons.add(StatementKind.COVERAGE,
                    f"The incident on {incident} is within the policy period {start} to {end}, and the "
                    f"policy lists the {guarantee} guarantee for a '{incident_type}' claim (C-01).",
                    CLAUSE_COLLISION, INCIDENT_DATE, POLICY_FROM, POLICY_TO,
                    *facts.present(INCIDENT_TYPE, POLICY_COVERAGE))
    else:
        reasons.add(StatementKind.COVERAGE,
                    f"The incident on {incident} is outside the policy period {start} to {end}, so the "
                    "collision cover does not apply (C-01).",
                    CLAUSE_COLLISION, INCIDENT_DATE, POLICY_FROM, POLICY_TO)
    return True


def _conflict_statement(issue: StoreIssue, reasons: _Reasons) -> None:
    ids = issue.evidence_ids
    if len(ids) == 2 and ids[0] == INCIDENT_DATE and _ESTIMATE_DATE.fullmatch(ids[1]):
        reasons.add(StatementKind.CHRONOLOGY, f"{issue.description} This chronology conflict is {NOT_PROOF} (C-04).",
                    CLAUSE_FRAUD_REVIEW, *ids)
    else:
        reasons.add(StatementKind.DISCREPANCY, f"{issue.description} This conflict is {NOT_PROOF} (C-04).",
                    CLAUSE_FRAUD_REVIEW, *ids)


def _fraud_statement(facts: _Facts, reasons: _Reasons, band: FraudRisk, *, reviewed: bool = True) -> None:
    names = ", ".join(s.name for s in facts.signals)
    ids = [i for s in facts.signals for i in s.evidence_ids]
    outcome = ("an investigator reviews the claim" if reviewed
               else "they are recorded for transparency and do not change the contract refusal")
    reasons.add(StatementKind.FRAUD_RISK,
                f"Fraud score {facts.store.fraud.score:.2f} ({band}) from {len(facts.signals)} signal(s): {names}. "
                f"Each is {NOT_PROOF}; {outcome} (C-04).",
                CLAUSE_FRAUD_REVIEW, *ids)


def _refusal_signals(facts: _Facts, reasons: _Reasons, risk: FraudRisk) -> None:
    """Rule 3 keeps its automatic refusal but still explains the material conflicts and the fraud band it reports."""
    for issue in (i for i in facts.issues if i.severity == "material"):
        _conflict_statement(issue, reasons)
    if risk in (FraudRisk.MEDIUM, FraudRisk.HIGH):
        _fraud_statement(facts, reasons, risk, reviewed=False)


def _key_evidence_ids(facts: _Facts) -> list[str]:
    ids = [INCIDENT_DATE, INCIDENT_TYPE, POLICY_FROM, POLICY_TO, POLICY_COVERAGE, POLICY_DEDUCTIBLE]
    ids += [e.evidence_id for e in facts.store.evidences
            if (_ESTIMATE_AMOUNT.fullmatch(e.evidence_id) or _ESTIMATE_DATE.fullmatch(e.evidence_id)
                or _ESTIMATE_ZONES.fullmatch(e.evidence_id))]
    return facts.present(*ids)


def _low_confidence(facts: _Facts) -> list[str]:
    low = []
    for evidence_id in _key_evidence_ids(facts):
        evidence = facts.store.get(evidence_id)
        if _usable(evidence) and (evidence.confidence < KEY_CONFIDENCE_MIN
                                  or evidence.status == EvidenceStatus.LOW_QUALITY):
            low.append(evidence_id)
    return low


# The single ``review_reason`` of a rule-6 decision, when several triggers fire.
_REVIEW_PRIORITY = [ReviewReason.FRAUD_SIGNALS, ReviewReason.MISSING_EVIDENCE, ReviewReason.CONTRADICTION,
                    ReviewReason.LOW_CONFIDENCE]


def _minor_issue_reason(store: EvidenceStore, issue: StoreIssue) -> ReviewReason:
    """A minor issue on one evidence is about its quality; between two facts, it is a contradiction."""
    if len(issue.evidence_ids) == 1 and (evidence := store.get(issue.evidence_ids[0])) is not None:
        if evidence.status in (EvidenceStatus.MISSING, EvidenceStatus.EXTRACTION_FAILED):
            return ReviewReason.MISSING_EVIDENCE
        if evidence.status == EvidenceStatus.LOW_QUALITY:
            return ReviewReason.LOW_CONFIDENCE
    return ReviewReason.CONTRADICTION


def _unverified(facts: _Facts) -> list[tuple[str, list[str]]]:
    """Coverage conditions the store cannot establish: (reason, ids documenting it)."""
    result = facts.result
    store = facts.store
    gaps: list[tuple[str, list[str]]] = []
    if not result.policy_found:
        gaps.append(("The policy is not in the policy registry, so its period and guarantees cannot be checked.",
                     facts.present("ev-policy-reference", "ev-policy-missing-effective-period")))
    elif result.policy_active_on_incident_date is None:
        gaps.append(("The incident date or the policy effective dates are unavailable.",
                     facts.present(INCIDENT_DATE, POLICY_FROM, POLICY_TO, "ev-form-missing-incident-date",
                                   "ev-policy-missing-effective-period")))
    incident_type = facts.value(INCIDENT_TYPE, "incident_type")
    if incident_type is None:
        gaps.append(("The incident type is not stated, so the required guarantee cannot be checked.",
                     facts.present("ev-form-missing-incident-type", INCIDENT_TYPE)))
    elif CLAUSE_COLLISION not in result.applicable_clauses:
        gaps.append((f"No contract clause decides automatically on a '{incident_type}' claim.",
                     facts.present(INCIDENT_TYPE, POLICY_COVERAGE)))
    elif result.policy_found and result.guarantee_present is None:
        gaps.append(("The policy guarantees are unavailable or not machine-readable.",
                     facts.present(POLICY_COVERAGE, INCIDENT_TYPE)))
    if result.policy_found and result.deductible_eur is None:
        gaps.append(("The policy deductible is unavailable, so the eligible amount cannot be computed.",
                     facts.present(POLICY_DEDUCTIBLE, "ev-policy-reference")))
    amounts = facts.estimate_amounts()
    if len({value for _, value in amounts}) != 1:
        ids = [e.evidence_id for e in store.evidences if _ESTIMATE_AMOUNT.fullmatch(e.evidence_id)]
        reason = ("The estimate amounts disagree, so the eligible amount cannot be computed." if amounts else
                  "No usable repair estimate amount is recorded, so the eligible amount cannot be computed.")
        gaps.append((reason, ids or facts.present("ev-pdf-document", "ev-form-missing-repair-estimate")))
    images = store.by_source(SourceType.IMAGE)
    skipped_images = [e.evidence_id for e in images if e.status == EvidenceStatus.SKIPPED]
    if skipped_images and not any(_usable(e) for e in images):
        gaps.append(("The damage photo was skipped offline and requires visual human review.", skipped_images))
    return gaps


# --- the decision ---------------------------------------------------------------------------------

def _confidence(store: EvidenceStore, citations: Iterable[str]) -> float:
    """Lowest confidence among the cited store evidences (clauses count as 1.0)."""
    values = [e.confidence for c in citations if (e := store.get(c)) is not None]
    return round(min(values, default=1.0), 2)


def _finish(facts: _Facts, reasons: _Reasons, decision: CoverageDecision, route: Route, risk: FraudRisk,
            review_reason: ReviewReason | None, error_states: list[ErrorState],
            eligible: float | None = None) -> Decision:
    review = route != Route.AUTOMATIC
    states = list(error_states)
    if review and ErrorState.NEEDS_HUMAN_REVIEW not in states:
        states.append(ErrorState.NEEDS_HUMAN_REVIEW)
    citations = reasons.citations()
    return Decision(
        claim_id=facts.store.claim_id,
        decision=decision,
        outcome=Outcome.HUMAN_REVIEW if review else Outcome(decision.value),
        route=route,
        fraud_score=facts.store.fraud.score,
        fraud_risk=risk,
        fraud_signals=list(facts.store.fraud.signals),
        eligible_amount_eur=eligible,
        citations=citations,
        confidence=_confidence(facts.store, citations),
        needs_human_review=review,
        review_reason=review_reason,
        explanation=" ".join(s.statement for s in reasons.statements),
        reasoning=reasons.statements,
        error_states=states,
    )


def adjudicate(store: EvidenceStore, *, error_states: Iterable[ErrorState | str] = ()) -> Decision:
    """Decide one claim from its EvidenceStore alone (precedence 1-7, see the module docstring).

    ``error_states`` are the states the pipeline already observed (intake,
    extraction); they are carried into the decision. Raises
    ``AdjudicationRefused`` for ``invalid_input`` and ``ProvisionalStoreError``
    for a store whose fraud or consistency block is still a placeholder.
    """
    states = list(dict.fromkeys(ErrorState(s) for s in error_states))
    # 1. Refuse: invalid input, or assessments not run yet.
    if ErrorState.INVALID_INPUT in states:
        raise AdjudicationRefused("intake reported invalid_input; no decision is made", ErrorState.INVALID_INPUT)
    if is_provisional(store):
        raise ProvisionalStoreError("fraud or consistency has not been assessed (provisional store); "
                                    "no decision is made on placeholder values")
    facts = _Facts.read(store)
    result = facts.result
    reasons = _Reasons()
    band = fraud_band(store.fraud.score)
    incident_type = facts.value(INCIDENT_TYPE, "incident_type")

    # 2. Exclusion (C-02): short-circuits fraud.
    if result.exclusion_applies:
        guarantee = EXCLUSIONS[incident_type][1]
        reasons.add(StatementKind.EXCLUSION,
                    f"The declared incident type '{incident_type}' is excluded from {guarantee} coverage (C-02).",
                    CLAUSE_MECHANICAL_EXCLUSION, INCIDENT_TYPE)
        return _finish(facts, reasons, CoverageDecision.NOT_COVERED, Route.AUTOMATIC, FraudRisk.LOW, None, states)

    gap = facts.evidence_gap()
    risk = FraudRisk.UNKNOWN if gap is not None else band

    # 3. Not covered by the contract: no required guarantee, or outside the policy period (C-01).
    governed = CLAUSE_COLLISION in result.applicable_clauses
    if governed and result.guarantee_present is False:
        guarantee = REQUIRED_GUARANTEE.get(incident_type, incident_type)
        reasons.add(StatementKind.GUARANTEE,
                    f"A '{incident_type}' claim needs the {guarantee} guarantee, which the policy does not "
                    "list (C-01).",
                    CLAUSE_COLLISION, INCIDENT_TYPE, POLICY_COVERAGE)
        _refusal_signals(facts, reasons, risk)
        return _finish(facts, reasons, CoverageDecision.NOT_COVERED, Route.AUTOMATIC, risk, None, states)
    if governed and result.policy_active_on_incident_date is False:
        _coverage_statement(facts, reasons, inside=False)
        _refusal_signals(facts, reasons, risk)
        return _finish(facts, reasons, CoverageDecision.NOT_COVERED, Route.AUTOMATIC, risk, None, states)

    # 4. Missing or unreadable required evidence (C-03): human review, fraud risk unknown.
    if gap is not None:
        gaps = facts.coverage.evidence_gaps or ("required evidence could not be used",)
        reasons.add(StatementKind.EVIDENCE_GAP,
                    f"Required evidence is missing or unreadable ({'; '.join(gaps)}). The claim goes to human "
                    "review; a missing document is not treated as a fraud signal (C-03).",
                    CLAUSE_EVIDENCE, *gap)
        return _finish(facts, reasons, CoverageDecision.UNDETERMINED, Route.HUMAN_REVIEW, FraudRisk.UNKNOWN,
                       ReviewReason.MISSING_EVIDENCE, states)

    # 5. High fraud score or material inconsistency (C-04): fraud review.
    material = [i for i in facts.issues if i.severity == "material"]
    if band == FraudRisk.HIGH or material:
        if governed and result.guarantee_present and result.policy_active_on_incident_date:
            _coverage_statement(facts, reasons, inside=True)
        for issue in material:
            _conflict_statement(issue, reasons)
        if band != FraudRisk.LOW:
            _fraud_statement(facts, reasons, band)
        reason = ReviewReason.FRAUD_SIGNALS if band == FraudRisk.HIGH else ReviewReason.CONTRADICTION
        return _finish(facts, reasons, CoverageDecision.UNDETERMINED, Route.FRAUD_REVIEW, band, reason, states)

    # 6. Medium score, ambiguity, low confidence, or coverage not established: human review.
    review: list[ReviewReason] = []
    if band == FraudRisk.MEDIUM:
        _fraud_statement(facts, reasons, band)
        review.append(ReviewReason.FRAUD_SIGNALS)
    for issue in (i for i in facts.issues if i.severity == "minor"):
        reasons.add(StatementKind.AMBIGUITY, f"{issue.description.rstrip('.')} ({', '.join(issue.evidence_ids)}); "
                    "a reviewer should confirm this point.", *issue.evidence_ids)
        review.append(_minor_issue_reason(store, issue))
    low = _low_confidence(facts)
    if low:
        detail = ", ".join(f"{i} ({store.get(i).confidence:.2f})" for i in low)
        reasons.add(StatementKind.LOW_CONFIDENCE,
                    f"Key facts were read with confidence below {KEY_CONFIDENCE_MIN:.2f}: {detail}. "
                    "A reviewer should confirm them.", *low)
        review.append(ReviewReason.LOW_CONFIDENCE)
    for text, ids in _unverified(facts):
        reasons.add(StatementKind.UNVERIFIED, text, *ids)
        review.append(ReviewReason.MISSING_EVIDENCE)
    if review:
        reason = min(review, key=_REVIEW_PRIORITY.index)
        return _finish(facts, reasons, CoverageDecision.UNDETERMINED, Route.HUMAN_REVIEW, band, reason, states)

    # 7. Covered: eligible amount = estimate - deductible (C-05).
    (amount_id, amount), *_ = facts.estimate_amounts()
    deductible = result.deductible_eur
    eligible = round(max(0.0, amount - deductible), 2)
    _coverage_statement(facts, reasons, inside=True)
    reasons.add(StatementKind.AMOUNT,
                f"Eligible amount: the repair estimate of {_fmt(amount)} EUR minus the {_fmt(deductible)} EUR "
                f"deductible = {_fmt(eligible)} EUR (C-05).",
                CLAUSE_DEDUCTIBLE, amount_id, POLICY_DEDUCTIBLE)
    return _finish(facts, reasons, CoverageDecision.COVERED, Route.AUTOMATIC, band, None, states, eligible)


# --- decision + citation check --------------------------------------------------------------------

@dataclass(frozen=True)
class AdjudicationOutcome:
    """A validated decision, or the rejection record of a decision with an invalid citation."""

    report: CitationReport
    decision: Decision | None = None
    rejected: RejectedDecision | None = None

    @property
    def accepted(self) -> bool:
        return self.decision is not None

    def record(self) -> Decision | RejectedDecision:
        return self.decision if self.decision is not None else self.rejected


def check_decision(decision: Decision, store: EvidenceStore,
                   contract_clauses: Collection[str] | None = None) -> AdjudicationOutcome:
    """Run the typed citation validator; an invalid decision becomes a ``citation_invalid`` rejection."""
    report = validate_citations(decision, store, contract_clauses)
    if report.valid:
        return AdjudicationOutcome(report=report, decision=decision)
    rejected = RejectedDecision(claim_id=decision.claim_id, error_state=ErrorState.CITATION_INVALID,
                                problems=report.problems, decision=decision.model_dump(mode="json"))
    return AdjudicationOutcome(report=report, rejected=rejected)


def decide(store: EvidenceStore, *, error_states: Iterable[ErrorState | str] = (),
           contract_clauses: Collection[str] | None = None) -> AdjudicationOutcome:
    """``adjudicate`` then ``check_decision``. Refusals (rule 1) still raise ``AdjudicationRefused``."""
    return check_decision(adjudicate(store, error_states=error_states), store, contract_clauses)
