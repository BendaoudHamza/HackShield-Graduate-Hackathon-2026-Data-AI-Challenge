"""Policy-aware evidence sufficiency evaluator (separate from EvidenceValidator integrity)."""

from __future__ import annotations

from collections.abc import Sequence

from vericlaim.coverage.models import EvaluatedRequirement
from vericlaim.policy.models import EvidenceRequirement, PolicyPackage
from vericlaim.schemas.analysis import ConsistencyAnalysisResult, EvidenceRelevance
from vericlaim.schemas.evidence import Evidence, EvidenceStore
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput

_UNUSABLE_PDF_STATUSES = frozenset({"failed", "unsupported", "empty", "scanned_ocr_required"})
_UNUSABLE_IMAGE_STATUSES = frozenset({"failed", "unsupported"})
_UNUSABLE_ISSUE_MARKERS = (
    "extraction documentaire indisponible",
    "analyse image indisponible",
    "extraction_failed",
    "scanned_ocr_required",
    "illisible",
    "unreadable",
)
_ESTIMATE_ATTR_KEYS = frozenset({"amount_eur", "damaged_zone", "reference", "repair_description"})
_OTHER_DOC_TYPES = frozenset({"invoice", "police_report", "other"})


def _ordered_unique(ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ids))


def _active_trigger_tags(
    policy_package: PolicyPackage,
    analysis: ConsistencyAnalysisResult,
    *,
    has_collision_causation: bool = False,
) -> set[str]:
    """Derive active policy/claim trigger tags for evaluating EvidenceRequirement.triggered_by."""
    tags: set[str] = {"all_claims", analysis.incident_category}
    declared_names = {cov.canonical_name for cov in policy_package.declared_coverages}

    if "collision_damage" in declared_names:
        if analysis.incident_category in ("collision", "other", "unknown") or has_collision_causation:
            tags.add("collision_damage")
            tags.add("damage_claim")

    if analysis.incident_category == "collision":
        tags.add("damage_claim")

    for name in declared_names:
        if name == "collision_damage":
            continue
        if analysis.incident_category in ("other", "unknown"):
            tags.add(name)
            if name in ("theft", "glass"):
                tags.add("damage_claim")

    return tags


def _has_unusable_damage_artifact(
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
    *,
    image_outputs: Sequence[ImageAnalysisOutput] | None,
    pdf_outputs: Sequence[PDFAnalysisOutput] | None,
) -> tuple[bool, str | None]:
    if pdf_outputs:
        bad_pdfs = [p for p in pdf_outputs if p.status in _UNUSABLE_PDF_STATUSES]
        if bad_pdfs:
            details = ", ".join(f"{p.source_ref} ({p.status})" for p in bad_pdfs)
            return True, f"Submitted document(s) could not be extracted: {details}."

    if image_outputs:
        bad_imgs = [img for img in image_outputs if img.status in _UNUSABLE_IMAGE_STATUSES]
        if bad_imgs:
            details = ", ".join(f"{img.source_ref} ({img.status})" for img in bad_imgs)
            return True, f"Submitted image(s) could not be analyzed: {details}."

    all_issues = (
        *evidence_store.consistency.issues,
        *analysis.evidence_store.consistency.issues,
    )
    for issue in all_issues:
        low = issue.lower()
        if any(marker in low for marker in _UNUSABLE_ISSUE_MARKERS):
            return True, f"Submitted evidence artifact was unusable during extraction: {issue}"

    return False, None


def _is_relevant(ev: Evidence, rel_map: dict[str, EvidenceRelevance]) -> bool:
    rel = rel_map.get(ev.evidence_id)
    if rel is None:
        return True
    return rel.status == "relevant"


def _is_not_applicable(ev: Evidence, rel_map: dict[str, EvidenceRelevance]) -> bool:
    rel = rel_map.get(ev.evidence_id)
    return rel is not None and rel.status == "not_applicable"


