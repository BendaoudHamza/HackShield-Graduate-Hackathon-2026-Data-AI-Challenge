"""Policy agent: evidences about the resolved policy (period, coverage, deductible)."""

from vericlaim.agents.base import Agent, AgentOutcome
from vericlaim.models import ClaimInput, ErrorState, Evidence, Policy, StageError

INCIDENT_TYPE_TO_COVERAGE = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
    "glass_breakage": "glass",
    "third_party": "third_party_liability",
}


class PolicyAgent(Agent):
    """Reads the policy attached to the claim (embedded in format A, policies.json in format B)."""

    name = "policy"

    def _run(self, claim: ClaimInput) -> AgentOutcome:
        policy = claim.policy
        if policy is None:
            err = StageError(
                state=ErrorState.INVALID_INPUT, detail="no policy could be resolved for this claim"
            )
            return AgentOutcome(status="failed", detail="no policy", errors=[err])
        ref = (
            f"{claim.source_file or 'claim.json'}#/policy"
            if claim.source_format == "A"
            else f"policies.json#{policy.policy_id}"
        )
        evs = [
            self._period(claim, policy, ref),
            self._coverage(claim, policy, ref),
            self._deductible(policy, ref),
        ]
        return AgentOutcome(evidences=evs, detail=f"policy {policy.policy_id}")

    @staticmethod
    def _period(claim: ClaimInput, policy: Policy, ref: str) -> Evidence:
        start, end = policy.effective_from, policy.effective_to
        if start is None or end is None:
            return Evidence(
                evidence_id="ev-policy-period",
                source_type="contract",
                source_ref=ref,
                claim=f"The effective period of policy {policy.policy_id} is not specified.",
                confidence=0.5,
                attributes={"effective_from": None, "effective_to": None, "incident_within_period": None},
            )
        within = start <= claim.incident_date <= end
        return Evidence(
            evidence_id="ev-policy-period",
            source_type="contract",
            source_ref=ref,
            claim=(
                f"Policy {policy.policy_id} is effective from {start.isoformat()} to {end.isoformat()}; "
                f"the incident date {claim.incident_date.isoformat()} is {'within' if within else 'outside'} "
                "this period."
            ),
            confidence=1.0,
            attributes={
                "effective_from": start.isoformat(),
                "effective_to": end.isoformat(),
                "incident_date": claim.incident_date.isoformat(),
                "incident_within_period": within,
            },
        )

    @staticmethod
    def _coverage(claim: ClaimInput, policy: Policy, ref: str) -> Evidence:
        key = INCIDENT_TYPE_TO_COVERAGE.get((claim.incident_type or "").lower())
        covered = None if claim.incident_type is None else (key is not None and key in policy.coverage)
        listed = ", ".join(policy.coverage) or "none"
        if claim.incident_type is None:
            suffix = "The incident type is not declared."
        elif key is None:
            suffix = f"No coverage key matches the incident type '{claim.incident_type}'."
        else:
            suffix = f"The coverage '{key}' is {'included' if covered else 'not included'}."
        return Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=ref,
            claim=f"Policy {policy.policy_id} covers: {listed}. {suffix}",
            confidence=1.0,
            attributes={
                "product": policy.product,
                "coverage": policy.coverage,
                "incident_type": claim.incident_type,
                "coverage_key": key,
                "incident_type_covered": covered,
            },
        )

    @staticmethod
    def _deductible(policy: Policy, ref: str) -> Evidence:
        return Evidence(
            evidence_id="ev-policy-deductible",
            source_type="contract",
            source_ref=ref,
            claim=f"Policy {policy.policy_id} has a deductible of {policy.deductible_eur:g} EUR.",
            confidence=1.0,
            attributes={"deductible_eur": policy.deductible_eur},
        )
