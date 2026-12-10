"""Query builders turning claim facts into retrieval queries.

The incident query combines *what happened* (incident type and description) with *what the
policy covers* (coverage codes). Coverage codes such as ``collision_damage`` carry the
contract's own vocabulary, which makes the lexical match with the right clause much stronger
than the free-text description alone.

Queries about missing evidence, contradictions or the deductible depend on findings of other
agents; the contract agent builds them from those findings.
"""

from __future__ import annotations

from vericlaim.schemas import Claim


def incident_query(claim: Claim) -> str:
    """Build the coverage query of a claim: incident type + policy coverage + description."""
    coverage = claim.policy.coverage if claim.policy else []
    parts = [claim.incident.type, *coverage, claim.incident.description]
    return " ".join(p for p in parts if p)