def _evaluate_incident_description(
    req: EvidenceRequirement,
    evidences: Sequence[Evidence],
    rel_map: dict[str, EvidenceRelevance],
) -> EvaluatedRequirement:
    form_desc = [
        ev.evidence_id
        for ev in evidences
        if ev.source_type == "form"
        and not _is_not_applicable(ev, rel_map)
        and isinstance(ev.attributes.get("description"), str)
        and ev.attributes["description"].strip()
    ]
    if form_desc:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="satisfied",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=False,
            supporting_evidence_ids=_ordered_unique(form_desc),
            clause_ids=req.clause_ids,
            reason="Incident description is established from the structured claim form.",
        )

    alt_desc = [
        ev.evidence_id
        for ev in evidences
        if ev.source_type in ("audio", "pdf")
        and _is_relevant(ev, rel_map)
        and isinstance(ev.attributes.get("description"), str)
        and ev.attributes["description"].strip()
    ]
    if alt_desc and "written_incident_declaration" in req.acceptable_alternatives:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="satisfied_by_alternative",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=False,
            satisfied_by_alternative_kind="written_incident_declaration",
            supporting_evidence_ids=_ordered_unique(alt_desc),
            clause_ids=req.clause_ids,
            reason="Incident description is provided via an acceptable alternative declaration.",
        )

    return EvaluatedRequirement(
        requirement_id=req.requirement_id,
        evidence_kind=req.evidence_kind,
        status="missing",
        triggered=True,
        blocking_for=req.blocking_for,
        blocks_decision=req.mandatory,
        supporting_evidence_ids=(),
        clause_ids=req.clause_ids,
        reason="No incident description evidence was found (missing evidence is not proof of fraud).",
    )


def _evaluate_reasonable_damage_evidence(
    req: EvidenceRequirement,
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
    rel_map: dict[str, EvidenceRelevance],
    *,
    image_outputs: Sequence[ImageAnalysisOutput] | None,
    pdf_outputs: Sequence[PDFAnalysisOutput] | None,
) -> EvaluatedRequirement:
    evidences = evidence_store.evidences

    relevant_estimate_ids = [
        ev.evidence_id
        for ev in evidences
        if ev.source_type == "pdf"
        and _is_relevant(ev, rel_map)
        and (
            ev.attributes.get("document_type") in (None, "repair_estimate")
            and bool(_ESTIMATE_ATTR_KEYS & set(ev.attributes.keys()))
        )
    ]
    relevant_damaged_image_ids = [
        ev.evidence_id
        for ev in evidences
        if ev.source_type == "image"
        and _is_relevant(ev, rel_map)
        and ev.attributes.get("damage_detected") is True
    ]
    relevant_other_doc_ids = [
        ev.evidence_id
        for ev in evidences
        if _is_relevant(ev, rel_map)
        and (
            (
                ev.source_type == "pdf"
                and ev.attributes.get("document_type") in _OTHER_DOC_TYPES
            )
            or (
                ev.source_type == "audio"
                and bool(ev.attributes.get("damage_summary") or ev.claim.strip())
            )
        )
    ]

    if relevant_estimate_ids:
        supporting = _ordered_unique([*relevant_estimate_ids, *relevant_damaged_image_ids])
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="satisfied",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=False,
            supporting_evidence_ids=supporting,
            clause_ids=req.clause_ids,
            reason=(
                "Reasonable evidence of damage is provided by a relevant repair estimate"
                + (" and corroborating damage image(s)." if relevant_damaged_image_ids else ".")
            ),
        )

    if relevant_damaged_image_ids and "corroborating_damage_image" in req.acceptable_alternatives:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="satisfied_by_alternative",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=False,
            satisfied_by_alternative_kind="corroborating_damage_image",
            supporting_evidence_ids=_ordered_unique(relevant_damaged_image_ids),
            clause_ids=req.clause_ids,
            reason=(
                "Reasonable evidence of damage is satisfied by acceptable alternative "
                "'corroborating_damage_image' (repair estimate is not universally mandatory under C-03)."
            ),
        )

    if relevant_other_doc_ids and "other_damage_documentation" in req.acceptable_alternatives:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="satisfied_by_alternative",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=False,
            satisfied_by_alternative_kind="other_damage_documentation",
            supporting_evidence_ids=_ordered_unique(relevant_other_doc_ids),
            clause_ids=req.clause_ids,
            reason=(
                "Reasonable evidence of damage is satisfied by acceptable alternative "
                "'other_damage_documentation'."
            ),
        )

    unusable, unusable_reason = _has_unusable_damage_artifact(
        evidence_store,
        analysis,
        image_outputs=image_outputs,
        pdf_outputs=pdf_outputs,
    )
    if unusable:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="unusable",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=req.mandatory,
            supporting_evidence_ids=(),
            clause_ids=req.clause_ids,
            reason=unusable_reason or "Submitted damage evidence was unusable after extraction.",
        )

    # Check if a damage-modality artifact was submitted and parsed (not missing, not extraction-failed)
    # yet failed to substantiate visible/documented damage (e.g., damage_detected=False or uncertain).
    inconclusive_ids = [
        ev.evidence_id
        for ev in evidences
        if ev.source_type in ("image", "pdf") and not _is_not_applicable(ev, rel_map)
    ]
    if inconclusive_ids:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="present",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=req.mandatory,
            supporting_evidence_ids=_ordered_unique(inconclusive_ids),
            clause_ids=req.clause_ids,
            reason=(
                "Damage-related artifact(s) are present, but they do not substantiate the reported "
                "damage (e.g., no visible damage detected or uncertain relevance); human review required under C-03."
            ),
        )

    return EvaluatedRequirement(
        requirement_id=req.requirement_id,
        evidence_kind=req.evidence_kind,
        status="missing",
        triggered=True,
        blocking_for=req.blocking_for,
        blocks_decision=req.mandatory,
        supporting_evidence_ids=(),
        clause_ids=req.clause_ids,
        reason=(
            "No reasonable evidence of damage was submitted; missing evidence is not proof of fraud "
            "and requires human review under Clause C-03."
        ),
    )


