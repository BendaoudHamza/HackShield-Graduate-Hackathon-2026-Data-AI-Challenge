"""Blind arbiter: structured decision proposals over the evidence brief.

The arbiter sees only the brief built from the evidence store, the clauses and the
computed summaries. Its proposal must cite identifiers that exist and be referenced by
its explanation; invalid proposals are rejected and regenerated, and repeated failure
leaves the decision to the deterministic rules.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vericlaim.contracts.decision import DecisionKind, Route
from vericlaim.decision.brief import ArbiterBrief
from vericlaim.llm import LLMClient, LLMError, LLMUnavailable, parse_json_content
from vericlaim.reasoning.citation_validator import CitationValidator

SYSTEM_PROMPT = (
    "Tu es l'arbitre d'un systeme de traitement de sinistres automobiles. "
    "Tu recois un dossier structure contenant des preuves, des clauses, la police "
    "et des signaux de controle. Reponds uniquement avec un objet JSON ayant les "
    "cles: decision (covered|not_covered|undetermined), route (automatic|"
    "human_review|fraud_review), citations (liste d'identifiants presents dans le "
    "dossier), confidence (entre 0 et 1), explanation (en francais), "
    "eligible_amount_eur (nombre ou null). Contraintes: chaque identifiant cite doit "
    "exister dans le dossier; toute decision doit citer au moins une preuve et une "
    "clause; une decision covered doit citer la clause de garantie et la clause de "
    "franchise et utiliser le montant du devis moins la franchise; un signal de "
    "fraude n'est jamais une preuve de fraude; si une information essentielle "
    "manque, utilise undetermined et la route human_review."
)


class ArbiterProposal(BaseModel):
    """The structured output the arbiter (or its fallback) produces."""

    model_config = ConfigDict(extra="forbid")

    decision: DecisionKind
    route: Route
    citations: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str = Field(min_length=20)
    eligible_amount_eur: float | None = None


class ArbiterResult(BaseModel):
    """One proposal attempt with its diagnostics."""

    model_config = ConfigDict(extra="forbid")

    proposal: ArbiterProposal | None = None
    regenerations: int = 0
    errors: list[str] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def failed(self) -> bool:
        return self.proposal is None


class Arbiter:
    """Language-model arbiter with strict citation enforcement."""

    def __init__(self, client: LLMClient) -> None:
        self.client = client

    def propose(
        self,
        brief: ArbiterBrief,
        validator: CitationValidator,
        attempts: int = 2,
    ) -> ArbiterResult:
        """Ask the model for a proposal, rejecting invalid citations.

        Raises :class:`LLMUnavailable` when no provider is configured; the caller
        then uses the deterministic rules.
        """
        errors: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        user_prompt = brief.model_dump_json()

        for attempt in range(attempts):
            try:
                completion = self.client.complete_json(SYSTEM_PROMPT, user_prompt)
            except LLMUnavailable:
                raise
            except LLMError as exc:
                errors.append(f"provider_error: {exc}")
                continue

            prompt_tokens += completion.prompt_tokens
            completion_tokens += completion.completion_tokens

            try:
                payload = parse_json_content(completion)
                proposal = ArbiterProposal.model_validate(payload)
            except (json.JSONDecodeError, ValidationError) as exc:
                errors.append(f"invalid_output: {exc}")
                continue

            check = validator.validate(
                proposal.citations,
                proposal.explanation,
                min_evidence=1,
                min_clauses=1,
            )
            if check.valid:
                return ArbiterResult(
                    proposal=proposal,
                    regenerations=attempt,
                    errors=errors,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
            errors.append(
                "citation_invalid: "
                + "; ".join(issue.message for issue in check.issues)
            )

        return ArbiterResult(
            regenerations=attempts,
            errors=errors,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
