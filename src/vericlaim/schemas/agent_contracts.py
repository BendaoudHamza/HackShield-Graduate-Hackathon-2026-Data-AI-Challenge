"""Contrats Pydantic partagés et gelés pour l'architecture multi-agent (patron Reflection)."""

import re
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from vericlaim.schemas.analysis import (
    AgentExecutionMetrics,
    ConsistencyAnalysisResult,
    ConsistencyCheckName,
    ConsistencyFinding,
    ConsistencyFindingOutcome,
    EvidenceDomain,
    EvidenceRelevance,
    IncidentCategory,
    RelevanceStatus,
)
from vericlaim.schemas.claim import NormalizedClaim
from vericlaim.schemas.evidence import EvidenceStore, NonEmptyStr, UnitScore

_EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")
_CRITIQUE_ID_RE = re.compile(r"^cr-[a-z0-9-]+$")

ReflectionDecision = Literal["approved", "corrected", "rejected"]

ReflectionIssueCategory = Literal[
    "unsupported_claim",
    "invalid_citation",
    "logical_contradiction",
    "hallucination",
    "insufficient_evidence",
    "irrelevant_evidence",
    "inconsistent_assessment",
    "missing_contradiction",
]

_LEGACY_CATEGORY_MAP: dict[str, str] = {
    "unsupported_conclusion": "unsupported_claim",
    "invalid_evidence_reference": "invalid_citation",
    "other": "inconsistent_assessment",
}

CorrectionTargetType = Literal[
    "incident_category",
    "relevance_assessment",
    "consistency_finding",
    "limitations",
]

CorrectionOperation = Literal["update", "add", "remove"]

RelevanceEditableField = Literal["status", "reason", "evidence_domain"]
FindingEditableField = Literal["outcome", "message", "evidence_ids", "excluded_evidence_ids"]
EditableFieldName = RelevanceEditableField | FindingEditableField

_ALLOWED_INCIDENT_CATEGORIES: frozenset[str] = frozenset(get_args(IncidentCategory))
_ALLOWED_RELEVANCE_STATUSES: frozenset[str] = frozenset(get_args(RelevanceStatus))
_ALLOWED_EVIDENCE_DOMAINS: frozenset[str] = frozenset(get_args(EvidenceDomain))
_ALLOWED_CONSISTENCY_CHECKS: frozenset[str] = frozenset(get_args(ConsistencyCheckName))
_ALLOWED_FINDING_OUTCOMES: frozenset[str] = frozenset(get_args(ConsistencyFindingOutcome))
_RELEVANCE_FIELDS: frozenset[str] = frozenset(get_args(RelevanceEditableField))
_FINDING_FIELDS: frozenset[str] = frozenset(get_args(FindingEditableField))

CorrectionValue = (
    str
    | list[str]
    | EvidenceRelevance
    | ConsistencyFinding
    | None
)


def _validate_unique_id_list(
    values: list[str],
    *,
    pattern: re.Pattern[str],
    label: str,
) -> list[str]:
    if not isinstance(values, list):
        raise ValueError(f"{label} doit être une liste de chaînes.")
    for item in values:
        if not isinstance(item, str) or not pattern.match(item):
            raise ValueError(f"Format {label} invalide : {item!r}")
    if len(values) != len(set(values)):
        raise ValueError(f"Doublon interdit dans {label} : {values!r}")
    return values


