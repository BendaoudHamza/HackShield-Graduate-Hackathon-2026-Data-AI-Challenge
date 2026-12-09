"""Blind Arbiter: consumes EXCLUSIVELY a schema-validated EvidenceStore (never raw files)."""

from __future__ import annotations

import json

from vericlaim.arbiter.citation_guard import extract_store_clause_ids
from vericlaim.llm.groq_client import GroqClient, GroqCloudError
from vericlaim.models.schemas import CallTelemetry, EvidenceStore, RawArbiterOutput
from vericlaim.models.validator import validate_evidence_store

ARBITER_SYSTEM_PROMPT = """You are VeriClaim's Blind Insurance Arbiter.
You NEVER access raw documents or raw images; you decide strictly from the validated EvidenceStore JSON.

STRICT RULES:
1. Cite ONLY exact `evidence_id` values present in `evidences[].evidence_id` and exact `clause_id` values (e.g. "C-01", "C-02", "C-03", "C-04", "C-05") present in contract evidences. NEVER invent an ID.
2. NEVER state that fraud is proven or certain. High fraud scores or material contradictions require `decision="undetermined"` and `route="fraud_review"` citing `C-04`.
3. Missing required damage/repair evidence without proven exclusion requires `decision="undetermined"` and `route="human_review"` citing `C-03`.
4. Excluded perils (such as `mechanical_failure` without collision or uncovered peril/expired policy) require `decision="not_covered"` and `route="automatic"` citing `C-02`.
5. Consistent covered claims with complete evidence require `decision="covered"` and `route="automatic"` citing `C-01` and `C-05` (mentioning repair amount minus deductible).
6. Return a single JSON object only."""

ARBITER_USER_TEMPLATE = """EVIDENCE STORE JSON:
{store_json}

ALLOWED EVIDENCE IDS: {allowed_ev_ids}
ALLOWED CLAUSE IDS: {allowed_clause_ids}
{feedback_block}
Return JSON matching this exact schema:
{{
  "decision": "covered" | "not_covered" | "undetermined",
  "route": "automatic" | "human_review" | "fraud_review",
  "evidence_citations": ["ev-..."],
  "clause_citations": ["C-..."],
  "confidence": 0.0 to 1.0,
  "explanation": "Concise, traceable decision rationale referencing the evidence and policy clauses."
}}"""


def _deterministic_fallback_arbiter(store: EvidenceStore) -> RawArbiterOutput:
    """Pure EvidenceStore fallback used only if the cloud LLM endpoint is unreachable."""
    ev_ids = [ev.evidence_id for ev in store.evidences if ev.source_type != "contract"]
    clause_ids = sorted(extract_store_clause_ids(store))

    if "C-02" in clause_ids:
        return RawArbiterOutput(
            decision="not_covered",
            route="automatic",
            evidence_citations=ev_ids[:3] or [store.evidences[0].evidence_id],
            clause_citations=["C-02"],
            confidence=0.93,
            explanation="Claim is not covered: declared peril is excluded under policy Clause C-02.",
        )
    if store.consistency.status == "inconsistent" or store.fraud.score >= 0.50 or "C-04" in clause_ids:
        return RawArbiterOutput(
            decision="undetermined",
            route="fraud_review",
            evidence_citations=ev_ids[:4],
            clause_citations=[c for c in ("C-01", "C-04") if c in clause_ids] or clause_ids,
            confidence=0.86,
            explanation=(
                "Material cross-modal contradictions detected across submitted evidences; "
                "routed to specialist fraud review under Clause C-04 without automatic accusation."
            ),
        )
    if store.consistency.status == "ambiguous" or "C-03" in clause_ids:
        return RawArbiterOutput(
            decision="undetermined",
            route="human_review",
            evidence_citations=ev_ids[:3],
            clause_citations=["C-03"] if "C-03" in clause_ids else clause_ids,
            confidence=0.82,
            explanation=(
                "Supporting repair or damage evidence is incomplete; routed to human review under Clause C-03."
            ),
        )
    return RawArbiterOutput(
        decision="covered",
        route="automatic",
        evidence_citations=ev_ids[:4],
        clause_citations=[c for c in ("C-01", "C-05") if c in clause_ids] or clause_ids,
        confidence=0.92,
        explanation="Covered collision verified across form, image, and repair estimate; deductible applied under Clauses C-01 and C-05.",
    )


def run_blind_arbiter(
    store: EvidenceStore,
    client: GroqClient,
    feedback_message: str | None = None,
) -> tuple[RawArbiterOutput, CallTelemetry | None]:
    """Execute arbitration strictly over a validated EvidenceStore object."""
    # Enforce schema boundary prior to reading store
    validate_evidence_store(store)

    allowed_ev_ids = sorted(store.evidence_ids())
    allowed_clause_ids = sorted(extract_store_clause_ids(store))
    feedback_block = (
        f"\nCORRECTION REQUIRED FROM PREVIOUS ATTEMPT:\n{feedback_message}\n"
        if feedback_message
        else ""
    )

    if not client.is_configured:
        return _deterministic_fallback_arbiter(store), None

    try:
        parsed, tel = client.chat_json(
            stage="blind_arbiter" if not feedback_message else "blind_arbiter_retry",
            model=client.settings.arbiter_model,
            system_prompt=ARBITER_SYSTEM_PROMPT,
            user_prompt=ARBITER_USER_TEMPLATE.format(
                store_json=json.dumps(store.to_contract_dict(), indent=2, ensure_ascii=False),
                allowed_ev_ids=allowed_ev_ids,
                allowed_clause_ids=allowed_clause_ids,
                feedback_block=feedback_block,
            ),
            max_tokens=700,
            use_cache=None if not feedback_message else False,
        )
        output = RawArbiterOutput(
            decision=parsed.get("decision", "undetermined"),
            route=parsed.get("route", "human_review"),
            evidence_citations=[str(x) for x in (parsed.get("evidence_citations") or [])],
            clause_citations=[str(x) for x in (parsed.get("clause_citations") or [])],
            confidence=max(0.0, min(1.0, float(parsed.get("confidence", 0.85)))),
            explanation=str(parsed.get("explanation") or "Decision rendered from EvidenceStore."),
        )
        return output, tel
    except (GroqCloudError, ValueError):
        fb = _deterministic_fallback_arbiter(store)
        return fb, CallTelemetry(
            stage="blind_arbiter_fallback",
            model="deterministic-evidencestore-fallback",
            latency_ms=0.5,
            fallback_used=True,
        )
