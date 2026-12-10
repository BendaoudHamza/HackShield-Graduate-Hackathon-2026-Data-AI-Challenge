"""Orchestrateur (CODE) : etapes, erreurs, ordre. Aucun LLM ne decide de cette logique.

Pour l'instant : validation -> agents d'extraction -> EvidenceStore.
La suite (regles, fraude, coherence, clauses, garde-fou, arbitre, decision.json) s'ajoutera ici.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .agents.document_agent import document_agent
from .agents.form_agent import form_agent
from .agents.image_agent import image_agent
from .agents.policy_agent import policy_agent
from .interfaces import ClaimContext, ExtractionAgent, ExtractionError, ValidationResult
from .loader import DATASET_DIR, load_claims, load_policies, resolve_attachments
from .schemas import Claim, ErrorState, EvidenceStore, Policy
from .validation import validate_claim
from .fraud import compute_fraud

DEFAULT_AGENTS: list[tuple[str, ExtractionAgent]] = [
    ("form", form_agent),
    ("policy", policy_agent),
    ("document", document_agent),
    ("image", image_agent),
]


@dataclass
class AgentError:
    agent: str
    state: ErrorState
    message: str


@dataclass
class BuildResult:
    store: EvidenceStore
    validation: ValidationResult
    errors: list[AgentError] = field(default_factory=list)


def make_context(claim: Claim, policies: dict[str, Policy], base_dir: Path = DATASET_DIR) -> ClaimContext:
    return ClaimContext(
        claim=claim,
        policy=policies.get(claim.policy_id),
        attachments=resolve_attachments(claim, base_dir),
    )


def build_store(ctx: ClaimContext, agents: list[tuple[str, ExtractionAgent]] | None = None) -> BuildResult:
    """Valide le dossier puis lance les agents. Un agent qui echoue n'arrete pas les autres."""
    agents = DEFAULT_AGENTS if agents is None else agents
    validation = validate_claim(ctx)
    store = EvidenceStore(claim_id=ctx.claim.claim_id)
    if not validation.ok:  # arret propre : aucune extraction sur un dossier invalide
        return BuildResult(store=store, validation=validation)

    errors: list[AgentError] = []
    for name, agent in agents:
        try:
            store.extend(agent(ctx))
        except ExtractionError as exc:
            errors.append(AgentError(name, exc.state, str(exc)))
        except Exception as exc:  # un bug d'agent ne doit pas faire planter tout le dossier
            errors.append(AgentError(name, "extraction_failed", f"{type(exc).__name__}: {exc}"))
    return BuildResult(store=store, validation=validation, errors=errors)


def build_store_for(claim_id: str, dataset_dir: Path = DATASET_DIR) -> BuildResult:
    claims = {c.claim_id: c for c in load_claims(dataset_dir)}
    if claim_id not in claims:
        raise KeyError(f"dossier inconnu : {claim_id}")
    ctx = make_context(claims[claim_id], load_policies(dataset_dir), dataset_dir)
    
    # 1. On construit le store avec les agents
    result = build_store(ctx)
    
    # 2. On calcule la fraude sur le store qui vient d'être créé
    result.store.fraud = compute_fraud(result.store)
    
    # 3. On retourne le résultat complet
    return result