class ReflectionCritique(BaseModel):
    """Observation structurée émise par le ReflectionAgent lors de sa revue."""

    model_config = ConfigDict(extra="forbid")

    critique_id: str | None = Field(default=None, pattern=r"^cr-[a-z0-9-]+$")
    category: ReflectionIssueCategory
    severity: Literal["info", "warning", "error"]
    message: NonEmptyStr
    affected_target_type: CorrectionTargetType | None = None
    affected_target_key: NonEmptyStr | None = None
    why_incorrect: NonEmptyStr | None = None
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("category", mode="before")
    @classmethod
    def _normalize_legacy_category(cls, value: Any) -> Any:
        if isinstance(value, str) and value in _LEGACY_CATEGORY_MAP:
            return _LEGACY_CATEGORY_MAP[value]
        return value

    @field_validator("evidence_ids")
    @classmethod
    def _validate_evidence_id_format(cls, value: list[str]) -> list[str]:
        return _validate_unique_id_list(value, pattern=_EVIDENCE_ID_RE, label="evidence_id")

    @model_validator(mode="after")
    def _validate_affected_target(self) -> "ReflectionCritique":
        if self.affected_target_type == "relevance_assessment" and self.affected_target_key is not None:
            if not _EVIDENCE_ID_RE.match(self.affected_target_key):
                raise ValueError(
                    f"affected_target_key invalide pour relevance_assessment : {self.affected_target_key!r}"
                )
        elif self.affected_target_type == "consistency_finding" and self.affected_target_key is not None:
            if self.affected_target_key not in _ALLOWED_CONSISTENCY_CHECKS:
                raise ValueError(
                    f"affected_target_key invalide pour consistency_finding : {self.affected_target_key!r}"
                )
        elif self.affected_target_type in ("incident_category", "limitations"):
            if self.affected_target_key is not None:
                raise ValueError(
                    f"affected_target_key doit être None pour {self.affected_target_type!r}."
                )
        return self


ReflectionFinding = ReflectionCritique


