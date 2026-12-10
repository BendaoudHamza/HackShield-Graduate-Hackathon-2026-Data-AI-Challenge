"""Blind arbiter: decides from the validated EvidenceStore and the clause texts only.

It never sees the claim file, attachments, paths or `ClaimInput`, and imports nothing that
reads files (enforced by tests/test_blind_arbiter.py). Precedence, first match wins:

R1 blocking error state on the store            -> undetermined, human_review (C-03)
R2 incident type excluded / not in coverage      -> not_covered, automatic (C-02 / C-01)
R3 incident outside the policy period            -> not_covered, automatic (C-01)
   period or coverage cannot be verified         -> undetermined, human_review (C-01)
R4 required evidence missing (C-03)              -> undetermined, human_review, fraud "unknown"
R5 material contradiction or fraud score >= 0.50 -> undetermined, fraud_review (C-01, C-04)
R6 fraud medium or consistency ambiguous         -> undetermined, human_review (C-04); the
   explanation names the actual reasons (which values differ, with both values), mentions a
   risk score only when there are indicators, and never presents a voice difference as fraud
R7 otherwise                                     -> covered, automatic (C-01, C-05),
   eligible = min(estimate, declared) - deductible, floored at 0
"""

import re
from collections.abc import Iterable, Sequence

from vericlaim.facts import (
    EXCLUDED_INCIDENT_TYPES,
    FRAUD_HIGH,
    ClaimFacts,
    estimate_relevance,
    extract_facts,
    issue_evidence_ids,
    missing_required_evidence,
    parse_signal,
    risk_label,
)
from vericlaim.models import (
    Clause,
    Decision,
    DecisionValue,
    ErrorState,
    EvidenceStore,
    FraudRisk,
    FraudSignal,
    Route,
)

NO_CITED_EVIDENCE_CONFIDENCE = 0.5


def _dedupe(items: Iterable[str | None]) -> list[str]:
    return list(dict.fromkeys(i for i in items if i))


def _clause_ref(clauses: dict[str, Clause], clause_id: str) -> str:
    clause = clauses.get(clause_id)
    return f"{clause_id} ({clause.title})" if clause else clause_id


class _Builder:
    """Assembles decisions with consistent citations, confidence and error states."""

    def __init__(self, store: EvidenceStore, clauses: dict[str, Clause]) -> None:
        self.store = store
        self.clauses = clauses
        self.facts: ClaimFacts = extract_facts(store)
        self.signals: list[FraudSignal] = [parse_signal(s) for s in store.fraud.signals]
        self.score = store.fraud.score
        self.missing = missing_required_evidence(self.facts)
        self.risk: FraudRisk = risk_label(self.score, bool(self.missing))

    def ref(self, clause_id: str) -> str:
        return _clause_ref(self.clauses, clause_id)

    def make(
        self,
        decision: DecisionValue,
        route: Route,
        rule: str,
        clause_ids: Sequence[str],
        evidence_ids: Iterable[str | None],
        explanation: str,
        risk: FraudRisk | None = None,
        eligible: float | None = None,
    ) -> Decision:
        known = self.store.ids()
        cited_ev = [i for i in _dedupe(evidence_ids) if i in known]
        contract_ev = [
            self.facts.clause_evidence_ids[c] for c in clause_ids if c in self.facts.clause_evidence_ids
        ]
        confidences = [e.confidence for e in self.store.evidences if e.evidence_id in cited_ev]
        confidence = min(confidences) if confidences else NO_CITED_EVIDENCE_CONFIDENCE
        states = _dedupe(e.state.value for e in self.store.errors)
        if route != "automatic":
            states = _dedupe([*states, ErrorState.NEEDS_HUMAN_REVIEW.value])
        return Decision(
            claim_id=self.store.claim_id,
            decision=decision,
            route=route,
            fraud_score=self.score,
            fraud_risk=risk or self.risk,
            fraud_signals=self.signals,
            eligible_amount_eur=eligible,
            citations=_dedupe([*cited_ev, *contract_ev, *clause_ids]),
            confidence=round(confidence, 2),
            needs_human_review=route != "automatic",
            explanation=explanation,
            rule_fired=rule,
            error_states=states,
        )


