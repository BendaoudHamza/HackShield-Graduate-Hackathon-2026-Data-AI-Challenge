"""Arbiter brief: the only information the decision layer receives.

The brief is assembled from the evidence store, the parsed clauses and the computed
audit and fraud summaries. Raw attachments are never part of it; the blindness test
runs the decision layer with the raw files deleted to prove the decision does not
depend on them.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.consistency import AuditReport
from vericlaim.contracts.claim import Policy
from vericlaim.contracts.evidence import Evidence, EvidenceStore
from vericlaim.fraud.aggregator import FraudAssessment
from vericlaim.reasoning.clauses import ClauseRegistry


class ClauseBrief(BaseModel):
    """A clause as presented to the arbiter."""

    model_config = ConfigDict(extra="forbid")

    clause_id: str
    title: str
    text: str


class PolicyFacts(BaseModel):
    """The policy facts the arbiter may rely on."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float | None = None
    effective_from: str | None = None
    effective_to: str | None = None


class ArbiterBrief(BaseModel):
    """Everything the arbiter sees, and nothing else."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    evidences: list[Evidence] = Field(default_factory=list)
    clauses: list[ClauseBrief] = Field(default_factory=list)
    policy: PolicyFacts | None = None
    audit_issues: list[str] = Field(default_factory=list)
    audit_codes: list[str] = Field(default_factory=list)
    consistency_status: str = "consistent"
    fraud_score: float = 0.0
    fraud_status: str = "assessable"
    fraud_band: str = "low"
    fraud_summary: list[str] = Field(default_factory=list)


def build_brief(
    store: EvidenceStore,
    registry: ClauseRegistry,
    policy: Policy | None,
    audit: AuditReport,
    fraud: FraudAssessment,
) -> ArbiterBrief:
    """Assemble the blind decision brief from computed structures."""
    policy_facts: PolicyFacts | None = None
    if policy is not None:
        policy_facts = PolicyFacts(
            policy_id=policy.policy_id,
            coverage=list(policy.coverage),
            deductible_eur=float(policy.deductible_eur),
            effective_from=policy.effective_from.isoformat(),
            effective_to=policy.effective_to.isoformat(),
        )
    else:
        coverage_raw = store.attribute("ev-policy-coverage", "coverage")
        deductible_raw = store.attribute("ev-policy-deductible", "deductible_eur")
        policy_reference = store.attribute("ev-form-policy-reference", "policy_id")
        coverage = (
            [str(item) for item in coverage_raw]
            if isinstance(coverage_raw, list)
            else []
        )
        if coverage or isinstance(deductible_raw, (int, float)):
            policy_facts = PolicyFacts(
                policy_id=str(policy_reference) if policy_reference else None,
                coverage=coverage,
                deductible_eur=(
                    float(deductible_raw)
                    if isinstance(deductible_raw, (int, float))
                    else None
                ),
            )
    return ArbiterBrief(
        claim_id=store.claim_id,
        evidences=list(store.evidences),
        clauses=[
            ClauseBrief(
                clause_id=clause.clause_id,
                title=clause.title,
                text=clause.text,
            )
            for clause in registry.all()
        ],
        policy=policy_facts,
        audit_issues=audit.issue_strings(),
        audit_codes=sorted(audit.codes),
        consistency_status=audit.status.value,
        fraud_score=fraud.score,
        fraud_status=fraud.status.value,
        fraud_band=fraud.band,
        fraud_summary=fraud.summary(),
    )
