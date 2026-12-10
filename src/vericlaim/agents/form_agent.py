"""Form & policy specialist extracting structured evidence items from claim form and policy."""

from __future__ import annotations

from datetime import date

from vericlaim.schemas import ClaimInput, EvidenceItem, PolicyInput


def _parse_iso(d: str) -> date | None:
    try:
        return date.fromisoformat(d[:10])
    except ValueError:
        return None


def analyze_form_and_policy(
    claim: ClaimInput,
    policy: PolicyInput | None,
) -> list[EvidenceItem]:
    """Extract deterministic EvidenceItems from the claim form and policy metadata."""
    items: list[EvidenceItem] = []

    items.append(
        EvidenceItem(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref=f"claim:{claim.claim_id}#/incident/date",
            claim=f"Declared incident date is {claim.incident.date}.",
            confidence=1.0,
            attributes={"incident_date": claim.incident.date},
        )
    )

    items.append(
        EvidenceItem(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref=f"claim:{claim.claim_id}#/incident/type",
            claim=(
                f"Declared incident type is '{claim.incident.type}' "
                f"with description: {claim.incident.description}"
            ),
            confidence=0.98,
            attributes={
                "incident_type": claim.incident.type,
                "description": claim.incident.description,
                "location": claim.incident.location or "",
            },
        )
    )

    declared_amt = claim.resolved_declared_amount()
    if declared_amt is not None:
        items.append(
            EvidenceItem(
                evidence_id="ev-form-declared-amount",
                source_type="form",
                source_ref=f"claim:{claim.claim_id}#/estimated_amount_eur",
                claim=f"Policyholder declared an estimated repair amount of {declared_amt:.2f} EUR.",
                confidence=0.98,
                attributes={"declared_amount_eur": float(declared_amt)},
            )
        )

    if policy is not None:
        cov_list = list(policy.coverage)
        has_collision = "collision_damage" in cov_list
        items.append(
            EvidenceItem(
                evidence_id="ev-policy-coverage",
                source_type="contract",
                source_ref=f"policy:{policy.policy_id}#coverage",
                claim=(
                    f"Policy {policy.policy_id} ({policy.product}) includes coverages: "
                    f"{', '.join(cov_list)}; collision_damage={'active' if has_collision else 'absent'}."
                ),
                confidence=0.99,
                attributes={
                    "policy_id": policy.policy_id,
                    "product": policy.product,
                    "coverage": cov_list,
                    "has_collision_coverage": has_collision,
                },
            )
        )

        inc_d = _parse_iso(claim.incident.date)
        eff_from = _parse_iso(policy.effective_from)
        eff_to = _parse_iso(policy.effective_to)
        within_dates = (
            inc_d is not None
            and eff_from is not None
            and eff_to is not None
            and eff_from <= inc_d <= eff_to
        )
        policy_age_days = (inc_d - eff_from).days if (inc_d and eff_from) else None

        items.append(
            EvidenceItem(
                evidence_id="ev-policy-validity",
                source_type="contract",
                source_ref=f"policy:{policy.policy_id}#effective_dates",
                claim=(
                    f"Policy {policy.policy_id} is effective from {policy.effective_from} "
                    f"to {policy.effective_to}; incident date {claim.incident.date} is "
                    f"{'within' if within_dates else 'outside'} the active period."
                ),
                confidence=1.0,
                attributes={
                    "effective_from": policy.effective_from,
                    "effective_to": policy.effective_to,
                    "within_effective_dates": within_dates,
                    "policy_age_days": policy_age_days,
                },
            )
        )

        items.append(
            EvidenceItem(
                evidence_id="ev-policy-deductible",
                source_type="contract",
                source_ref=f"policy:{policy.policy_id}#deductible_eur",
                claim=f"Policy deductible is {policy.deductible_eur:.2f} EUR.",
                confidence=1.0,
                attributes={"deductible_eur": float(policy.deductible_eur)},
            )
        )

    return items
