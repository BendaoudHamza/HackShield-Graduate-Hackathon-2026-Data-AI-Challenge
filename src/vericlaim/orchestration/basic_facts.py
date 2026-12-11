"""Typed preliminary claim-fact projection over NormalizedClaim and base EvidenceStore (Stage S1).

BasicClaimFacts is a read-only projection over existing claim/evidence records, never a
competing source of truth. It strictly separates claimant declarations from verified
physical causes and never calls an LLM or fabricates evidence IDs.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.analysis.relevance import (
    extract_lexical_signals,
    infer_incident_category,
    normalize_text,
)
from vericlaim.coverage.models import EvidenceId
from vericlaim.schemas.analysis import IncidentCategory
from vericlaim.schemas.claim import NormalizedClaim
from vericlaim.schemas.evidence import EvidenceStore, NonEmptyStr, UnitScore

ProvenanceTier = Literal[
    "declared_structured",
    "document_parsed",
    "model_inferred",
    "validated",
]

FactEpistemicStatus = Literal[
    "established",
    "uncertain",
    "missing",
]

FactId = Annotated[str, Field(pattern=r"^fact-[a-z0-9-]+$")]

_MECHANICAL_TYPE_ALIASES = frozenset({"mechanical_failure", "panne_mecanique", "mechanical"})
_COLLISION_TYPE_ALIASES = frozenset({"collision", "impact", "choc", "accrochage"})


class ClaimFact(BaseModel):
    """Single preliminary claim fact with explicit provenance tier and epistemic status."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fact_id: FactId
    key: NonEmptyStr
    value: str | int | float | bool | None = None
    status: FactEpistemicStatus
    provenance_tier: ProvenanceTier
    evidence_id: EvidenceId | None = None
    source_ref: NonEmptyStr | None = None
    extraction_method: NonEmptyStr
    confidence: UnitScore | None = None
    explanation: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _validate_epistemic_invariants(self) -> "ClaimFact":
        if self.status == "missing":
            if self.value is not None:
                raise ValueError(f"Fact {self.key!r} with status='missing' must have value=None.")
            if self.explanation is None:
                raise ValueError(
                    f"Fact {self.key!r} with status='missing' must carry an explanation."
                )
        if self.status == "uncertain" and self.explanation is None:
            raise ValueError(
                f"Fact {self.key!r} with status='uncertain' must carry an explanation."
            )
        return self


