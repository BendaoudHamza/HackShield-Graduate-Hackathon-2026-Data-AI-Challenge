"""Small helpers shared by the extraction agents."""

from __future__ import annotations

from vericlaim.models.intake import IntakeResult

# Confidence conventions (roadmap PDF, section 8-C).
CONFIDENCE_FORM = 1.0  # field read from the validated claim form or policy record
CONFIDENCE_MISSING = 1.0  # we are certain the item is absent
CONFIDENCE_REGEX = 0.99  # labelled field matched by a deterministic regex
CONFIDENCE_FAILED = 0.0  # extraction failed; attributes.status = "extraction_failed"


class IntakeNotProcessableError(ValueError):
    """An agent was given an intake result that must not be processed (invalid_input)."""


def require_processable(intake: IntakeResult) -> None:
    if not intake.can_proceed or intake.claim is None:
        raise IntakeNotProcessableError(
            f"claim {intake.claim_id or intake.source_ref} has intake status '{intake.status}' and cannot be processed"
        )


def slug(value: str) -> str:
    """Turn an enum value such as 'repair_estimate' into an id fragment: 'repair-estimate'."""
    return value.replace("_", "-").lower()
