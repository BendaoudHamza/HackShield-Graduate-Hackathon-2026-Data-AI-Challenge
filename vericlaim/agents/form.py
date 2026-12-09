"""Form agent: turns declared claim fields into evidences."""

from vericlaim.agents.base import Agent, AgentOutcome, claim_ref
from vericlaim.lexicon import SEVERITY_TERMS, ZONE_TERMS, find_terms
from vericlaim.models import ClaimInput, Evidence


class FormAgent(Agent):
    """Reads the claim form only (no attachments)."""

    name = "form"

    def _run(self, claim: ClaimInput) -> AgentOutcome:
        evs = [
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref=claim_ref(claim, "/incident/date", "/incident/date"),
                claim=f"The declared incident date is {claim.incident_date.isoformat()}.",
                confidence=1.0,
                attributes={"incident_date": claim.incident_date.isoformat()},
            )
        ]
        if claim.incident_type:
            evs.append(
                Evidence(
                    evidence_id="ev-form-incident-type",
                    source_type="form",
                    source_ref=claim_ref(claim, "/incident/type", "/incident/type"),
                    claim=f"The declared incident type is '{claim.incident_type}'.",
                    confidence=1.0,
                    attributes={"incident_type": claim.incident_type},
                )
            )
        if claim.declared_amount_eur is not None:
            evs.append(
                Evidence(
                    evidence_id="ev-form-declared-amount",
                    source_type="form",
                    source_ref=claim_ref(claim, "/incident/estimated_amount_eur", "/estimated_amount_eur"),
                    claim=f"The claimant declares an estimated amount of {claim.declared_amount_eur:g} EUR.",
                    confidence=1.0,
                    attributes={
                        "amount_eur": claim.declared_amount_eur,
                        "declared_amount_eur": claim.declared_amount_eur,
                    },
                )
            )
        evs.append(self._description(claim))
        if claim.source_format == "A" and claim.declared_at is not None:
            evs.append(
                Evidence(
                    evidence_id="ev-form-declared-at",
                    source_type="form",
                    source_ref=claim_ref(claim, "/declared_at", "/declared_at"),
                    claim=f"The claim was declared at {claim.declared_at.isoformat()}.",
                    confidence=1.0,
                    attributes={"declared_at": claim.declared_at.isoformat()},
                )
            )
        return AgentOutcome(evidences=evs, detail=f"{len(evs)} form evidences")

    @staticmethod
    def _description(claim: ClaimInput) -> Evidence:
        ref = claim_ref(claim, "/incident/description", "/incident/description")
        if not claim.description:
            return Evidence(
                evidence_id="ev-form-description",
                source_type="form",
                source_ref=ref,
                claim="The incident description is missing.",
                confidence=1.0,
                attributes={"present": False, "severity_words": [], "severity_hint": None, "zone_tags": []},
            )
        severity_tags, severity_words = find_terms(claim.description, SEVERITY_TERMS)
        zone_tags, _ = find_terms(claim.description, ZONE_TERMS)
        hint = "major" if "major" in severity_tags else ("minor" if "minor" in severity_tags else None)
        return Evidence(
            evidence_id="ev-form-description",
            source_type="form",
            source_ref=ref,
            claim=f'The claimant describes the incident as: "{claim.description}"',
            confidence=1.0,
            attributes={
                "present": True,
                "text": claim.description,
                "severity_words": severity_words,
                "severity_hint": hint,
                "zone_tags": zone_tags,
            },
        )