def decide(store: EvidenceStore, clauses: dict[str, Clause]) -> Decision:
    """Apply the decision precedence to a validated EvidenceStore."""
    b = _Builder(store, clauses)
    f = b.facts
    itype = f.incident_type_norm

    # R1 - any recorded error state blocks an automatic outcome.
    if store.errors:
        details = "; ".join(e.detail for e in store.errors[:3])
        more = f" (+{len(store.errors) - 3} more)" if len(store.errors) > 3 else ""
        return b.make(
            "undetermined",
            "human_review",
            "R1_blocking_error",
            ["C-03"],
            [f.incident_type_id, f.description_id],
            f"Processing recorded error states ({details}{more}). The evidence is incomplete, so under "
            f"{b.ref('C-03')} the claim is routed to human review; the fraud risk cannot be assessed.",
            risk="unknown",
        )

    # R2 - exclusion, then coverage.
    if itype in EXCLUDED_INCIDENT_TYPES:
        clause = EXCLUDED_INCIDENT_TYPES[itype]
        return b.make(
            "not_covered",
            "automatic",
            "R2_excluded",
            [clause],
            [f.incident_type_id, f.coverage_id],
            f"The declared incident type '{itype}' ({f.incident_type_id}) is excluded by {b.ref(clause)}: "
            f"{_summary(clauses, clause)}",
        )
    if itype and f.coverage is not None and f.coverage_key and f.coverage_key not in f.coverage:
        listed = ", ".join(f.coverage) or "none"
        return b.make(
            "not_covered",
            "automatic",
            "R2_not_in_coverage",
            ["C-01"],
            [f.incident_type_id, f.coverage_id],
            f"The incident type '{itype}' ({f.incident_type_id}) requires '{f.coverage_key}' coverage, "
            f"which policy coverage [{listed}] ({f.coverage_id}) does not include ({b.ref('C-01')}).",
        )

    # R3 - policy period, then coverage that cannot be verified.
    if f.policy_from and f.policy_to and f.incident_date:
        if not f.policy_from <= f.incident_date <= f.policy_to:
            return b.make(
                "not_covered",
                "automatic",
                "R3_outside_period",
                ["C-01"],
                [f.incident_date_id, f.period_id],
                f"The incident date {f.incident_date.isoformat()} ({f.incident_date_id}) is outside the "
                f"policy period {f.policy_from.isoformat()} to {f.policy_to.isoformat()} ({f.period_id}); "
                f"{b.ref('C-01')} only covers incidents between the effective dates.",
            )
    else:
        return b.make(
            "undetermined",
            "human_review",
            "R3_period_unknown",
            ["C-01"],
            [f.incident_date_id, f.period_id],
            f"The policy effective dates or the incident date are not available ({f.period_id or 'no policy'}"
            f" evidence), so the {b.ref('C-01')} period condition cannot be verified; human review is "
            "required instead of an automatic acceptance.",
        )
    if not itype or f.coverage is None or not f.coverage_key:
        reason = (
            "the incident type is not declared"
            if not itype
            else f"the incident type '{itype}' does not map to a known coverage"
        )
        return b.make(
            "undetermined",
            "human_review",
            "R3_coverage_unknown",
            ["C-01"],
            [f.incident_type_id, f.coverage_id, f.period_id],
            f"Coverage cannot be verified because {reason} ({b.ref('C-01')}); human review is required.",
        )

    # R4 - required evidence (C-03).
    if b.missing:
        present = [
            f.incident_type_id,
            f.description_id,
            f.estimate.amount_id,
            *(i.evidence_id for i in f.images),
        ]
        return b.make(
            "undetermined",
            "human_review",
            "R4_missing_evidence",
            ["C-03"],
            present,
            f"Required evidence is missing: {', '.join(b.missing)} ({b.ref('C-03')}). Missing evidence is "
            "not a fraud indicator; the claim needs human review before any coverage decision.",
            risk="unknown",
        )

    # R5 / R6 - contradictions and fraud-risk indicators (C-04).
    issue_ids = [i for issue in store.consistency.issues for i in issue_evidence_ids(issue)]
    signal_ids = [i for s in b.signals for i in s.evidence_ids]
    names = ", ".join(s.name for s in b.signals) or "none"
    inconsistent, high = store.consistency.status == "inconsistent", b.score >= FRAUD_HIGH
    if inconsistent or high:
        trigger = " and ".join(
            t for t, on in (("material contradictions", inconsistent), ("a high risk score", high)) if on
        )
        return b.make(
            "undetermined",
            "fraud_review",
            "R5_fraud_review",
            ["C-01", "C-04"],
            [*signal_ids, *issue_ids],
            f"The evidence shows {trigger} (score {b.score:.2f}; indicators: {names}) between the "
            f"declared facts and the documents. {b.ref('C-01')} requires the damage to be "
            f"consistent with the declared event, and {b.ref('C-04')} requires a fraud review. These are "
            "risk indicators only, not a conclusion about the claimant.",
        )
    if b.risk == "medium" or store.consistency.status == "ambiguous":
        return b.make(
            "undetermined",
            "human_review",
            "R6_human_review",
            ["C-04"],
            [*signal_ids, *issue_ids],
            _human_review_explanation(b, store.consistency.issues, names),
        )

    # R7 - covered.
    return _covered(b)