def _evaluate_generic_requirement(
    req: EvidenceRequirement,
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
    rel_map: dict[str, EvidenceRelevance],
    *,
    image_outputs: Sequence[ImageAnalysisOutput] | None,
    pdf_outputs: Sequence[PDFAnalysisOutput] | None,
) -> EvaluatedRequirement:
    evidences = evidence_store.evidences
    direct_ids = [
        ev.evidence_id
        for ev in evidences
        if _is_relevant(ev, rel_map)
        and (
            ev.attributes.get("document_type") == req.evidence_kind
            or ev.source_type == req.evidence_kind
            or req.evidence_kind in ev.attributes
        )
    ]
    if direct_ids:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="satisfied",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=False,
            supporting_evidence_ids=_ordered_unique(direct_ids),
            clause_ids=req.clause_ids,
            reason=f"Requirement '{req.evidence_kind}' is satisfied by relevant evidence.",
        )

    for alt in req.acceptable_alternatives:
        alt_ids = [
            ev.evidence_id
            for ev in evidences
            if _is_relevant(ev, rel_map)
            and (
                ev.attributes.get("document_type") == alt
                or ev.source_type == alt
                or alt in ev.attributes
            )
        ]
        if alt_ids:
            return EvaluatedRequirement(
                requirement_id=req.requirement_id,
                evidence_kind=req.evidence_kind,
                status="satisfied_by_alternative",
                triggered=True,
                blocking_for=req.blocking_for,
                blocks_decision=False,
                satisfied_by_alternative_kind=alt,
                supporting_evidence_ids=_ordered_unique(alt_ids),
                clause_ids=req.clause_ids,
                reason=f"Requirement '{req.evidence_kind}' is satisfied by acceptable alternative '{alt}'.",
            )

    unusable, unusable_reason = _has_unusable_damage_artifact(
        evidence_store,
        analysis,
        image_outputs=image_outputs,
        pdf_outputs=pdf_outputs,
    )
    if unusable:
        return EvaluatedRequirement(
            requirement_id=req.requirement_id,
            evidence_kind=req.evidence_kind,
            status="unusable",
            triggered=True,
            blocking_for=req.blocking_for,
            blocks_decision=req.mandatory,
            supporting_evidence_ids=(),
            clause_ids=req.clause_ids,
            reason=unusable_reason or f"Submitted artifact for '{req.evidence_kind}' was unusable.",
        )

    return EvaluatedRequirement(
        requirement_id=req.requirement_id,
        evidence_kind=req.evidence_kind,
        status="missing",
        triggered=True,
        blocking_for=req.blocking_for,
        blocks_decision=req.mandatory,
        supporting_evidence_ids=(),
        clause_ids=req.clause_ids,
        reason=(
            f"Evidence for '{req.evidence_kind}' was not provided"
            + (" (optional; non-blocking)." if not req.mandatory else ".")
        ),
    )


