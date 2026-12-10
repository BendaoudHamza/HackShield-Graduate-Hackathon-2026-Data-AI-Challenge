"""Settlement / escalation letter drafter (100% deterministic local mode + optional Ollama hook)."""

from __future__ import annotations

import httpx

from vericlaim.schemas import DecisionResult


def draft_letter_deterministic(result: DecisionResult) -> str:
    """Generate a traceable, non-accusatory settlement or escalation letter from DecisionResult."""
    cites_str = ", ".join(result.citations)
    if result.decision == "covered" and result.route == "automatic":
        return (
            f"Subject: Claim {result.claim_id} — Settlement Approval\n\n"
            f"Dear Policyholder,\n\n"
            f"Following automated verification of your automobile claim ({result.claim_id}), "
            f"your collision claim has been approved under policy clauses C-01 and C-05.\n"
            f"Eligible settlement amount (after deductible): {result.eligible_amount_eur:.2f} EUR.\n"
            f"Referenced evidence and clauses: {cites_str}.\n\n"
            f"Sincerely,\nVeriClaim Automated Claims Desk (Prototype)"
        )

    if result.decision == "not_covered":
        return (
            f"Subject: Claim {result.claim_id} — Coverage Determination (Not Covered)\n\n"
            f"Dear Policyholder,\n\n"
            f"After reviewing your claim ({result.claim_id}) against your active policy terms, "
            f"we are unable to extend coverage for this incident.\n"
            f"Reason: {result.explanation}\n"
            f"Referenced evidence and clauses: {cites_str}.\n\n"
            f"Sincerely,\nVeriClaim Automated Claims Desk (Prototype)"
        )

    if result.route == "fraud_review":
        return (
            f"Subject: Claim {result.claim_id} — Additional Verification Required\n\n"
            f"Dear Policyholder,\n\n"
            f"Your claim ({result.claim_id}) has been routed to a specialist adjuster for "
            f"additional verification because discrepancies were noted between submitted documents.\n"
            f"Note: Automated review indicators do not constitute any finding of wrongdoing.\n"
            f"Referenced evidence and clauses: {cites_str}.\n\n"
            f"Sincerely,\nVeriClaim Claims Review Team (Prototype)"
        )

    return (
        f"Subject: Claim {result.claim_id} — Human Adjuster Review Required\n\n"
        f"Dear Policyholder,\n\n"
        f"Your claim ({result.claim_id}) requires review by a claims specialist before a final "
        f"coverage determination can be issued.\n"
        f"Details: {result.explanation}\n"
        f"Referenced evidence and clauses: {cites_str}.\n\n"
        f"Sincerely,\nVeriClaim Claims Review Team (Prototype)"
    )


def draft_letter(
    result: DecisionResult,
    llm_mode: str = "local",
    ollama_url: str = "http://localhost:11434",
    llm_model: str = "llama3.2:3b",
) -> str:
    """Draft output letter locally; falls back cleanly to deterministic template if Ollama is off/unavailable."""
    base_letter = draft_letter_deterministic(result)
    if llm_mode != "ollama":
        return base_letter

    prompt = (
        "Rewrite the following insurance claim decision letter clearly and politely in English. "
        "Keep every figure, claim_id, and citation ID unchanged and never accuse the claimant of fraud.\n\n"
        f"{base_letter}"
    )
    try:
        resp = httpx.post(
            f"{ollama_url.rstrip('/')}/api/generate",
            json={"model": llm_model, "prompt": prompt, "stream": False},
            timeout=15.0,
        )
        if resp.status_code == 200:
            text = resp.json().get("response", "").strip()
            if text and result.claim_id in text:
                return text
    except Exception:
        pass
    return base_letter
