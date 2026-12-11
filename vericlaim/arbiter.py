"""S7 - Blind arbiter (rule engine).

``arbitrate(store, clauses) -> Decision`` is a PURE function of the ``EvidenceStore`` and the
contract clauses. It never sees a file path, a raw document or the claim object, and this
module imports nothing that could read them: only ``vericlaim.schemas`` plus
``dataclasses`` / ``math`` / ``typing``. ``tests/test_blind_arbiter.py`` enforces that with an
AST allow-list, with ``open`` patched to fail, and by running from a JSON round-tripped store.

Rules, first match wins
-----------------------
1. Open error, integrity issue or intake-validation evidence      -> undetermined / human_review
2. Coverage excluded (C-02, incident outside the policy period,
   or the coverage list lacks the incident type)                  -> not_covered  / automatic, amount 0
3. Fraud risk "high"                                              -> undetermined / fraud_review
4. Missing or unusable required evidence, or risk "unknown"       -> undetermined / human_review (C-03)
5. Fraud risk "medium", consistency not "consistent", or the
   derived confidence below ``CONFIDENCE_FLOOR``                  -> undetermined / human_review
6. Otherwise                                                      -> covered      / automatic,
                                                                     eligible = max(0, estimate - deductible)

Deliberate hardening beyond the literal wording (all fail toward a human, never toward payment):

* Rule 5 treats ``inconsistent`` like ``ambiguous``. An inconsistent store whose fraud signals stay
  below "high" (for example a declared amount 25 % under the estimate, which is not a fraud
  signal) must not be paid automatically.
* Rule 6 pays only when the contract agent found ``C-01`` applicable and the date and estimate
  amount evidence exist. A store the contract agent never processed therefore goes to a human.
* A clause is cited only when it is BOTH in ``clauses`` and in ``store.clause_ids``: retrieval
  alone never makes a clause citable.

Confidence is derived, not set: the mean confidence of the evidence the decision cites, multiplied
by ``(1 - fraud score)`` when the risk is medium. It is the confidence in the recommended routing.

Wording: every explanation is neutral and in French. It speaks of "elements a verifier" and
"incoherences", never of the claimant's honesty (hard rule 4).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from vericlaim.schemas import Clause, Conclusion, Decision, ErrorState, EvidenceStore

__all__ = ["CONFIDENCE_FLOOR", "arbitrate"]

CONFIDENCE_FLOOR = 0.60

ASSESSMENT_ID = "ev-contract-coverage-assessment"
INTAKE_ID = "ev-intake-validation"
DATE_ID = "ev-form-incident-date"
TYPE_ID = "ev-form-incident-type"
AMOUNT_ID = "ev-pdf-estimate-amount"
DEDUCTIBLE_ID = "ev-policy-deductible"
PERIOD_ID = "ev-policy-period"
COVERAGE_ID = "ev-policy-coverage"
MISSING_ESTIMATE_ID = "ev-pdf-missing-estimate"

# Conclusion kinds. The first four are the ones the citation validator has support rules for.
COVERED = "covered"
NOT_COVERED = "not_covered"
FRAUD_REVIEW = "fraud_review"
MISSING_EVIDENCE = "missing_evidence"
HUMAN_REVIEW = "human_review"

# --------------------------------------------------------------------------- #
# Small pure helpers
# --------------------------------------------------------------------------- #


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _fmt(value: float) -> str:
    return f"{value:g}"


def _attr(store: EvidenceStore, evidence_id: str, key: str) -> Any:
    ev = store.get(evidence_id)
    return None if ev is None else ev.attributes.get(key)


def _present(store: EvidenceStore, ids: Any) -> list[str]:
    """Ids that exist in the store, de-duplicated, in the given order."""
    return [i for i in dict.fromkeys(ids) if i and store.get(i) is not None]


def _gap_ids(store: EvidenceStore) -> list[str]:
    """Evidence that records a missing or unusable required input."""
    ids = [MISSING_ESTIMATE_ID]
    ids += [e.evidence_id for e in store.by_prefix("ev-pdf-") if e.attributes.get("low_quality") is True]
    ids += [
        e.evidence_id
        for e in store.by_prefix("ev-image-")
        if e.attributes.get("missing") is True or e.attributes.get("low_quality") is True
    ]
    description = store.get("ev-form-description")
    if description is not None and description.attributes.get("description_provided") is False:
        ids.append(description.evidence_id)
    return _present(store, ids)


def _signal_ids(store: EvidenceStore) -> list[str]:
    """Evidence behind the signals that count toward the score (informational ones excluded)."""
    ids: list[str] = []
    for signal in store.fraud.signal_details:
        if not signal.informational:
            ids.extend(signal.evidence_ids)
    return _present(store, ids)


def _consistency_ids(store: EvidenceStore) -> list[str]:
    ids: list[str] = []
    for issue in store.consistency.details:
        ids.extend(issue.evidence_ids)
    return _present(store, ids)


def _basis_ids(store: EvidenceStore) -> list[str]:
    """Evidence a covered decision rests on: incident date, estimate amount and, when the policy
    states one, the deductible (an absent deductible is not a fact to cite)."""
    stated = _num(_attr(store, DEDUCTIBLE_ID, "deductible_eur")) is not None
    return _present(store, [DATE_ID, AMOUNT_ID, DEDUCTIBLE_ID if stated else None])


def _confidence(store: EvidenceStore, evidence_ids: list[str]) -> float:
    """Mean confidence of the cited evidence; reduced by the fraud score when the risk is medium."""
    confs = [store.get(i).confidence for i in evidence_ids if store.get(i) is not None]  # type: ignore[union-attr]
    if not confs:
        return 0.0
    value = sum(confs) / len(confs)
    if store.fraud.risk_level == "medium":
        value *= 1.0 - store.fraud.score
    return round(min(1.0, max(0.0, value)), 4)


# --------------------------------------------------------------------------- #
# Context and outcome
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Ctx:
    store: EvidenceStore
    #: Clauses that may be cited: loaded AND judged applicable by the contract agent.
    applicable: frozenset[str]
    gaps: list[str]

    def clauses(self, *wanted: str) -> list[str]:
        return [c for c in wanted if c in self.applicable]


@dataclass(frozen=True)
class _Outcome:
    decision: str
    route: str
    kind: str
    statement: str
    explanation: str
    clauses: list[str]
    evidence: list[str]
    amount: float | None = None


def _context(store: EvidenceStore, clauses: list[Clause]) -> _Ctx:
    loaded = {c.clause_id for c in clauses}
    return _Ctx(store, frozenset(loaded & set(store.clause_ids)), _gap_ids(store))


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #


def _rule_1_blocking_error(ctx: _Ctx) -> _Outcome | None:
    store = ctx.store
    integrity = [e.evidence_id for e in store.evidences if e.attributes.get("integrity_issue") is True]
    intake = _present(store, [INTAKE_ID])
    if not (store.errors or integrity or intake):
        return None
    evidence = _present(store, [*integrity, *intake, *ctx.gaps])
    if not evidence:  # cite something that exists rather than nothing
        evidence = _present(store, [DATE_ID, TYPE_ID]) or [e.evidence_id for e in store.evidences[:1]]
    what = "une anomalie d'integrite ou une erreur de traitement a ete detectee"
    return _Outcome(
        "undetermined",
        "human_review",
        HUMAN_REVIEW,
        f"Le dossier ne peut pas etre traite automatiquement : {what}.",
        f"Decision indeterminee : {what}. Le dossier est transmis a un gestionnaire pour verification.",
        [],
        evidence,
    )


_EXCLUSION_TEXT = {
    "out_of_period": "la date du sinistre se situe hors de la periode de validite de la police",
    "not_covered": "le type de sinistre declare ne correspond a aucune garantie souscrite",
    "contract_exclusion": "le sinistre releve d'une exclusion du contrat",
}


def _rule_2_excluded(ctx: _Ctx) -> _Outcome | None:
    store = ctx.store
    reasons: list[str] = []
    evidence: list[str] = []
    if _attr(store, PERIOD_ID, "incident_in_policy_period") is False:
        reasons.append("out_of_period")
        evidence.append(PERIOD_ID)
    if _attr(store, COVERAGE_ID, "coverage_includes_incident_type") is False:
        reasons.append("not_covered")
        evidence += [COVERAGE_ID, TYPE_ID]
    c02 = ctx.clauses("C-02")
    if c02 and "not_covered" not in reasons:
        reasons.append("contract_exclusion")
        evidence += [COVERAGE_ID, TYPE_ID]
    if _attr(store, ASSESSMENT_ID, "status") == "excluded":
        evidence.append(ASSESSMENT_ID)
        if not reasons:
            reasons.append("contract_exclusion")
    if not reasons:
        return None
    why = "; ".join(_EXCLUSION_TEXT[r] for r in reasons)
    cited = ", ".join(c02)
    return _Outcome(
        "not_covered",
        "automatic",
        NOT_COVERED,
        f"Sinistre non couvert : {why}.",
        f"Le sinistre n'est pas couvert : {why}." + (f" Clause appliquee : {cited}." if cited else ""),
        c02,
        _present(store, evidence),
        amount=0.0,
    )


def _rule_3_high_risk(ctx: _Ctx) -> _Outcome | None:
    store = ctx.store
    if store.fraud.risk_level != "high":
        return None
    evidence = _signal_ids(store) or _consistency_ids(store)
    clauses = ctx.clauses("C-04", "C-01")
    return _Outcome(
        "undetermined",
        "fraud_review",
        FRAUD_REVIEW,
        "Des incoherences entre les pieces du dossier necessitent une verification complementaire.",
        "Decision indeterminee : plusieurs elements du dossier presentent des incoherences qui "
        "necessitent une verification complementaire par un gestionnaire. Aucune conclusion n'est "
        "tiree a ce stade sur le dossier."
        + (f" Clauses appliquees : {', '.join(clauses)}." if clauses else ""),
        clauses,
        evidence,
    )


def _rule_4_missing_evidence(ctx: _Ctx) -> _Outcome | None:
    store = ctx.store
    unknown = store.fraud.risk_level == "unknown"
    c03 = ctx.clauses("C-03")
    if not (ctx.gaps or c03 or unknown):
        return None
    evidence = ctx.gaps or _present(store, [DATE_ID, TYPE_ID])
    return _Outcome(
        "undetermined",
        "human_review",
        MISSING_EVIDENCE,
        "Une piece necessaire a l'instruction est absente ou inexploitable.",
        "Decision indeterminee : le dossier est incomplet ou contient une piece inexploitable "
        "(par exemple le devis). Une decision ne peut pas etre prise en l'etat ; le dossier est "
        "transmis a un gestionnaire."
        + (f" Clause appliquee : {', '.join(c03)}." if c03 else ""),
        c03,
        evidence,
    )


def _rule_5_review(ctx: _Ctx) -> _Outcome | None:
    store = ctx.store
    reasons: list[str] = []
    evidence: list[str] = []
    clauses: list[str] = []
    if store.fraud.risk_level == "medium":
        reasons.append("un niveau de verification intermediaire a ete atteint")
        evidence += _signal_ids(store)
    if store.consistency.status != "consistent":
        reasons.append(f"la coherence des pieces est {store.consistency.status}")
        evidence += _consistency_ids(store)
    if reasons:
        clauses = ctx.clauses("C-04")
    basis = _basis_ids(store)
    if _confidence(store, basis) < CONFIDENCE_FLOOR:
        reasons.append(f"la confiance dans les elements extraits est inferieure a {CONFIDENCE_FLOOR:.2f}")
        evidence += basis
    if not reasons:
        return None
    why = "; ".join(reasons)
    return _Outcome(
        "undetermined",
        "human_review",
        HUMAN_REVIEW,
        f"Le dossier necessite une verification par un gestionnaire : {why}.",
        f"Decision indeterminee : {why}. Le dossier est transmis a un gestionnaire."
        + (f" Clause appliquee : {', '.join(clauses)}." if clauses else ""),
        clauses,
        _present(store, evidence) or basis,
    )


def _rule_6_covered(ctx: _Ctx) -> _Outcome:
    store = ctx.store
    estimate = _num(_attr(store, AMOUNT_ID, "amount_eur"))
    deductible = _num(_attr(store, DEDUCTIBLE_ID, "deductible_eur"))
    basis = _basis_ids(store)
    if "C-01" not in ctx.applicable or estimate is None or store.get(DATE_ID) is None:
        evidence = _present(store, [ASSESSMENT_ID, *basis]) or _present(store, [DATE_ID, TYPE_ID])
        return _Outcome(
            "undetermined",
            "human_review",
            HUMAN_REVIEW,
            "La couverture du sinistre n'est pas etablie a partir des elements disponibles.",
            "Decision indeterminee : la couverture du sinistre ne peut pas etre etablie a partir des "
            "elements disponibles. Le dossier est transmis a un gestionnaire.",
            [],
            evidence,
        )
    eligible = max(0.0, estimate - (deductible or 0.0))
    clauses = ctx.clauses("C-01", "C-05")
    deductible_text = (
        f" Franchise deduite : {_fmt(deductible)} EUR." if deductible is not None else " Aucune franchise indiquee."
    )
    return _Outcome(
        "covered",
        "automatic",
        COVERED,
        f"Sinistre couvert : devis de {_fmt(estimate)} EUR, montant eligible {_fmt(eligible)} EUR.",
        f"Sinistre couvert. Montant du devis : {_fmt(estimate)} EUR.{deductible_text} "
        f"Montant eligible : {_fmt(eligible)} EUR. Clauses appliquees : {', '.join(clauses)}.",
        clauses,
        basis,
        amount=eligible,
    )


_RULES = (_rule_1_blocking_error, _rule_2_excluded, _rule_3_high_risk, _rule_4_missing_evidence, _rule_5_review)

# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def arbitrate(store: EvidenceStore, clauses: list[Clause]) -> Decision:
    """Decide from the store and the clauses only. Pure: no I/O, the store is not modified."""
    ctx = _context(store, clauses)
    outcome: _Outcome | None = None
    for rule in _RULES:
        outcome = rule(ctx)
        if outcome is not None:
            break
    if outcome is None:
        outcome = _rule_6_covered(ctx)

    citations = [*outcome.clauses, *outcome.evidence]
    states: list[ErrorState] = []
    for err in store.errors:
        if err.state not in states:
            states.append(err.state)
    needs_human = outcome.route != "automatic"
    if needs_human and ErrorState.needs_human_review not in states:
        states.append(ErrorState.needs_human_review)

    return Decision(
        claim_id=store.claim_id,
        decision=outcome.decision,  # type: ignore[arg-type]
        route=outcome.route,  # type: ignore[arg-type]
        fraud_score=store.fraud.score,
        fraud_signals=list(store.fraud.signals),
        eligible_amount_eur=outcome.amount,
        citations=citations,
        confidence=_confidence(store, outcome.evidence),
        needs_human_review=needs_human,
        explanation=outcome.explanation,
        reasoning=[Conclusion(kind=outcome.kind, statement=outcome.statement, citations=list(citations))],
        error_states=states,
    )