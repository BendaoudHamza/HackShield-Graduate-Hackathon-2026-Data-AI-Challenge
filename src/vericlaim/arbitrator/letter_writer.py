"""Grounded settlement / review / decline draft letter generator."""

from __future__ import annotations

import time

from vericlaim.llm.client import LiteLLMClient, LLMUnavailableError
from vericlaim.schemas.decision import (
    CoverageDecision,
    DecisionOutput,
    RouteDecision,
    StageTelemetry,
)


def _deterministic_letter(decision: DecisionOutput) -> str:
    citations_str = ", ".join(decision.citations)
    if decision.decision == CoverageDecision.COVERED and decision.route == RouteDecision.AUTOMATIC:
        amount = decision.eligible_amount_eur or 0.0
        return (
            f"Objet : Reglement de votre sinistre {decision.claim_id}\n\n"
            f"Bonjour,\n\n"
            f"Suite a l'examen de votre dossier {decision.claim_id}, "
            "votre sinistre est pris en charge.\n"
            f"Montant net indemnise apres application de la franchise : {amount:.2f} EUR.\n\n"
            f"Motif et references verifiees ({citations_str}) :\n{decision.explanation}\n\n"
            "Cordialement,\nService Sinistres VeriClaim Mutual (prototype)"
        )

    if decision.decision == CoverageDecision.NOT_COVERED:
        return (
            f"Objet : Decision concernant votre dossier {decision.claim_id}\n\n"
            f"Bonjour,\n\n"
            f"Apres verification de votre contrat, le sinistre {decision.claim_id} "
            "ne releve pas des garanties souscrites.\n\n"
            f"Motif et clauses citees ({citations_str}) :\n{decision.explanation}\n\n"
            "Cordialement,\nService Sinistres VeriClaim Mutual (prototype)"
        )

    return (
        f"Objet : Demande de complements / examen approfondi — dossier {decision.claim_id}\n\n"
        f"Bonjour,\n\n"
        f"Votre dossier {decision.claim_id} fait actuellement l'objet d'une revue "
        f"par un gestionnaire ({decision.route}).\n\n"
        f"Elements constates ({citations_str}) :\n{decision.explanation}\n\n"
        "Cordialement,\nService Sinistres VeriClaim Mutual (prototype)"
    )


class SettlementLetterWriter:
    """Produces a draft settlement or escalation letter grounded in DecisionOutput."""

    def __init__(self, llm_client: LiteLLMClient | None = None) -> None:
        self.llm_client = llm_client or LiteLLMClient()

    async def write(self, decision: DecisionOutput) -> tuple[str, StageTelemetry]:
        """Generate grounded draft letter with optional LLM polish and deterministic fallback."""
        start = time.perf_counter()
        if self.llm_client.is_enabled:
            try:
                text, stats = await self.llm_client.complete_text(
                    system_prompt=(
                        "Tu es redacteur sinistres chez VeriClaim Mutual. Redige une lettre "
                        "courte et factuelle en francais basee uniquement sur la decision fournie. "
                        "Ne jamais accuser le client de fraude."
                    ),
                    user_prompt=decision.model_dump_json(indent=2),
                )
                return text, StageTelemetry(
                    stage="letter_writer",
                    status="ok",
                    latency_ms=stats.latency_ms,
                    prompt_tokens=stats.prompt_tokens,
                    completion_tokens=stats.completion_tokens,
                    cost_usd=stats.cost_usd,
                    used_llm=True,
                    routed_via=stats.routed_via or stats.model,
                )
            except LLMUnavailableError:
                pass

        letter = _deterministic_letter(decision)
        return letter, StageTelemetry(
            stage="letter_writer",
            status="ok",
            latency_ms=(time.perf_counter() - start) * 1000.0,
            used_llm=False,
        )