ISSUE_RE = re.compile(r"^\[(?P<severity>\w+)\] (?P<code>[a-z_]+) \([^)]*\): (?P<text>.*)$")
AUDIO_MISMATCHES = (
    "audio_amount_mismatch",
    "audio_date_mismatch",
    "audio_type_mismatch",
    "audio_severity_mismatch",
)


def _eur(value: float) -> str:
    """1200 -> "1 200 EUR", 99.5 -> "99.50 EUR"."""
    text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
    return f"{text.replace(',', ' ')} EUR"


def _voice_differences(f: ClaimFacts, found: dict[str, str]) -> list[str]:
    """Each value the voice statement disagrees on, with what the form and the voice say."""
    out = []
    if "audio_amount_mismatch" in found and f.audio_amount is not None:
        reference = f.declared_amount if f.declared_amount is not None else f.estimate.amount
        source = "form" if f.declared_amount is not None else "repair quote"
        form = _eur(reference) if reference is not None else "?"
        out.append(f"amount ({source} {form}, voice {_eur(f.audio_amount)})")
    if "audio_date_mismatch" in found and f.audio_date and f.incident_date:
        out.append(f"date (form {f.incident_date.isoformat()}, voice {f.audio_date.isoformat()})")
    if "audio_type_mismatch" in found and f.audio_type:
        out.append(f"kind of incident (form {f.incident_type_norm}, voice {f.audio_type})")
    if "audio_severity_mismatch" in found:
        words = ", ".join(f'"{w}"' for w in f.audio_severity_words)
        shown = found["audio_severity_mismatch"].partition(" while ")[2].rstrip(".")
        detail = "; ".join(x for x in (f"voice: {words}" if words else "", shown) if x)
        out.append(f"how serious the damage is ({detail})" if detail else "how serious the damage is")
    return out


