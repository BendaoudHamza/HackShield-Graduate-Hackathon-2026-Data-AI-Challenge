"""Stable Python signatures shared by backend and multimodal agents."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from backend.evidence.models import (
    AgentInput,
    AgentResult,
    ArbiterInput,
    DecisionResult,
    EvidenceStore,
)


@runtime_checkable
class SpecialistAgent(Protocol):
    """Boundary implemented by form, image, document and audio agents."""

    name: str

    async def analyze(self, agent_input: AgentInput) -> AgentResult:
        """Return structured evidence; never return an untyped dictionary."""


@runtime_checkable
class EvidenceEnricher(Protocol):
    """Boundary for contract, fraud and coherence services."""

    name: str

    async def enrich(self, evidence_store: EvidenceStore) -> AgentResult:
        """Read only validated evidence and return additive conclusions."""


@runtime_checkable
class BlindArbiter(Protocol):
    """Arbiter boundary intentionally excludes AgentInput and raw files."""

    async def decide(self, arbiter_input: ArbiterInput) -> DecisionResult:
        """Decide from validated evidence and relations only."""
