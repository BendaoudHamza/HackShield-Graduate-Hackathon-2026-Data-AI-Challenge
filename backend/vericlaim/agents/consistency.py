"""Consistency agent: detects contradictions between evidences of different sources.

It reads **only evidences** (never raw files) and runs deterministic checks:

1. **Document relevance**: a repair estimate must concern the declared incident (a bodywork
   estimate cannot document an engine failure). An unrelated estimate is reported and excluded
   from the amount/date checks, because it cannot contradict an incident it does not describe.
2. **Amount**: declared amount vs repair estimate total.
3. **Dates**: repair estimate dated before the incident; claim declared before the incident;
   claim declared very late.
4. **Image vs declaration**: photos showing no damage while a collision is declared (needs the
   image agent, M6).

``major`` contradictions make the claim ``inconsistent``; ``minor`` ones ``ambiguous``.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import Field

from vericlaim.agents.evidence_index import EvidenceIndex
from vericlaim.rag.text import normalize
from vericlaim.schemas import (
    AgentOutput,
    ConsistencyAssessment,
    Contradiction,
    Evidence,
    StrictModel,
)

AGENT = "agent.consistency"

#: Declared/estimate ratio considered consistent (rounding, VAT, small extras).
AMOUNT_OK_RANGE = (0.8, 1.25)
#: Beyond this ratio (or below its inverse) the amount mismatch is major.
AMOUNT_MAJOR_RATIO = 3.0
#: Declaring the claim more than this many days after the incident is unusual.
LATE_DECLARATION_DAYS = 30

BODYWORK_TERMS = (
    "aile", "portiere", "porte", "pare-chocs", "pare chocs", "capot", "coffre", "carrosserie",
    "retroviseur", "bas de caisse", "door", "wing", "fender", "bumper", "hood", "bonnet",
    "panel", "bodywork", "quarter",
)  # fmt: skip
MECHANICAL_TERMS = (
    "mechanical", "engine", "gearbox", "transmission", "clutch", "moteur", "mecanique",
    "panne", "boite de vitesse", "embrayage",
)  # fmt: skip

ESTIMATE_AMOUNT = "ev-pdf-estimate-amount"
ESTIMATE_DATE = "ev-pdf-estimate-date"
ESTIMATE_ZONE = "ev-pdf-estimate-zone"
DECLARED_AMOUNT = "ev-form-declared-amount"
INCIDENT_DATE = "ev-form-incident-date"
INCIDENT_TYPE = "ev-form-incident-type"
INCIDENT_DESCRIPTION = "ev-form-incident-description"
DECLARED_AT = "ev-form-declared-at"


class ConsistencyResult(StrictModel):
    """Consistency block for the EvidenceStore plus the structured contradictions."""

    assessment: ConsistencyAssessment
    contradictions: list[Contradiction] = Field(default_factory=list)
    estimate_related: bool | None = Field(
        default=None, description="Whether the repair estimate documents this incident."
    )
    output: AgentOutput = Field(default_factory=lambda: AgentOutput(agent=AGENT))


def mentions(text: str, terms: Iterable[str]) -> bool:
    """True if the accent-free ``text`` contains any of ``terms``."""
    flat = normalize(text)
    return any(term in flat for term in terms)


def is_mechanical_incident(index: EvidenceIndex) -> bool:
    """True when the declared incident is a mechanical failure (type or description)."""
    incident_type = str(index.attr(INCIDENT_TYPE, "incident_type") or "")
    description = str(index.attr(INCIDENT_DESCRIPTION, "description") or "")
    return "mechanical" in incident_type or mentions(description, MECHANICAL_TERMS)


def estimate_is_related(index: EvidenceIndex) -> bool | None:
    """Whether the repair estimate concerns the declared incident (``None`` if undecidable)."""
    zones = index.attr(ESTIMATE_ZONE, "zones")
    if not zones:
        return None
    zones_text = " ".join(map(str, zones))
    bodywork = mentions(zones_text, BODYWORK_TERMS)
    mechanical_estimate = mentions(zones_text, MECHANICAL_TERMS)
    if is_mechanical_incident(index):
        return not (bodywork and not mechanical_estimate)
    return True


def _check_relevance(index: EvidenceIndex) -> tuple[bool | None, list[Contradiction]]:
    related = estimate_is_related(index)
    if related is False:
        zones = ", ".join(map(str, index.attr(ESTIMATE_ZONE, "zones")))
        return related, [
            Contradiction(
                code="estimate_unrelated",
                severity="minor",
                message=(
                    f"The repair estimate concerns bodywork ({zones}) while the declared incident "
                    "is a mechanical failure; it does not document this incident."
                ),
                evidence_ids=[
                    ESTIMATE_ZONE,
                    INCIDENT_TYPE if INCIDENT_TYPE in index else INCIDENT_DESCRIPTION,
                ],
            )
        ]
    return related, []


def _check_amount(index: EvidenceIndex) -> list[Contradiction]:
    declared = index.number(DECLARED_AMOUNT, "amount_eur")
    estimate = index.number(ESTIMATE_AMOUNT, "amount_eur")
    if declared is None or not estimate:
        return []
    ratio = declared / estimate
    low, high = AMOUNT_OK_RANGE
    if low <= ratio <= high:
        return []
    major = ratio >= AMOUNT_MAJOR_RATIO or ratio <= 1 / AMOUNT_MAJOR_RATIO
    return [
        Contradiction(
            # Declaring *less* than the estimate is reported but is not a fraud indicator.
            code="amount_mismatch" if ratio > 1 else "amount_under_declared",
            severity="major" if major else "minor",
            message=(
                f"The declared amount ({declared:g} EUR) is {ratio:.1f}x the repair estimate "
                f"total ({estimate:g} EUR)."
            ),
            evidence_ids=[DECLARED_AMOUNT, ESTIMATE_AMOUNT],
        )
    ]


def _check_dates(index: EvidenceIndex, use_estimate: bool) -> list[Contradiction]:
    found: list[Contradiction] = []
    incident = index.date(INCIDENT_DATE, "incident_date")
    if incident is None:
        return found
    estimate_date = index.date(ESTIMATE_DATE, "document_date")
    if use_estimate and estimate_date is not None and estimate_date < incident:
        found.append(
            Contradiction(
                code="estimate_before_incident",
                severity="major",
                message=(
                    f"The repair estimate is dated {estimate_date}, "
                    f"{(incident - estimate_date).days} day(s) before the declared incident "
                    f"({incident})."
                ),
                evidence_ids=[ESTIMATE_DATE, INCIDENT_DATE],
            )
        )
    declared_at = index.date(DECLARED_AT, "declared_at")
    if declared_at is not None:
        if declared_at < incident:
            found.append(
                Contradiction(
                    code="declared_before_incident",
                    severity="major",
                    message=(
                        f"The claim was declared on {declared_at}, before the incident "
                        f"({incident})."
                    ),
                    evidence_ids=[DECLARED_AT, INCIDENT_DATE],
                )
            )
        elif (declared_at - incident).days > LATE_DECLARATION_DAYS:
            found.append(
                Contradiction(
                    code="late_declaration",
                    severity="minor",
                    message=(
                        f"The claim was declared {(declared_at - incident).days} days after the "
                        "incident."
                    ),
                    evidence_ids=[DECLARED_AT, INCIDENT_DATE],
                )
            )
    return found


def _check_images(index: EvidenceIndex, evidences: list[Evidence]) -> list[Contradiction]:
    """Photos all showing no damage while a collision is declared (image agent output)."""
    images = [e for e in evidences if e.source_type == "image"]
    if not images or is_mechanical_incident(index):
        return []
    no_damage = [
        e for e in images
        if e.evidence_id.endswith("-no-damage") or e.attributes.get("damage_class") == "none"
    ]  # fmt: skip
    if len(no_damage) != len(images):
        return []
    return [
        Contradiction(
            code="no_visible_damage",
            severity="minor",
            message="A collision is declared but no photo shows visible damage.",
            evidence_ids=[e.evidence_id for e in no_damage][:5]
            + [INCIDENT_DESCRIPTION if INCIDENT_DESCRIPTION in index else INCIDENT_DATE],
        )
    ]


async def run_consistency_agent(evidences: Iterable[Evidence]) -> ConsistencyResult:
    """Run all consistency checks on the merged evidences of a claim."""
    items = list(evidences)
    index = EvidenceIndex(items)
    related, contradictions = _check_relevance(index)
    use_estimate = related is not False
    if use_estimate:
        contradictions += _check_amount(index)
    contradictions += _check_dates(index, use_estimate)
    contradictions += _check_images(index, items)

    if any(c.severity == "major" for c in contradictions):
        status = "inconsistent"
    elif contradictions:
        status = "ambiguous"
    else:
        status = "consistent"
    return ConsistencyResult(
        assessment=ConsistencyAssessment(
            status=status, issues=[c.as_text() for c in contradictions]
        ),
        contradictions=contradictions,
        estimate_related=related,
        output=AgentOutput(agent=AGENT),
    )
