"""Contractual reasoning for the synthetic motor policy."""

import json
from decimal import Decimal
from pathlib import Path

from pydantic import TypeAdapter

from app.schemas.contract_reasoning import (
    ClauseCitation,
    ContractReasoningInput,
    ContractReasoningResult,
    Policy,
)
from app.services.contract_retrieval import ContractIndex
from app.services.evidence_facts import (
    Fact,
    estimate_evidence as _estimate_evidence,
    evidence_ids as _ids,
    parse_date as _date,
    parse_money as _money,
    read_fact as _fact,
)

_POLICIES = TypeAdapter(list[Policy])

_CLAUSE_QUERIES = {
    "C-01": "collision damage covered policy effective dates",
    "C-02": "mechanical failure excluded without collision",
    "C-03": "missing evidence description damage human review",
    "C-04": "material contradictions date repair estimate fraud review",
    "C-05": "deductible subtracted from eligible repair amount",
}
_CONTRACT_REF = "auto-policy-synthetic.md"


class CitationInvalid(ValueError):
    """The retrieved clause or its supporting evidence failed validation."""


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _side(value: object) -> str | None:
    side = _text(value)
    return side if side in {"front", "rear", "left", "right", "lateral"} else None


def _boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


class ContractReasoner:
    def __init__(self, index: ContractIndex, policies: list[Policy]) -> None:
        self.index = index
        self.policies = {policy.policy_id: policy for policy in policies}
        if len(self.policies) != len(policies):
            raise ValueError("Duplicate policy identifier")

    @classmethod
    def from_dataset(cls, dataset_dir: Path) -> "ContractReasoner":
        markdown = (dataset_dir / "contracts" / _CONTRACT_REF).read_text(encoding="utf-8")
        policies = json.loads((dataset_dir / "policies.json").read_text(encoding="utf-8"))
        return cls(ContractIndex(markdown), _POLICIES.validate_python(policies))

    def _cite(
        self, data: ContractReasoningInput, clause_id: str, *facts: Fact | None,
    ) -> ClauseCitation:
        retrieved = {
            clause.clause_id: clause for clause in self.index.search(_CLAUSE_QUERIES[clause_id])
        }
        clause = retrieved.get(clause_id)
        if clause is None:
            raise CitationInvalid(f"Clause {clause_id} was not found in the contract search")
        ids = _ids(*facts)
        if not ids or not set(ids).issubset({item.evidence_id for item in data.evidences}):
            raise CitationInvalid(f"Clause {clause_id} lacks valid evidence references")
        return ClauseCitation(
            clause_id=clause_id,
            source_ref=f"{_CONTRACT_REF}#{clause_id}",
            quote=clause.text,
            evidence_ids=ids,
        )

    def reason(self, data: ContractReasoningInput) -> ContractReasoningResult:
        result = ContractReasoningResult(
            claim_id=data.claim_id, coverage_decision="undetermined",
            reason="policy_unavailable", explanation="Police d’assurance absente, ambiguë ou inconnue.",
        )
        policy_id = _fact(data, "form", "policy_id", _text)
        if policy_id is None or policy_id.value not in self.policies:
            return result
        policy = self.policies[policy_id.value]
        result.policy_id = policy.policy_id
        try:
            self._apply_policy(data, policy, policy_id, result)
        except CitationInvalid as exc:
            result.coverage_decision = "undetermined"
            result.reason = "citation_invalid"
            result.explanation = str(exc)
            result.eligible_amount_eur = None
            result.citations = []
        return result

    def _apply_policy(
        self, data: ContractReasoningInput, policy: Policy, policy_id: Fact[str],
        result: ContractReasoningResult,
    ) -> None:
        event = _fact(data, "form", "incident_type", _text)
        incident_date = _fact(data, "form", "incident_date", _date)
        result.reason = "insufficient_evidence"
        result.explanation = "Les preuves disponibles ne permettent pas de conclure sur la couverture."
        if event is None or incident_date is None:
            result.citations = [self._cite(data, "C-03", policy_id, event, incident_date)]
            return
        if event.value == "mechanical_failure":
            collision = _fact(data, "form", "collision_reported", _boolean)
            if collision is not None and collision.value is False:
                result.citations = [self._cite(data, "C-02", policy_id, event, collision)]
                result.coverage_decision = "not_covered"
                result.reason = "mechanical_failure_excluded"
                result.explanation = "La panne mécanique sans collision déclarée est exclue."
            else:
                result.citations = [self._cite(data, "C-03", policy_id, event, collision)]
            return
        if event.value != "collision":
            result.reason = "unsupported_incident"
            result.explanation = "Le corpus ne permet pas de statuer sur ce type d’incident."
            result.citations = []
            return

        collision_clause = self._cite(data, "C-01", policy_id, event, incident_date)
        if not policy.effective_from <= incident_date.value <= policy.effective_to:
            result.citations = [collision_clause]
            result.coverage_decision = "not_covered"
            result.reason = "outside_coverage_period"
            result.explanation = "La date déclarée est hors de la période de validité de la police."
            return
        if "collision_damage" not in policy.coverage:
            result.citations = [collision_clause]
            result.coverage_decision = "not_covered"
            result.reason = "collision_coverage_missing"
            result.explanation = "La police référencée ne comporte pas la garantie dommages collision."
            return

        estimate = _estimate_evidence(data)
        estimate_date = _fact(data, "pdf", "estimate_date", _date, evidence=estimate)
        if estimate_date is not None and estimate_date.value < incident_date.value:
            result.citations = [
                collision_clause, self._cite(data, "C-04", incident_date, estimate_date),
            ]
            result.reason = "estimate_precedes_incident"
            result.explanation = "Le devis précède le sinistre déclaré. La couverture reste indéterminée."
            return

        amount = _fact(data, "pdf", "amount_eur", _money, evidence=estimate)
        description = _fact(data, "form", "incident_description", _text)
        reported_side = _fact(data, "form", "damage_side", _side)
        observed_side = _fact(data, "image", "damage_side", _side)
        if amount is None or estimate_date is None:
            result.citations = [self._cite(data, "C-03", policy_id, event, incident_date)]
            result.explanation = "Un devis unique avec une date et un montant vérifiables est nécessaire."
            return
        if description is None or reported_side is None or observed_side is None:
            result.citations = [self._cite(data, "C-03", policy_id, event, incident_date)]
            result.explanation = "La description ou la zone de dommage ne permet pas de vérifier la concordance."
            return

        if not self._matching_damage(reported_side.value, observed_side.value):
            result.citations = [
                collision_clause, self._cite(data, "C-04", reported_side, observed_side),
            ]
            result.reason = "damage_inconsistent"
            result.explanation = "La zone de dommage observée ne concorde pas avec la zone déclarée."
            return

        result.citations = [
            self._cite(data, "C-01", policy_id, event, incident_date, description, reported_side, observed_side),
            self._cite(data, "C-05", policy_id, amount, estimate_date),
        ]
        result.coverage_decision = "covered"
        result.reason = "collision_covered"
        result.eligible_amount_eur = max(Decimal("0.00"), amount.value - policy.deductible_eur)
        result.explanation = (
            f"Collision couverte. Montant du devis de {amount.value:.2f} EUR "
            f"moins la franchise de {policy.deductible_eur:.2f} EUR, avec un minimum de zéro."
        )

    @staticmethod
    def _matching_damage(reported: str, observed: str) -> bool:
        return reported == observed or (reported == "lateral" and observed in {"left", "right"})
