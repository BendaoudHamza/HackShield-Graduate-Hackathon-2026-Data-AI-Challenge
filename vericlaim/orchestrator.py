"""Deterministic coordinator: validate -> specialists in parallel -> EvidenceStore -> checks -> blind arbiter.

Code (not a model) decides the steps. Any specialist failure becomes an error state and the run always finishes.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from vericlaim import arbiter, fraud, rag
from vericlaim.agents import estimate_agent, form_agent, image_agent
from vericlaim.letter import generate_letter
from vericlaim.models import AgentError, Consistency, Decision, EvidenceStore, Fraud, PipelineResult
from vericlaim.validation import validate_inputs

IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg"}
ESTIMATE_EXTS = {".txt", ".pdf"}


async def _specialist(path: Path, claim: dict):
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return await image_agent.run(claim, {path.name: path})
    if ext in ESTIMATE_EXTS:
        return await asyncio.to_thread(estimate_agent.run, path)
    raise AgentError("invalid_input", f"{path.name}: unsupported file type")


async def process_claim(claim: dict, policy: dict, base_dir: Path) -> PipelineResult:
    cid = str(claim.get("claim_id", "unknown")) if isinstance(claim, dict) else "unknown"
    problems = validate_inputs(claim, policy)
    if problems:
        store = EvidenceStore(claim_id=cid, evidences=[], fraud=Fraud(score=0, assessed=False),
                              consistency=Consistency(status="ambiguous", issues=problems))
        decision = Decision(claim_id=cid, decision="undetermined", route="human_review", fraud_score=None,
                            fraud_signals=[], eligible_amount_eur=None, citations=[], confidence=0,
                            needs_human_review=True, explanation="Invalid input: " + "; ".join(problems))
        return PipelineResult(decision=decision, evidence_store=store.model_dump(), status="invalid_input",
                              errors=[f"invalid_input: {p}" for p in problems])

    # Specialists run in parallel; each failure is recorded, never fatal.
    paths = [base_dir / a for a in claim["attachments"]]
    outcomes = await asyncio.gather(*(_specialist(p, claim) for p in paths), return_exceptions=True)
    evidences, errors, codes = form_agent.run(claim, policy), [], []
    for path, out in zip(paths, outcomes):
        if isinstance(out, AgentError):
            errors.append(f"{out.code}: {out.detail}")
            codes.append(out.code)
        elif isinstance(out, BaseException):
            errors.append(f"extraction_failed: {path.name}: {type(out).__name__}: {out}")
            codes.append("extraction_failed")
        else:
            evidences += out

    fraud_result = fraud.assess(evidences, errors)
    store = EvidenceStore(claim_id=cid, evidences=evidences, fraud=fraud_result,
                          consistency=fraud.audit(evidences, fraud_result, errors))

    try:
        store.evidences.extend(rag.retrieve(store))
    except (OSError, ValueError) as exc:
        errors.append(f"extraction_failed: contract retrieval: {exc}")
        codes.append("extraction_failed")

    decision = arbiter.arbitrate(store)  # sees the store only
    bad = arbiter.invalid_citations(decision, store)
    if bad:  # reject: never ship a decision that cites something that does not exist
        errors.append(f"citation_invalid: {', '.join(bad)}")
        codes.append("citation_invalid")
        decision = decision.model_copy(update={
            "decision": "undetermined", "route": "human_review", "needs_human_review": True,
            "citations": [c for c in decision.citations if c not in bad],
            "eligible_amount_eur": None, "confidence": 0,
            "explanation": f"Human review required. Missing or invalid citations: {', '.join(bad)}."})

    status = codes[0] if codes else ("ok" if decision.route == "automatic" else "needs_human_review")
    # Token usage is stored once per image, on its "-area" evidence.
    usage = [e.attributes["meta"] for e in evidences
             if e.evidence_id.endswith("-area") and "prompt_tokens" in e.attributes.get("meta", {})]
    return PipelineResult(decision=decision, evidence_store=store.model_dump(), status=status, errors=errors,
                          usage=usage, letter=None if bad else generate_letter(decision, store))


if __name__ == "__main__":
    # python -m vericlaim.orchestrator <split-dir> <claim_id>
    if len(sys.argv) != 3:
        sys.exit("usage: python -m vericlaim.orchestrator data/synthetic-dataset CLM-SYN-001")
    base = Path(sys.argv[1])
    claim = next(c for c in json.loads((base / "claims.json").read_text()) if c["claim_id"] == sys.argv[2])
    policies = json.loads((base / "policies.json").read_text())
    policy = next((p for p in policies if p.get("policy_id") == claim.get("policy_id")), {})
    print(json.dumps(asyncio.run(process_claim(claim, policy, base)).model_dump(), indent=2, ensure_ascii=False))