def _human_review_explanation(b: _Builder, issues: Sequence[str], names: str) -> str:
    """R6 in plain words: the actual reasons, then what C-04 says and why this is only a human check.

    A risk score is mentioned only when risk indicators made it medium; a voice difference is never
    presented as a fraud matter (speech recognition can mishear).
    """
    parsed = [m.groupdict() for m in (ISSUE_RE.match(i) for i in issues) if m]
    minor = [p for p in parsed if p["severity"] == "minor"]
    found = {p["code"]: p["text"] for p in minor}
    parts = []
    if voice := _voice_differences(b.facts, found):
        parts.append(
            f"The voice statement differs from the form on: {'; '.join(voice)}. Automatic transcription "
            "can be wrong, so a person checks."
        )
    others = [p["text"].rstrip(".") for p in minor if p["code"] not in AUDIO_MISMATCHES]
    if others:
        parts.append(f"Minor differences to check: {'; '.join(others)}.")
    if b.risk == "medium" and b.signals:
        parts.append(
            f"Risk indicators ({names}) give a medium risk score (score {b.score:.2f}); they are indicators "
            "only, not a conclusion about the claimant."
        )
    if not parts:
        parts.append("Some details of the claim need a human check.")
    parts.append(
        f"{b.ref('C-04')} asks for a fraud review only when contradictions are material, and a signal is "
        "not, by itself, proof of fraud: here a person checks the claim, it is not sent to a fraud review."
    )
    return " ".join(parts)


def _summary(clauses: dict[str, Clause], clause_id: str) -> str:
    clause = clauses.get(clause_id)
    return clause.summary() if clause else "see the contract."


def _covered(b: _Builder) -> Decision:
    f = b.facts
    est = f.estimate
    applicable, _ = estimate_relevance(f)
    if est.amount is None or not applicable:
        return b.make(
            "undetermined",
            "human_review",
            "R7_no_estimate",
            ["C-03"],
            [f.incident_type_id, f.coverage_id],
            f"The claim meets the coverage conditions but no applicable repair estimate amount is available "
            f"to compute the eligible amount ({b.ref('C-03')}); human review is required.",
        )
    base = min(est.amount, f.declared_amount) if f.declared_amount is not None else est.amount
    deductible = f.deductible or 0.0
    eligible = max(0.0, round(base - deductible, 2))
    used_ids = [
        f.incident_date_id,
        f.incident_type_id,
        f.period_id,
        f.coverage_id,
        est.amount_id,
        f.declared_amount_id,
        f.deductible_id,
        *(i.evidence_id for i in f.damaged_images),
    ]
    declared = (
        f", declared {f.declared_amount:g} EUR ({f.declared_amount_id})" if f.declared_amount_id else ""
    )
    period = (
        f"{f.policy_from.isoformat()} to {f.policy_to.isoformat()}" if f.policy_from and f.policy_to else ""
    )
    explanation = (
        f"Covered: the incident date {f.incident_date.isoformat() if f.incident_date else '?'} "
        f"({f.incident_date_id}) is within the policy period {period} ({f.period_id}), '{f.coverage_key}' is "
        f"covered ({f.coverage_id}) and the evidence is consistent ({b.ref('C-01')}). Eligible amount = "
        f"min(estimate {est.amount:g} EUR ({est.amount_id}){declared}) - deductible {deductible:g} EUR "
        f"({f.deductible_id}) = {eligible:g} EUR ({b.ref('C-05')})."
    )
    return b.make(
        "covered", "automatic", "R7_covered", ["C-01", "C-05"], used_ids, explanation, eligible=eligible
    )


def review_fallback(
    claim_id: str,
    rule: str,
    explanation: str,
    error_states: Iterable[str],
    citations: Iterable[str] = (),
    fraud_score: float = 0.0,
    fraud_signals: Sequence[FraudSignal] = (),
) -> Decision:
    """A safe human-review decision used when the normal path cannot produce a valid one."""
    states = _dedupe([*error_states, ErrorState.NEEDS_HUMAN_REVIEW.value])
    return Decision(
        claim_id=claim_id,
        decision="undetermined",
        route="human_review",
        fraud_score=fraud_score,
        fraud_risk="unknown",
        fraud_signals=list(fraud_signals),
        eligible_amount_eur=None,
        citations=_dedupe(citations),
        confidence=0.0,
        needs_human_review=True,
        explanation=explanation,
        rule_fired=rule,
        error_states=states,
    )