def evaluate_evidence_sufficiency(
    policy_package: PolicyPackage,
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
    *,
    image_outputs: Sequence[ImageAnalysisOutput] | None = None,
    pdf_outputs: Sequence[PDFAnalysisOutput] | None = None,
    has_collision_causation: bool = False,
) -> tuple[EvaluatedRequirement, ...]:
    """Evaluate all M1 PolicyPackage.evidence_requirements against claim evidence.

    Pure deterministic evaluator: never mutates inputs and keeps policy-aware
    sufficiency strictly separate from EvidenceValidator integrity checks.
    """
    if not isinstance(policy_package, PolicyPackage):
        raise TypeError("policy_package must be a PolicyPackage instance.")
    if not isinstance(evidence_store, EvidenceStore):
        raise TypeError("evidence_store must be an EvidenceStore instance.")
    if not isinstance(analysis, ConsistencyAnalysisResult):
        raise TypeError("analysis must be a ConsistencyAnalysisResult instance.")
    if evidence_store.claim_id != analysis.claim_id:
        raise ValueError(
            f"claim_id mismatch: evidence_store={evidence_store.claim_id!r}, "
            f"analysis={analysis.claim_id!r}."
        )

    rel_map = analysis.relevance_by_id()
    active_tags = _active_trigger_tags(
        policy_package, analysis, has_collision_causation=has_collision_causation
    )
    results: list[EvaluatedRequirement] = []

    for req in policy_package.evidence_requirements:
        triggered = any(tag in active_tags for tag in req.triggered_by)
        if not triggered:
            results.append(
                EvaluatedRequirement(
                    requirement_id=req.requirement_id,
                    evidence_kind=req.evidence_kind,
                    status="not_triggered",
                    triggered=False,
                    blocking_for=req.blocking_for,
                    blocks_decision=False,
                    supporting_evidence_ids=(),
                    clause_ids=req.clause_ids,
                    reason=(
                        f"Requirement '{req.requirement_id}' is not triggered for this "
                        f"policy/incident context (triggered_by={list(req.triggered_by)})."
                    ),
                )
            )
            continue

        if req.evidence_kind == "incident_description":
            results.append(
                _evaluate_incident_description(req, evidence_store.evidences, rel_map)
            )
        elif req.evidence_kind == "reasonable_damage_evidence":
            results.append(
                _evaluate_reasonable_damage_evidence(
                    req,
                    evidence_store,
                    analysis,
                    rel_map,
                    image_outputs=image_outputs,
                    pdf_outputs=pdf_outputs,
                )
            )
        else:
            results.append(
                _evaluate_generic_requirement(
                    req,
                    evidence_store,
                    analysis,
                    rel_map,
                    image_outputs=image_outputs,
                    pdf_outputs=pdf_outputs,
                )
            )

    return tuple(results)