class ReflectionCorrection(BaseModel):
    """Trace déterministement vérifiable d'une modification appliquée à GeneratorOutput."""

    model_config = ConfigDict(extra="forbid")

    target_type: CorrectionTargetType
    operation: CorrectionOperation
    target_key: NonEmptyStr | None = None
    field_name: EditableFieldName | None = None
    original_value: CorrectionValue
    corrected_value: CorrectionValue
    reason: NonEmptyStr
    critique_ids: list[str] = Field(min_length=1)
    supporting_evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("critique_ids")
    @classmethod
    def _validate_critique_ids(cls, value: list[str]) -> list[str]:
        return _validate_unique_id_list(value, pattern=_CRITIQUE_ID_RE, label="critique_id")

    @field_validator("supporting_evidence_ids")
    @classmethod
    def _validate_supporting_ids(cls, value: list[str]) -> list[str]:
        return _validate_unique_id_list(
            value, pattern=_EVIDENCE_ID_RE, label="supporting_evidence_id"
        )

    @model_validator(mode="after")
    def _validate_allowlisted_target_and_values(self) -> "ReflectionCorrection":
        t, op, key, fld = self.target_type, self.operation, self.target_key, self.field_name
        orig, corr = self.original_value, self.corrected_value

        if orig == corr:
            raise ValueError("original_value et corrected_value doivent différer.")

        if t == "incident_category":
            if op != "update" or key is not None or fld is not None:
                raise ValueError(
                    "incident_category n'autorise que operation='update', target_key=None, field_name=None."
                )
            if not isinstance(orig, str) or orig not in _ALLOWED_INCIDENT_CATEGORIES:
                raise ValueError(f"original_value invalide pour incident_category : {orig!r}")
            if not isinstance(corr, str) or corr not in _ALLOWED_INCIDENT_CATEGORIES:
                raise ValueError(f"corrected_value invalide pour incident_category : {corr!r}")

        elif t == "limitations":
            if op != "update" or key is not None or fld is not None:
                raise ValueError(
                    "limitations n'autorise que operation='update', target_key=None, field_name=None."
                )
            if not isinstance(orig, list) or not all(isinstance(s, str) for s in orig):
                raise ValueError("original_value de limitations doit être list[str].")
            if not isinstance(corr, list) or not all(isinstance(s, str) for s in corr):
                raise ValueError("corrected_value de limitations doit être list[str].")
            if any(not s.strip() for s in corr):
                raise ValueError("corrected_value de limitations ne doit pas contenir de chaîne vide.")
            if len(corr) != len(set(corr)):
                raise ValueError("corrected_value de limitations ne doit pas contenir de doublons.")
            if sorted(orig) == sorted(corr):
                raise ValueError("Un simple réordonnancement de limitations n'est pas une correction.")

        elif t == "relevance_assessment":
            if key is None or not _EVIDENCE_ID_RE.match(key):
                raise ValueError("relevance_assessment exige un target_key au format ^ev-[a-z0-9-]+$.")
            if op == "update":
                if fld not in _RELEVANCE_FIELDS:
                    raise ValueError(f"field_name non autorisé pour relevance_assessment : {fld!r}")
                if fld == "status":
                    if not isinstance(orig, str) or orig not in _ALLOWED_RELEVANCE_STATUSES:
                        raise ValueError(f"original_value invalide pour status : {orig!r}")
                    if not isinstance(corr, str) or corr not in _ALLOWED_RELEVANCE_STATUSES:
                        raise ValueError(f"corrected_value invalide pour status : {corr!r}")
                elif fld == "evidence_domain":
                    if not isinstance(orig, str) or orig not in _ALLOWED_EVIDENCE_DOMAINS:
                        raise ValueError(f"original_value invalide pour evidence_domain : {orig!r}")
                    if not isinstance(corr, str) or corr not in _ALLOWED_EVIDENCE_DOMAINS:
                        raise ValueError(f"corrected_value invalide pour evidence_domain : {corr!r}")
                elif fld == "reason":
                    if not isinstance(orig, str) or not orig.strip():
                        raise ValueError("original_value de reason doit être une chaîne non vide.")
                    if not isinstance(corr, str) or not corr.strip():
                        raise ValueError("corrected_value de reason doit être une chaîne non vide.")
            elif op == "add":
                if fld is not None or orig is not None or not isinstance(corr, EvidenceRelevance):
                    raise ValueError(
                        "relevance_assessment/add exige field_name=None, original_value=None et corrected_value=EvidenceRelevance."
                    )
                if corr.evidence_id != key:
                    raise ValueError("corrected_value.evidence_id doit égaler target_key.")
            elif op == "remove":
                if fld is not None or not isinstance(orig, EvidenceRelevance) or corr is not None:
                    raise ValueError(
                        "relevance_assessment/remove exige field_name=None, original_value=EvidenceRelevance et corrected_value=None."
                    )
                if orig.evidence_id != key:
                    raise ValueError("original_value.evidence_id doit égaler target_key.")

        elif t == "consistency_finding":
            if key is None or key not in _ALLOWED_CONSISTENCY_CHECKS:
                raise ValueError(
                    f"consistency_finding exige un target_key dans ConsistencyCheckName : {key!r}"
                )
            if op == "update":
                if fld not in _FINDING_FIELDS:
                    raise ValueError(f"field_name non autorisé pour consistency_finding : {fld!r}")
                if fld == "outcome":
                    if not isinstance(orig, str) or orig not in _ALLOWED_FINDING_OUTCOMES:
                        raise ValueError(f"original_value invalide pour outcome : {orig!r}")
                    if not isinstance(corr, str) or corr not in _ALLOWED_FINDING_OUTCOMES:
                        raise ValueError(f"corrected_value invalide pour outcome : {corr!r}")
                elif fld == "message":
                    if not isinstance(orig, str) or not orig.strip():
                        raise ValueError("original_value de message doit être une chaîne non vide.")
                    if not isinstance(corr, str) or not corr.strip():
                        raise ValueError("corrected_value de message doit être une chaîne non vide.")
                else:  # evidence_ids / excluded_evidence_ids
                    _validate_unique_id_list(orig, pattern=_EVIDENCE_ID_RE, label=f"original_value.{fld}")  # type: ignore[arg-type]
                    _validate_unique_id_list(corr, pattern=_EVIDENCE_ID_RE, label=f"corrected_value.{fld}")  # type: ignore[arg-type]
                    if sorted(orig) == sorted(corr):  # type: ignore[arg-type]
                        raise ValueError(
                            f"Un simple réordonnancement de {fld} n'est pas une correction."
                        )
            elif op == "add":
                if fld is not None or orig is not None or not isinstance(corr, ConsistencyFinding):
                    raise ValueError(
                        "consistency_finding/add exige field_name=None, original_value=None et corrected_value=ConsistencyFinding."
                    )
                if corr.check != key:
                    raise ValueError("corrected_value.check doit égaler target_key.")
                _validate_unique_id_list(
                    corr.evidence_ids, pattern=_EVIDENCE_ID_RE, label="corrected_value.evidence_ids"
                )
                _validate_unique_id_list(
                    corr.excluded_evidence_ids,
                    pattern=_EVIDENCE_ID_RE,
                    label="corrected_value.excluded_evidence_ids",
                )
                if set(corr.evidence_ids) & set(corr.excluded_evidence_ids):
                    raise ValueError(
                        "Un même evidence_id ne peut pas figurer dans evidence_ids et excluded_evidence_ids."
                    )
            elif op == "remove":
                if fld is not None or not isinstance(orig, ConsistencyFinding) or corr is not None:
                    raise ValueError(
                        "consistency_finding/remove exige field_name=None, original_value=ConsistencyFinding et corrected_value=None."
                    )
                if orig.check != key:
                    raise ValueError("original_value.check doit égaler target_key.")

        return self