class BasicClaimFacts(BaseModel):
    """Read-only preliminary projection of claim facts needed before full multimodal analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    policy_id: ClaimFact
    incident_date: ClaimFact
    declared_incident_type: ClaimFact
    declared_incident_category: ClaimFact
    incident_description: ClaimFact
    declared_amount_eur: ClaimFact
    declared_at: ClaimFact
    declared_mechanical_failure: ClaimFact
    declared_collision_involvement: ClaimFact
    physical_cause_verified: ClaimFact
    cheap_source_conflict: bool = False
    cheap_source_conflict_reasons: tuple[NonEmptyStr, ...] = ()

    @property
    def all_facts(self) -> tuple[ClaimFact, ...]:
        return (
            self.policy_id,
            self.incident_date,
            self.declared_incident_type,
            self.declared_incident_category,
            self.incident_description,
            self.declared_amount_eur,
            self.declared_at,
            self.declared_mechanical_failure,
            self.declared_collision_involvement,
            self.physical_cause_verified,
        )

    def get_fact(self, key: str) -> ClaimFact | None:
        for fact in self.all_facts:
            if fact.key == key:
                return fact
        return None

    @model_validator(mode="after")
    def _validate_unique_fact_ids(self) -> "BasicClaimFacts":
        fact_ids = [f.fact_id for f in self.all_facts]
        if len(fact_ids) != len(set(fact_ids)):
            raise ValueError(f"Duplicate fact_id in BasicClaimFacts: {fact_ids!r}")
        return self


def extract_basic_claim_facts(
    claim: NormalizedClaim,
    base_store: EvidenceStore,
) -> BasicClaimFacts:
    """Project deterministic preliminary claim facts from NormalizedClaim + base EvidenceStore.

    - Never mutates ``claim`` or ``base_store``.
    - Never calls an LLM or fabricates missing values or evidence IDs.
    - Explicitly distinguishes claimant declarations from verified physical causes.
    """
    if not isinstance(claim, NormalizedClaim):
        raise TypeError("claim must be a NormalizedClaim instance.")
    if not isinstance(base_store, EvidenceStore):
        raise TypeError("base_store must be an EvidenceStore instance.")
    if claim.claim_id != base_store.claim_id:
        raise ValueError(
            f"claim_id mismatch: claim={claim.claim_id!r}, base_store={base_store.claim_id!r}."
        )

    ev_by_id = {ev.evidence_id: ev for ev in base_store.evidences}

    def _ref_for(eid: str, fallback: str | None) -> tuple[str | None, str | None]:
        ev = ev_by_id.get(eid)
        if ev is not None:
            return ev.evidence_id, ev.source_ref or fallback
        return None, fallback

    pol_eid, pol_ref = _ref_for("ev-policy-coverage", claim.policy.source_ref)
    date_eid, date_ref = _ref_for("ev-form-incident-date", f"{claim.source_file}#incident/date")
    desc_eid, desc_ref = _ref_for(
        "ev-form-incident-description", f"{claim.source_file}#incident/description"
    )
    amt_eid, amt_ref = _ref_for("ev-form-declared-amount", claim.declared_amount_source_ref)

    policy_id_fact = ClaimFact(
        fact_id="fact-policy-id",
        key="policy_id",
        value=claim.policy.policy_id,
        status="established",
        provenance_tier="declared_structured",
        evidence_id=pol_eid,
        source_ref=pol_ref,
        extraction_method="deterministic_form_field",
        confidence=1.0,
    )

    incident_date_fact = ClaimFact(
        fact_id="fact-incident-date",
        key="incident_date",
        value=claim.incident.incident_date.isoformat(),
        status="established",
        provenance_tier="declared_structured",
        evidence_id=date_eid,
        source_ref=date_ref,
        extraction_method="deterministic_form_field",
        confidence=1.0,
    )

    incident_description_fact = ClaimFact(
        fact_id="fact-incident-description",
        key="incident_description",
        value=claim.incident.description,
        status="established",
        provenance_tier="declared_structured",
        evidence_id=desc_eid,
        source_ref=desc_ref,
        extraction_method="deterministic_form_field",
        confidence=1.0,
    )

    declared_amount_fact = ClaimFact(
        fact_id="fact-declared-amount-eur",
        key="declared_amount_eur",
        value=claim.declared_amount_eur,
        status="established",
        provenance_tier="declared_structured",
        evidence_id=amt_eid,
        source_ref=amt_ref,
        extraction_method="deterministic_form_field",
        confidence=1.0,
    )

    if claim.declared_at is not None:
        declared_at_fact = ClaimFact(
            fact_id="fact-declared-at",
            key="declared_at",
            value=claim.declared_at.isoformat(),
            status="established",
            provenance_tier="declared_structured",
            evidence_id=None,
            source_ref=f"{claim.source_file}#declared_at",
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    else:
        declared_at_fact = ClaimFact(
            fact_id="fact-declared-at",
            key="declared_at",
            value=None,
            status="missing",
            provenance_tier="declared_structured",
            evidence_id=None,
            source_ref=claim.source_file,
            extraction_method="deterministic_form_field",
            explanation="Optional field 'declared_at' is not present in the submitted claim form.",
        )

    raw_type = claim.incident.incident_type
    if raw_type is not None and raw_type.strip():
        declared_type_fact = ClaimFact(
            fact_id="fact-declared-incident-type",
            key="declared_incident_type",
            value=raw_type.strip(),
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    else:
        declared_type_fact = ClaimFact(
            fact_id="fact-declared-incident-type",
            key="declared_incident_type",
            value=None,
            status="missing",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            explanation="Structured field 'incident.type' was not provided in the claim form.",
        )

    # Category projection: structured when mapped from incident.type, provisional/uncertain from free text.
    inferred_cat: IncidentCategory = infer_incident_category(base_store)
    norm_type = normalize_text(raw_type) if (raw_type and raw_type.strip()) else ""
    lexical = extract_lexical_signals(claim.incident.description)
    has_negated_collision = bool(lexical["negated_collision_terms"])
    has_collision_terms = bool(lexical["collision_terms"])
    has_mechanical_terms = bool(lexical["mechanical_terms"])

    if norm_type in _MECHANICAL_TYPE_ALIASES:
        cat_fact = ClaimFact(
            fact_id="fact-declared-incident-category",
            key="declared_incident_category",
            value="mechanical_failure",
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    elif norm_type in _COLLISION_TYPE_ALIASES:
        cat_fact = ClaimFact(
            fact_id="fact-declared-incident-category",
            key="declared_incident_category",
            value="collision",
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    elif norm_type:
        cat_fact = ClaimFact(
            fact_id="fact-declared-incident-category",
            key="declared_incident_category",
            value="other",
            status="uncertain",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            explanation=(
                f"Structured incident.type={raw_type!r} is outside known collision/mechanical "
                "categories and requires full evidence/policy review."
            ),
        )
    elif inferred_cat in ("collision", "mechanical_failure"):
        cat_fact = ClaimFact(
            fact_id="fact-declared-incident-category",
            key="declared_incident_category",
            value=inferred_cat,
            status="uncertain",
            provenance_tier="model_inferred",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_lexical_inference",
            explanation=(
                f"Category '{inferred_cat}' was inferred provisionally from free-text description "
                "because structured incident.type is missing; not a verified classification."
            ),
        )
    else:
        cat_fact = ClaimFact(
            fact_id="fact-declared-incident-category",
            key="declared_incident_category",
            value="unknown",
            status="uncertain",
            provenance_tier="model_inferred",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_lexical_inference",
            explanation="Incident category could not be established from form fields or description.",
        )

    # Detect form-internal conflicts between structured type and description.
    conflict_reasons: list[str] = []
    if (
        norm_type in _COLLISION_TYPE_ALIASES
        and has_negated_collision
        and not has_collision_terms
    ):
        conflict_reasons.append(
            f"Structured incident.type={raw_type!r} conflicts with description explicitly negating a collision."
        )
    if norm_type in _MECHANICAL_TYPE_ALIASES and has_collision_terms and has_negated_collision:
        conflict_reasons.append(
            "Incident description contains both collision terms and negated-collision phrasing."
        )

    # Declared mechanical failure fact (strictly distinct from verified physical cause)
    if norm_type in _MECHANICAL_TYPE_ALIASES:
        mech_fact = ClaimFact(
            fact_id="fact-declared-mechanical-failure",
            key="declared_mechanical_failure",
            value=True,
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    elif norm_type in _COLLISION_TYPE_ALIASES and not has_mechanical_terms:
        mech_fact = ClaimFact(
            fact_id="fact-declared-mechanical-failure",
            key="declared_mechanical_failure",
            value=False,
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    elif has_mechanical_terms:
        mech_fact = ClaimFact(
            fact_id="fact-declared-mechanical-failure",
            key="declared_mechanical_failure",
            value=True,
            status="uncertain",
            provenance_tier="model_inferred",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_lexical_inference",
            explanation=(
                "Mechanical failure terminology appears in free text without structured confirmation."
            ),
        )
    else:
        mech_fact = ClaimFact(
            fact_id="fact-declared-mechanical-failure",
            key="declared_mechanical_failure",
            value=None,
            status="uncertain",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            explanation="Whether a mechanical failure occurred is not established in structured form fields.",
        )

    # Declared collision involvement (for C-01 / C-02 causation scope)
    explicit_caused: bool | None = None
    if desc_eid is not None:
        raw_caused = ev_by_id[desc_eid].attributes.get("caused_by_collision")
        if isinstance(raw_caused, bool):
            explicit_caused = raw_caused

    if explicit_caused is not None:
        coll_inv_fact = ClaimFact(
            fact_id="fact-declared-collision-involvement",
            key="declared_collision_involvement",
            value=explicit_caused,
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    elif conflict_reasons:
        coll_inv_fact = ClaimFact(
            fact_id="fact-declared-collision-involvement",
            key="declared_collision_involvement",
            value=None,
            status="uncertain",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            explanation="Conflicting form declarations prevent establishing whether an insured collision occurred.",
        )
    elif norm_type in _COLLISION_TYPE_ALIASES:
        coll_inv_fact = ClaimFact(
            fact_id="fact-declared-collision-involvement",
            key="declared_collision_involvement",
            value=True,
            status="established",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            confidence=1.0,
        )
    elif has_negated_collision and not has_collision_terms:
        # Claimant explicitly declared absence of collision in the submitted declaration
        # (e.g., "Engine failure without a collision.").
        coll_inv_fact = ClaimFact(
            fact_id="fact-declared-collision-involvement",
            key="declared_collision_involvement",
            value=False,
            status="established" if norm_type in _MECHANICAL_TYPE_ALIASES else "uncertain",
            provenance_tier=(
                "declared_structured" if norm_type in _MECHANICAL_TYPE_ALIASES else "model_inferred"
            ),
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method=(
                "deterministic_form_declaration"
                if norm_type in _MECHANICAL_TYPE_ALIASES
                else "deterministic_lexical_inference"
            ),
            explanation=(
                None
                if norm_type in _MECHANICAL_TYPE_ALIASES
                else "Absence of collision inferred only from free text without structured incident.type."
            ),
        )
    elif has_collision_terms:
        coll_inv_fact = ClaimFact(
            fact_id="fact-declared-collision-involvement",
            key="declared_collision_involvement",
            value=True,
            status="uncertain",
            provenance_tier="model_inferred",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_lexical_inference",
            explanation="Collision involvement inferred provisionally from free-text description.",
        )
    else:
        coll_inv_fact = ClaimFact(
            fact_id="fact-declared-collision-involvement",
            key="declared_collision_involvement",
            value=None,
            status="uncertain",
            provenance_tier="declared_structured",
            evidence_id=desc_eid,
            source_ref=desc_ref,
            extraction_method="deterministic_form_field",
            explanation=(
                "Claimant declaration does not establish whether an insured collision occurred."
            ),
        )

    # Physical cause is NEVER verified at S1 before full multimodal evidence analysis.
    physical_cause_fact = ClaimFact(
        fact_id="fact-physical-cause-verified",
        key="physical_cause_verified",
        value=None,
        status="uncertain",
        provenance_tier="declared_structured",
        evidence_id=desc_eid,
        source_ref=desc_ref,
        extraction_method="s1_epistemic_boundary",
        explanation=(
            "Claimant declaration records what was reported, not a verified physical cause "
            "prior to multimodal extraction and cross-modal consistency validation."
        ),
    )

    return BasicClaimFacts(
        claim_id=claim.claim_id,
        policy_id=policy_id_fact,
        incident_date=incident_date_fact,
        declared_incident_type=declared_type_fact,
        declared_incident_category=cat_fact,
        incident_description=incident_description_fact,
        declared_amount_eur=declared_amount_fact,
        declared_at=declared_at_fact,
        declared_mechanical_failure=mech_fact,
        declared_collision_involvement=coll_inv_fact,
        physical_cause_verified=physical_cause_fact,
        cheap_source_conflict=bool(conflict_reasons),
        cheap_source_conflict_reasons=tuple(conflict_reasons),
    )
