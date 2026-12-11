"""Deterministic decision rules over the blind brief.

The rules are the authority on coverage, routing and eligibility; a language-model
proposal only supplies the narrative when it agrees with them. Explanations reference
the attributes of every cited evidence entry so the citation-support check also holds
for deterministic decisions.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from vericlaim.contracts.decision import DecisionKind, Route
from vericlaim.decision.arbiter import ArbiterProposal
from vericlaim.decision.brief import ArbiterBrief

_INCIDENT_COVERAGE = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
}


class RuleOutcome(BaseModel):
    """A decision produced by the deterministic rule table."""

    model_config = ConfigDict(extra="forbid")

    decision: DecisionKind
    route: Route
    citations: list[str]
    confidence: float
    explanation: str
    eligible_amount_eur: float | None = None

    def as_proposal(self) -> ArbiterProposal:
        return ArbiterProposal(
            decision=self.decision,
            route=self.route,
            citations=list(self.citations),
            confidence=self.confidence,
            explanation=self.explanation,
            eligible_amount_eur=self.eligible_amount_eur,
        )


def _attribute(brief: ArbiterBrief, evidence_id: str, name: str) -> object | None:
    for entry in brief.evidences:
        if entry.evidence_id == evidence_id:
            return entry.attributes.get(name)
    return None


def _exists(brief: ArbiterBrief, evidence_id: str) -> bool:
    return any(entry.evidence_id == evidence_id for entry in brief.evidences)


def evaluate_rules(brief: ArbiterBrief) -> RuleOutcome:
    """Apply the coverage-first decision table to a brief."""
    incident_type = str(
        _attribute(brief, "ev-form-incident-type", "incident_type") or ""
    ).lower()
    incident_date = _attribute(brief, "ev-form-incident-date", "incident_date")
    date_text = str(incident_date) if incident_date else "date inconnue"
    coverage = brief.policy.coverage if brief.policy is not None else []

    if (
        incident_type
        and coverage
        and _INCIDENT_COVERAGE.get(incident_type, incident_type) not in coverage
    ):
        clause = "C-02" if incident_type == "mechanical_failure" else "C-01"
        return RuleOutcome(
            decision=DecisionKind.NOT_COVERED,
            route=Route.AUTOMATIC,
            citations=["ev-form-incident-type", clause],
            confidence=0.9,
            explanation=(
                f"Le sinistre du {date_text} est de type {incident_type}, qui "
                "n'entre pas dans les garanties du contrat."
            ),
        )

    if "incident_outside_policy_window" in brief.audit_codes:
        return RuleOutcome(
            decision=DecisionKind.NOT_COVERED,
            route=Route.AUTOMATIC,
            citations=["ev-form-incident-date", "ev-policy-effective-dates", "C-01"],
            confidence=0.9,
            explanation=(
                f"Le sinistre du {date_text} est survenu hors de la periode de "
                "couverture de la police."
            ),
        )

    if (
        "missing_repair_estimate" in brief.audit_codes
        or "missing_damage_photo" in brief.audit_codes
        or brief.fraud_status == "insufficient_data"
    ):
        return RuleOutcome(
            decision=DecisionKind.UNDETERMINED,
            route=Route.HUMAN_REVIEW,
            citations=["ev-form-incident-date", "C-03"],
            confidence=0.7,
            explanation=(
                f"Le dossier du {date_text} ne contient pas de devis de "
                "reparation; une piece essentielle manque et le dossier doit "
                "etre examine par un gestionnaire."
            ),
        )

    if brief.consistency_status == "inconsistent" or brief.fraud_band == "high":
        citations = ["ev-form-incident-date", "C-04"]
        if incident_type == "collision" or "collision_damage" in coverage:
            citations.append("C-01")
        return RuleOutcome(
            decision=DecisionKind.UNDETERMINED,
            route=Route.FRAUD_REVIEW,
            citations=citations,
            confidence=0.65,
            explanation=(
                f"Le dossier du {date_text} presente des contradictions "
                "materielles ou un risque eleve; une revue fraude est requise et "
                "aucune conclusion de fraude n'est tiree automatiquement."
            ),
        )

    if brief.fraud_band == "elevated":
        return RuleOutcome(
            decision=DecisionKind.UNDETERMINED,
            route=Route.HUMAN_REVIEW,
            citations=["ev-form-incident-date", "C-04"],
            confidence=0.7,
            explanation=(
                f"Le dossier du {date_text} presente un risque de fraude "
                "eleve; une revue humaine est requise."
            ),
        )

    amount = _attribute(brief, "ev-pdf-estimate-amount", "amount_eur")
    if not isinstance(amount, (int, float)):
        amount = _attribute(brief, "ev-form-estimated-amount", "amount_eur")
    deductible = (
        brief.policy.deductible_eur
        if brief.policy is not None and brief.policy.deductible_eur is not None
        else 0.0
    )
    eligible: float | None = None
    amount_text = "montant inconnu"
    if isinstance(amount, (int, float)):
        eligible = round(max(0.0, float(amount) - float(deductible)), 2)
        amount_text = f"{float(amount):.0f} EUR"

    citations = ["ev-form-incident-date", "C-01", "C-05"]
    if _exists(brief, "ev-pdf-estimate-amount"):
        citations.append("ev-pdf-estimate-amount")
    if _exists(brief, "ev-policy-deductible"):
        citations.append("ev-policy-deductible")

    explanation = (
        f"Le sinistre du {date_text} est couvert par la garantie collision. "
        f"Le devis de {amount_text}, moins la franchise de "
        f"{float(deductible):.0f} EUR, donne un montant eligible de "
        f"{eligible if eligible is not None else 0.0:.0f} EUR."
    )
    return RuleOutcome(
        decision=DecisionKind.COVERED,
        route=Route.AUTOMATIC,
        citations=citations,
        confidence=0.9,
        explanation=explanation,
        eligible_amount_eur=eligible,
    )


def deterministic_proposal(brief: ArbiterBrief) -> ArbiterProposal:
    """The fallback proposal used when the language model is unavailable or invalid."""
    return evaluate_rules(brief).as_proposal()
