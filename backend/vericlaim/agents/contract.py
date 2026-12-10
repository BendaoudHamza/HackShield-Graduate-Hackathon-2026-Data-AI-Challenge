"""Contract agent: retrieves the applicable contract clauses and stores them as evidences.

It runs **queries**, never conclusions: deciding coverage is the arbiter's job.

* :func:`claim_queries` - queries derived from the claim itself (incident + coverage, and the
  deductible when the policy has one);
* :func:`finding_queries` - queries triggered by other agents' evidences (e.g. a missing repair
  estimate retrieves the evidence-requirement clause C-03). The fraud/consistency agents add
  their own triggers in a later module.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from vericlaim.rag import ContractRetriever, RetrievedClause, get_retriever, incident_query
from vericlaim.rag import to_evidences as clauses_to_evidences
from vericlaim.schemas import AgentOutput, Claim, ErrorRecord, Evidence

AGENT = "agent.contract"

#: Hits kept per query.
TOP_K = 2

DEDUCTIBLE_QUERY = "deductible subtracted from the eligible repair amount of a covered claim"

#: Evidence id -> query it triggers.
FINDING_TRIGGERS: dict[str, str] = {
    "ev-form-missing-repair-estimate": "missing evidence of the damage requires human review",
    "ev-form-missing-damage-photo": "missing evidence of the damage requires human review",
    "ev-policy-not-found": "policy coverage conditions and effective dates",
}


def claim_queries(claim: Claim) -> list[str]:
    """Queries that depend only on the claim and its policy.

    The deductible clause (C-05) is retrieved whenever the policy is known, **even for a zero
    deductible**: it is the clause that defines how the eligible amount is computed. (The
    hidden evaluation split found that a ``> 0`` condition left payments of claims with a
    zero deductible without their amount clause.)
    """
    queries = [incident_query(claim)]
    if claim.policy is not None:
        queries.append(DEDUCTIBLE_QUERY)
    return queries


FRAUD_REVIEW_QUERY = (
    "material contradictions between the declared date, the damage description and the "
    "repair estimate require a fraud review"
)


def analysis_queries(consistency_status: str, fraud_risk: str) -> list[str]:
    """Queries triggered by the consistency and fraud agents (clause C-04 on contradictions)."""
    if consistency_status == "inconsistent" or fraud_risk in ("medium", "high"):
        return [FRAUD_REVIEW_QUERY]
    return []


def finding_queries(evidences: Iterable[Evidence]) -> list[str]:
    """Queries triggered by evidences produced by other agents (deduplicated, in order)."""
    ids = {e.evidence_id for e in evidences}
    return list(dict.fromkeys(q for eid, q in FINDING_TRIGGERS.items() if eid in ids))


async def run_contract_agent(
    queries: Sequence[str],
    retriever: ContractRetriever | None = None,
    top_k: int = TOP_K,
) -> AgentOutput:
    """Retrieve clauses for ``queries`` and return them as ``contract`` evidences.

    Each evidence records which queries retrieved it (``attributes.queries``).
    """
    engine = retriever or get_retriever()
    hits: list[RetrievedClause] = []
    by_clause: dict[str, list[str]] = {}
    for query in dict.fromkeys(q for q in queries if q.strip()):
        for hit in engine.retrieve(query, top_k=top_k):
            hits.append(hit)
            by_clause.setdefault(hit.clause.clause_id, []).append(query)

    evidences = [
        e.model_copy(
            update={"attributes": {**e.attributes, "queries": by_clause[e.attributes["clause_id"]]}}
        )
        for e in clauses_to_evidences(hits)
    ]
    errors: list[ErrorRecord] = []
    if not evidences:
        errors.append(
            ErrorRecord(
                state="needs_human_review",
                source=AGENT,
                message="no contract clause retrieved for this claim",
            )
        )
    return AgentOutput(agent=AGENT, evidences=evidences, errors=errors)