class AgentExecutionContext(BaseModel):
    """Contexte partagé immuable contenant le dossier, l'EvidenceStore et les résultats d'outils."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    claim: NormalizedClaim
    evidence_store: EvidenceStore
    tool_results: dict[str, dict[str, Any]] = Field(default_factory=dict)
    tool_calls_used: list[str] = Field(default_factory=list)
    precomputed: bool = True
    task_instructions: str = ""

    @model_validator(mode="after")
    def _validate_claim_ids_match(self) -> "AgentExecutionContext":
        if self.claim.claim_id != self.claim_id or self.evidence_store.claim_id != self.claim_id:
            raise ValueError(
                "Incohérence de claim_id dans AgentExecutionContext : "
                f"context={self.claim_id}, claim={self.claim.claim_id}, "
                f"store={self.evidence_store.claim_id}."
            )
        return self


class GeneratorInput(BaseModel):
    """Entrée normalisée reçue par le GeneratorAgent."""

    model_config = ConfigDict(extra="forbid")

    context: AgentExecutionContext


class GeneratorOutput(BaseModel):
    """Sortie structurée produite par le GeneratorAgent (avant réflexion et validation finale)."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    incident_category: IncidentCategory
    relevance_assessments: list[EvidenceRelevance]
    consistency_findings: list[ConsistencyFinding]
    limitations: list[str] = Field(default_factory=list)
    metrics: AgentExecutionMetrics | None = None


class ReflectionInput(BaseModel):
    """Entrée reçue par le ReflectionAgent : contexte figé + proposition initiale du générateur."""

    model_config = ConfigDict(extra="forbid")

    context: AgentExecutionContext
    generator_output: GeneratorOutput

    @model_validator(mode="after")
    def _validate_matching_claim_id(self) -> "ReflectionInput":
        if self.generator_output.claim_id != self.context.claim_id:
            raise ValueError(
                "Incohérence de claim_id dans ReflectionInput : "
                f"context={self.context.claim_id}, generator_output={self.generator_output.claim_id}."
            )
        return self


