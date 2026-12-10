"""Deterministic guardrails applied after the arbiter. Code, not prompts, has the last word.

Each guardrail reads the decision and the EvidenceStore only. When one fires, the decision is
rewritten (route, coverage, amount) and the reason is added as a cited statement, so the change
is visible in the decision itself. Rules, by priority:

1. ``fraud_review`` when the fraud risk is high or the claim is inconsistent - unless the claim
   is declined by a clear exclusion (nothing would be paid);
2. ``human_review`` when the policy is unknown, or when a payment is proposed while the repair
   estimate is missing, the claim is ambiguous, no clause is cited, confidence is low or an
   agent failed (``invalid_input`` / ``extraction_failed`` reported by the orchestrator);
3. ``human_review`` when the LLM arbiter disagrees with the rule-based reference;
4. the ``fraud_risk`` field is always recomputed from the store.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from pydantic import Field

from vericlaim.agents.arbiter import store_fraud_risk
from vericlaim.schemas import (
    Decision,
    ErrorRecord,
    ErrorState,
    EvidenceStore,
    Route,
    Statement,
    StrictModel,
)

#: Below this confidence an automatic payment is sent to a human.
MIN_AUTOMATIC_CONFIDENCE = 0.6

#: Pipeline errors that make an automatic payment unsafe (some evidence may be missing).
BLOCKING_ERROR_STATES: frozenset[ErrorState] = frozenset({"invalid_input", "extraction_failed"})

_IDS_IN_TEXT = re.compile(r"ev-[a-z0-9-]+")


class GuardrailResult(StrictModel):
    """Decision after guardrails, with the list of rules that fired."""

    decision: Decision
    applied: list[str] = Field(default_factory=list, description="Codes of the rules that fired.")


def _contradiction_ids(store: EvidenceStore) -> list[str]:
    """Evidence ids cited in the consistency issues and fraud signals (existing ones only)."""
    text = " ".join(store.consistency.issues + store.fraud.signals)
    return [i for i in dict.fromkeys(_IDS_IN_TEXT.findall(text)) if store.get(i) is not None]


def _fallback_ids(store: EvidenceStore, *candidates: str) -> list[str]:
    ids = [c for c in candidates if store.get(c) is not None]
    if ids:
        return ids
    return [store.evidences[0].evidence_id] if store.evidences else []


def _reroute(decision: Decision, route: Route, reason: str, ids: list[str]) -> Decision:
    """Send the claim to a review route: coverage undetermined, no amount, reason cited."""
    return decision.model_copy(
        update={
            "route": route,
            "coverage_decision": "undetermined",
            "eligible_amount_eur": None,
            "statements": [*decision.statements, Statement(text=reason, evidence_ids=ids)],
        }
    )


def apply_guardrails(
    decision: Decision,
    store: EvidenceStore,
    reference: Decision | None = None,
    errors: Sequence[ErrorRecord] = (),
) -> GuardrailResult:
    """Apply the deterministic guardrails to ``decision``.

    Args:
        decision: Arbiter output (already citation-validated).
        store: The EvidenceStore the decision is based on.
        reference: Rule-based decision; when given and the coverage differs, the claim goes to
            human review (LLM/rules disagreement).
        errors: Errors raised by the agents before the arbiter; a blocking one
            (:data:`BLOCKING_ERROR_STATES`) prevents an automatic payment.
    """
    blocking = [e for e in errors if e.state in BLOCKING_ERROR_STATES]
    applied: list[str] = []
    risk = store_fraud_risk(store)
    current = decision.model_copy(update={"fraud_risk": risk})
    declined = current.coverage_decision == "not_covered"
    pays = current.coverage_decision == "covered"

    if (
        current.route != "fraud_review"
        and not declined
        and (risk == "high" or store.consistency.status == "inconsistent")
    ):
        ids = _contradiction_ids(store) or _fallback_ids(store, "ev-form-incident-date")
        current = _reroute(
            current, "fraud_review",
            "Guardrail: material contradictions or a high fraud risk require a fraud review "
            "(signals, not proof).", ids,
        )  # fmt: skip
        applied.append("fraud_review_on_contradictions")
        pays = False

    if current.route == "automatic" and store.get("ev-policy-not-found") is not None:
        current = _reroute(
            current,
            "human_review",
            "Guardrail: the policy is unknown, coverage must be checked by a human.",
            ["ev-policy-not-found"],
        )
        applied.append("human_review_policy_missing")
        pays = False

    if pays and current.route == "automatic":
        reasons: list[tuple[str, str, list[str]]] = []
        if store.get("ev-form-missing-repair-estimate") is not None:
            reasons.append(
                ("missing_evidence", "no repair estimate supports the payment",
                 ["ev-form-missing-repair-estimate"])
            )  # fmt: skip
        if store.consistency.status == "ambiguous":
            reasons.append(
                ("ambiguous", "the claim has unresolved inconsistencies",
                 _contradiction_ids(store) or _fallback_ids(store, "ev-form-incident-date"))
            )  # fmt: skip
        if not current.clause_ids:
            reasons.append(
                ("no_clause", "no contract clause supports the coverage",
                 _fallback_ids(store, "ev-policy-coverage"))
            )  # fmt: skip
        if current.confidence < MIN_AUTOMATIC_CONFIDENCE:
            reasons.append(
                ("low_confidence", f"confidence {current.confidence:.2f} is below "
                 f"{MIN_AUTOMATIC_CONFIDENCE}", _fallback_ids(store, "ev-form-incident-date"))
            )  # fmt: skip
        if blocking:
            reasons.append(
                ("pipeline_error", f"{blocking[0].source} reported '{blocking[0].state}'",
                 _fallback_ids(store, "ev-form-attachment-inventory"))
            )  # fmt: skip
        if reasons:
            code, text, ids = reasons[0]
            current = _reroute(
                current, "human_review", f"Guardrail: payment needs a human check because {text}.",
                ids,
            )  # fmt: skip
            applied.extend(f"human_review_{c}" for c, _, _ in reasons)

    if (
        reference is not None
        and current.route == "automatic"
        and reference.coverage_decision != current.coverage_decision
    ):
        current = _reroute(
            current, "human_review",
            f"Guardrail: the LLM decision ({current.coverage_decision}) disagrees with the "
            f"rule-based check ({reference.coverage_decision}).",
            _fallback_ids(store, "ev-form-incident-date"),
        )  # fmt: skip
        applied.append("human_review_disagreement")

    return GuardrailResult(decision=current, applied=applied)
