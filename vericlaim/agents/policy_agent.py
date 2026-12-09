"""Agent police : faits contractuels du dossier (garanties, periode, franchise)."""

from __future__ import annotations

from ..models import Claim, Evidence, PipelineIssue
from ..text_utils import parse_date


def run(claim: Claim) -> tuple[list[Evidence], list[PipelineIssue]]:
    pol = claim.policy
    if pol is None:
        return [], []
    ref = f"policy:{pol.policy_id}"
    ev = [
        Evidence(
            evidence_id="ev-policy-coverage", source_type="contract",
            source_ref=f"{ref}#coverage",
            claim=f"La police {pol.policy_id} couvre : {', '.join(pol.coverage) or 'aucune garantie listee'}.",
            confidence=1.0,
            attributes={"kind": "policy_coverage", "policy_id": pol.policy_id, "coverage": pol.coverage},
        ),
        Evidence(
            evidence_id="ev-policy-deductible", source_type="contract",
            source_ref=f"{ref}#deductible_eur",
            claim=f"La franchise de la police est de {pol.deductible_eur:g} EUR.",
            confidence=1.0,
            attributes={"kind": "deductible", "deductible_eur": pol.deductible_eur},
        ),
    ]

    start, end = parse_date(pol.effective_from), parse_date(pol.effective_to)
    incident = parse_date(claim.incident_date)
    if start or end:
        in_period = None
        if incident:
            in_period = (start is None or incident >= start) and (end is None or incident <= end)
        days_since_start = (incident - start).days if (incident and start) else None
        txt = f"La police est en vigueur du {pol.effective_from or '?'} au {pol.effective_to or '?'}"
        if in_period is not None:
            txt += "; le sinistre " + ("tombe dans" if in_period else "est HORS de") + " cette periode."
        ev.append(Evidence(
            evidence_id="ev-policy-period", source_type="contract",
            source_ref=f"{ref}#effective_dates", claim=txt, confidence=1.0,
            attributes={"kind": "policy_period", "effective_from": pol.effective_from,
                        "effective_to": pol.effective_to, "incident_in_period": in_period,
                        "days_since_start": days_since_start},
        ))
    return ev, []