class ReflectionOutput(BaseModel):
    """Verdict critique auditable produit par le ReflectionAgent (1 passe, 0 outil).

    Note sur ``confidence`` : score optionnel auto-déclaré par un LLM, non calibré,
    ne représentant pas une fiabilité objective et ne pouvant jamais supplanter
    ``EvidenceValidator``. Reste ``None`` en mode purement déterministe.
    """

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    decision: ReflectionDecision
    justification: NonEmptyStr
    critiques: list[ReflectionCritique] = Field(default_factory=list)
    corrections: list[ReflectionCorrection] = Field(default_factory=list)
    corrected_output: GeneratorOutput | None = None
    rejection_reason: NonEmptyStr | None = None
    confidence: UnitScore | None = None
    requires_human_review: bool = False
    metrics: AgentExecutionMetrics | None = None

    @property
    def status(self) -> ReflectionDecision:
        return self.decision

    @property
    def findings(self) -> list[ReflectionCritique]:
        return self.critiques

    @property
    def review_summary(self) -> str:
        return self.justification

    @model_validator(mode="after")
    def _validate_decision_consistency(self) -> "ReflectionOutput":
        critique_by_id: dict[str, ReflectionCritique] = {}
        for critique in self.critiques:
            if critique.critique_id is not None:
                if critique.critique_id in critique_by_id:
                    raise ValueError(
                        f"Doublon de critique_id dans ReflectionOutput.critiques : {critique.critique_id!r}"
                    )
                critique_by_id[critique.critique_id] = critique

        if self.decision == "approved":
            if self.corrected_output is not None or self.corrections or self.rejection_reason is not None:
                raise ValueError(
                    "Une décision 'approved' exige corrected_output=None, corrections=[] et rejection_reason=None."
                )
        elif self.decision == "corrected":
            if self.corrected_output is None:
                raise ValueError("Une décision 'corrected' doit fournir corrected_output.")
            if self.corrected_output.claim_id != self.claim_id:
                raise ValueError(
                    "corrected_output.claim_id doit correspondre à ReflectionOutput.claim_id."
                )
            if not self.critiques or not self.corrections:
                raise ValueError(
                    "Une décision 'corrected' exige au moins une critique et une correction."
                )
            if self.rejection_reason is not None:
                raise ValueError("Une décision 'corrected' exige rejection_reason=None.")

            seen_keys: set[tuple[str, str, str | None, str | None]] = set()
            for corr in self.corrections:
                key = (corr.target_type, corr.operation, corr.target_key, corr.field_name)
                if key in seen_keys:
                    raise ValueError(f"Doublon de cible dans ReflectionOutput.corrections : {key!r}")
                seen_keys.add(key)

                missing_refs = [cid for cid in corr.critique_ids if cid not in critique_by_id]
                if missing_refs:
                    raise ValueError(
                        f"ReflectionCorrection référence des critique_id inexistants : {missing_refs}"
                    )
                linked = [critique_by_id[cid] for cid in corr.critique_ids]
                if not any(
                    cr.affected_target_type == corr.target_type
                    and (corr.target_key is None or cr.affected_target_key == corr.target_key)
                    for cr in linked
                ):
                    raise ValueError(
                        f"Aucune critique référencée par {corr.critique_ids} ne cible "
                        f"({corr.target_type}, {corr.target_key})."
                    )
        elif self.decision == "rejected":
            if not self.requires_human_review:
                raise ValueError("Une décision 'rejected' doit imposer requires_human_review=True.")
            if self.corrected_output is not None or self.corrections:
                raise ValueError(
                    "Une décision 'rejected' exige corrected_output=None et corrections=[]."
                )
            if self.rejection_reason is None:
                raise ValueError("Une décision 'rejected' exige un rejection_reason explicite.")
        return self


class FinalAnalysisResult(BaseModel):
    """Résultat final validé produit par l'AgentOrchestrator après validation déterministe."""

    model_config = ConfigDict(extra="forbid")

    claim_id: NonEmptyStr
    analysis: ConsistencyAnalysisResult
    generator_output: GeneratorOutput
    reflection_output: ReflectionOutput
    reflection_decision: ReflectionDecision
    requires_human_review: bool = False
    validation_passed: bool = True
    validation_errors: list[str] = Field(default_factory=list)
    total_metrics: AgentExecutionMetrics
