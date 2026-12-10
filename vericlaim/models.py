"""Modeles Pydantic de VeriClaim.

Ces modeles suivent le contrat contracts/evidence-store.schema.json.
Les champs supplementaires (details de fraude, erreurs, statut des agents)
restent compatibles avec le schema, qui n'interdit pas les proprietes en plus.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

# Types partages
SourceType = Literal["form", "image", "pdf", "audio", "contract"]
FraudLevel = Literal["low", "medium", "high", "unknown"]


class Evidence(BaseModel):
    """Une preuve structuree ecrite par un agent specialiste."""

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str = ""
    # Phrase en francais qui decrit ce que la preuve etablit
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict = Field(default_factory=dict)


class FraudSignal(BaseModel):
    """Un signal de fraude explicable, relie aux preuves qui le justifient."""

    code: str
    weight: float
    explanation: str
    evidence_ids: list[str] = Field(default_factory=list)


class Fraud(BaseModel):
    """Bloc fraude de l'EvidenceStore."""

    score: float = Field(default=0.0, ge=0, le=1)
    # Format texte officiel du schema
    signals: list[str] = Field(default_factory=list)
    # Detail structure de chaque signal
    details: list[FraudSignal] = Field(default_factory=list)
    level: FraudLevel = "unknown"


class Consistency(BaseModel):
    """Resultat de l'auditeur de coherence."""

    status: Literal["consistent", "ambiguous", "inconsistent"] = "consistent"
    issues: list[str] = Field(default_factory=list)


class AgentStatus(BaseModel):
    """Trace d'execution d'un agent, pour garder les erreurs observables."""

    agent: str
    status: Literal["ok", "skipped", "low_quality", "extraction_failed", "error"]
    message: str = ""
    attempts: int = 1
    latency_ms: float = 0.0


class EvidenceStore(BaseModel):
    """Seule source d'information autorisee pour l'arbitre."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: Fraud = Field(default_factory=Fraud)
    consistency: Consistency = Field(default_factory=Consistency)
    errors: list[str] = Field(default_factory=list)
    agents: list[AgentStatus] = Field(default_factory=list)

    @field_validator("evidences")
    @classmethod
    def verifier_ids_uniques(cls, evidences: list[Evidence]) -> list[Evidence]:
        """Refuse deux preuves avec le meme identifiant."""
        vus = set()
        for preuve in evidences:
            if preuve.evidence_id in vus:
                raise ValueError(f"evidence_id en double : {preuve.evidence_id}")
            vus.add(preuve.evidence_id)
        return evidences

    def get(self, evidence_id: str) -> Optional[Evidence]:
        """Retourne la preuve correspondant a l'identifiant, ou None."""
        for preuve in self.evidences:
            if preuve.evidence_id == evidence_id:
                return preuve
        return None

    def by_source(self, source_type: str) -> list[Evidence]:
        """Retourne les preuves d'un type de source donne."""
        return [p for p in self.evidences if p.source_type == source_type]

    def clause_ids(self) -> set[str]:
        """Retourne les identifiants de clauses (ex. C-01) presents dans les preuves contrat."""
        ids = set()
        for preuve in self.by_source("contract"):
            clause_id = preuve.attributes.get("clause_id")
            if clause_id:
                ids.add(clause_id)
        return ids


class Decision(BaseModel):
    """Decision finale produite par l'arbitre."""

    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: FraudLevel
    fraud_signals: list[FraudSignal] = Field(default_factory=list)
    eligible_amount_eur: Optional[float] = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    letter_draft: str = ""
    errors: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0
