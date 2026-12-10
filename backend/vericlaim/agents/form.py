"""Form agent: turns the declared facts and the policy terms into evidences (no LLM needed).

The claim form is already structured, so extraction is deterministic. Each evidence states a
fact *as declared* (confidence 1.0 = certain that it was declared, not that it is true; truth
is checked later by the consistency and fraud agents).

Policy facts use ``source_type="contract"`` and ``ev-policy-*`` ids, like the organizers'
expected EvidenceStore (``ev-policy-collision-coverage``).
"""

from __future__ import annotations

from vericlaim.rag.text import normalize
from vericlaim.schemas import AgentOutput, Claim, ErrorRecord, Evidence

AGENT = "agent.form"

#: Raw coverage labels (accent-free, lowercase) -> canonical coverage codes.
COVERAGE_ALIASES: dict[str, str] = {
    "collision_damage": "collision_damage",
    "collision": "collision_damage",
    "dommages collision": "collision_damage",
    "theft": "theft",
    "vol": "theft",
    "glass": "glass",
    "bris de glace": "glass",
    "third_party_liability": "third_party_liability",
    "responsabilite civile": "third_party_liability",
}


def normalize_coverage(label: str) -> str:
    """Map a raw coverage label to its canonical code (unknown labels are slugified)."""
    key = normalize(label).strip()
    return COVERAGE_ALIASES.get(key, key.replace(" ", "_"))


def _ref(claim: Claim, pointer: str) -> str:
    """JSON-pointer-like reference into the claim form."""
    return f"{claim.claim_id}#/{pointer}"


async def run_form_agent(claim: Claim) -> AgentOutput:
    """Build the form and policy evidences of ``claim``."""
    inc = claim.incident
    evidences = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref=_ref(claim, "incident/date"),
            claim=f"The declared incident date is {inc.date.isoformat()}.",
            confidence=1.0,
            attributes={"incident_date": inc.date.isoformat()},
        ),
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref=_ref(claim, "incident/description"),
            claim=f'The claimant describes the incident as: "{inc.description}"',
            confidence=1.0,
            attributes={"description": inc.description, "location": inc.location},
        ),
    ]
    if inc.type:
        evidences.append(
            Evidence(
                evidence_id="ev-form-incident-type",
                source_type="form",
                source_ref=_ref(claim, "incident/type"),
                claim=f"The declared incident type is '{inc.type}'.",
                confidence=1.0,
                attributes={"incident_type": inc.type},
            )
        )
    if claim.estimated_amount_eur is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-form-declared-amount",
                source_type="form",
                source_ref=_ref(claim, "estimated_amount_eur"),
                claim=f"The claimant declares an estimated amount of "
                f"{claim.estimated_amount_eur:g} EUR.",
                confidence=1.0,
                attributes={"amount_eur": claim.estimated_amount_eur},
            )
        )
    if claim.declared_at is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-form-declared-at",
                source_type="form",
                source_ref=_ref(claim, "declared_at"),
                claim=f"The claim was declared on {claim.declared_at.date().isoformat()}.",
                confidence=1.0,
                attributes={"declared_at": claim.declared_at.isoformat()},
            )
        )

    errors: list[ErrorRecord] = []
    policy = claim.policy
    if policy is None:
        evidences.append(
            Evidence(
                evidence_id="ev-policy-not-found",
                source_type="contract",
                source_ref=f"policies#{claim.policy_id}",
                claim=f"Policy {claim.policy_id} could not be found; coverage cannot be checked.",
                confidence=1.0,
                attributes={"policy_id": claim.policy_id},
            )
        )
        errors.append(
            ErrorRecord(
                state="needs_human_review",
                source=AGENT,
                message=f"policy {claim.policy_id} missing",
            )
        )
        return AgentOutput(agent=AGENT, evidences=evidences, errors=errors)

    codes = sorted({normalize_coverage(c) for c in policy.coverage})
    evidences.append(
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=f"policies#{policy.policy_id}/coverage",
            claim=f"Policy {policy.policy_id} covers: {', '.join(codes) or 'nothing listed'}.",
            confidence=1.0,
            attributes={"policy_id": policy.policy_id, "coverage": codes, "raw": policy.coverage},
        )
    )
    evidences.append(
        Evidence(
            evidence_id="ev-policy-deductible",
            source_type="contract",
            source_ref=f"policies#{policy.policy_id}/deductible_eur",
            claim=f"The deductible of policy {policy.policy_id} is {policy.deductible_eur:g} EUR.",
            confidence=1.0,
            attributes={"deductible_eur": policy.deductible_eur},
        )
    )
    active = policy.is_active_on(inc.date)
    if active is not None:
        state = "within" if active else "outside"
        evidences.append(
            Evidence(
                evidence_id="ev-policy-period",
                source_type="contract",
                source_ref=f"policies#{policy.policy_id}/effective",
                claim=(
                    f"Policy {policy.policy_id} is effective from {policy.effective_from} to "
                    f"{policy.effective_to}; the incident date {inc.date} is {state} this period."
                ),
                confidence=1.0,
                attributes={
                    "effective_from": str(policy.effective_from),
                    "effective_to": str(policy.effective_to),
                    "incident_within_period": active,
                },
            )
        )
    return AgentOutput(agent=AGENT, evidences=evidences, errors=errors)
