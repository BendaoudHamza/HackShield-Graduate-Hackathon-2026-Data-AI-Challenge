"""Deterministic Fraud Level 1 (basic) and Level 2 (full) screening engines (Milestone 3).

Strict architectural boundary: this module NEVER imports or consumes CoverageAssessment.
Coverage and fraud risk remain completely independent until DecisionRouter.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from datetime import date

from vericlaim.analysis.relevance import extract_lexical_signals, normalize_text
from vericlaim.coverage.models import EvaluatedRequirement
from vericlaim.fraud.models import (
    ClaimFraudAssessment,
    FraudCheckRecord,
    FraudRiskBand,
    FraudSignal,
)
from vericlaim.policy.models import PolicyPackage
from vericlaim.schemas.agent_contracts import FinalAnalysisResult
from vericlaim.schemas.analysis import ConsistencyAnalysisResult, ConsistencyFinding
from vericlaim.schemas.claim import NormalizedClaim
from vericlaim.schemas.evidence import Evidence, EvidenceStore
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput

_MATERIAL_CONTRADICTION_CHECKS: dict[str, tuple[str, str]] = {
    "incident_vs_document_date": (
        "l2-c04-date-contradiction",
        "Material temporal contradiction between declared incident date and relevant document date (Clause C-04 indicator; not proof of fraud).",
    ),
    "declared_vs_estimate_amount": (
        "l2-c04-amount-contradiction",
        "Material discrepancy between declared claim amount and relevant repair estimate amount (Clause C-04 indicator; not proof of fraud).",
    ),
    "incident_vs_estimate_damage": (
        "l2-c04-estimate-zone-contradiction",
        "Material spatial contradiction between declared damage description and relevant repair estimate zone (Clause C-04 indicator; not proof of fraud).",
    ),
    "declared_vs_visual_damage": (
        "l2-c04-visual-zone-contradiction",
        "Material spatial contradiction between declared/documented damage zone and relevant visual damage evidence (Clause C-04 indicator; not proof of fraud).",
    ),
}

_SEVERE_DAMAGE_RE = re.compile(r"\b(major|severe|grave|majeur|total|epave|destroyed)\b")
_COLLISION_TYPE_ALIASES = frozenset({"collision", "impact", "choc", "accrochage"})
_MECHANICAL_TYPE_ALIASES = frozenset({"mechanical_failure", "panne_mecanique", "mechanical"})


def _ordered_unique(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _evidence_map(store: EvidenceStore | None) -> dict[str, Evidence]:
    if store is None:
        return {}
    return {ev.evidence_id: ev for ev in store.evidences}


def _compute_claim_attachment_hashes(
    claim: NormalizedClaim,
    explicit_hashes: Mapping[str, str] | None,
) -> dict[str, str]:
    if explicit_hashes is not None:
        return {k: v for k, v in explicit_hashes.items() if isinstance(k, str) and isinstance(v, str)}
    hashes: dict[str, str] = {}
    for idx, att in enumerate(claim.attachments):
        if not att.exists or not att.resolved_path.is_file():
            continue
        try:
            digest = hashlib.sha256(att.resolved_path.read_bytes()).hexdigest()
        except OSError:
            continue
        key = f"{att.original_path}#{idx}" if att.original_path in hashes else att.original_path
        hashes[key] = digest
    return hashes


def _c04_clause_tuple(policy_package: PolicyPackage | None) -> tuple[str, ...]:
    if policy_package is None:
        return ("C-04",)
    return ("C-04",) if "C-04" in policy_package.clauses else ()


def evaluate_fraud_l1(
    claim: NormalizedClaim,
    *,
    policy_package: PolicyPackage | None = None,
    evidence_store: EvidenceStore | None = None,
    artifact_hashes: Mapping[str, str] | None = None,
    inception_proximity_days: int | None = 7,
    expiry_proximity_days: int | None = None,
    max_reporting_delay_days: int | None = None,
    declared_amount_alert_eur: float | None = None,
) -> ClaimFraudAssessment:
    """Run lightweight deterministic Level 1 fraud screening on basic claim & policy facts.

    - Never accepts CoverageAssessment.
    - Never fabricates thresholds, claimant histories, or prior claims.
    - Missing optional fields (e.g., ``declared_at``) are logged as limitations and do not
      automatically force ``unknown`` or ``high`` risk.
    """
    if not isinstance(claim, NormalizedClaim):
        raise TypeError("claim must be a NormalizedClaim instance.")
    if evidence_store is not None and evidence_store.claim_id != claim.claim_id:
        raise ValueError(
            f"claim_id mismatch: claim={claim.claim_id!r}, evidence_store={evidence_store.claim_id!r}."
        )
    if policy_package is not None and policy_package.policy_id != claim.policy.policy_id:
        raise ValueError(
            f"policy_id mismatch: claim={claim.policy.policy_id!r}, policy_package={policy_package.policy_id!r}."
        )

    ev_by_id = _evidence_map(evidence_store)
    signals: list[FraudSignal] = []
    checks: list[FraudCheckRecord] = []
    limitations: list[str] = []
    unknown_reasons: list[str] = []
    source_refs: list[str] = [claim.source_file]
    supporting_eids: list[str] = []

    def _present_eid(eid: str) -> tuple[str, ...]:
        return (eid,) if eid in ev_by_id else ()

    # 1. Form-internal temporal consistency & optional reporting delay
    if claim.declared_at is not None:
        declared_day = claim.declared_at.date()
        delay_days = (declared_day - claim.incident.incident_date).days
        date_eids = _present_eid("ev-form-incident-date")
        supporting_eids.extend(date_eids)
        if delay_days < 0:
            signals.append(
                FraudSignal(
                    signal_id="fs-l1-declared-before-incident",
                    rule_id="l1_declared_before_incident",
                    kind="form_inconsistency",
                    severity="medium",
                    description=(
                        f"Claim declared date ({declared_day.isoformat()}) precedes reported "
                        f"incident date ({claim.incident.incident_date.isoformat()}) by "
                        f"{abs(delay_days)} day(s); indicator requiring review, not proof of fraud."
                    ),
                    evidence_ids=date_eids,
                    source_refs=(claim.source_file,),
                )
            )
            checks.append(
                FraudCheckRecord(
                    check_id="l1_form_temporal_consistency",
                    status="signal_raised",
                    mandatory=True,
                    detail="Declared timestamp precedes reported incident date.",
                    evidence_ids=date_eids,
                )
            )
        elif max_reporting_delay_days is not None and delay_days > max_reporting_delay_days:
            signals.append(
                FraudSignal(
                    signal_id="fs-l1-reporting-delay",
                    rule_id="l1_reporting_delay_exceeded",
                    kind="temporal_anomaly",
                    severity="medium",
                    description=(
                        f"Reporting delay of {delay_days} day(s) exceeds configured threshold "
                        f"({max_reporting_delay_days} day(s)); indicator requiring review."
                    ),
                    evidence_ids=date_eids,
                    source_refs=(claim.source_file,),
                )
            )
            checks.append(
                FraudCheckRecord(
                    check_id="l1_form_temporal_consistency",
                    status="signal_raised",
                    mandatory=True,
                    detail=f"Reporting delay ({delay_days}d) exceeded configured threshold.",
                    evidence_ids=date_eids,
                )
            )
        else:
            checks.append(
                FraudCheckRecord(
                    check_id="l1_form_temporal_consistency",
                    status="completed_clear",
                    mandatory=True,
                    detail=f"Declared date ({declared_day.isoformat()}) is coherent with incident date.",
                    evidence_ids=date_eids,
                )
            )
    else:
        limitations.append(
            "Optional field 'declared_at' is absent from claim input; reporting-delay L1 check skipped."
        )
        checks.append(
            FraudCheckRecord(
                check_id="l1_form_temporal_consistency",
                status="unavailable_optional",
                mandatory=False,
                detail="declared_at not provided in claim payload.",
            )
        )

    # 2. Policy inception / expiry proximity (when policy effective dates are available)
    eff_from: date | None = (
        policy_package.effective_from if policy_package is not None else claim.policy.effective_from
    )
    eff_to: date | None = (
        policy_package.effective_to if policy_package is not None else claim.policy.effective_to
    )
    policy_ref = (
        policy_package.provenance.policy_source_ref
        if policy_package is not None
        else claim.policy.source_ref
    )

    if eff_from is not None:
        source_refs.append(policy_ref)
        days_since_inception = (claim.incident.incident_date - eff_from).days
        prox_eids = _ordered_unique(
            [*_present_eid("ev-form-incident-date"), *_present_eid("ev-policy-coverage")]
        )
        supporting_eids.extend(prox_eids)
        raised_prox = False

        if inception_proximity_days is not None and 0 <= days_since_inception <= inception_proximity_days:
            raised_prox = True
            signals.append(
                FraudSignal(
                    signal_id="fs-l1-near-policy-inception",
                    rule_id="l1_incident_near_inception",
                    kind="temporal_anomaly",
                    severity="medium",
                    description=(
                        f"Incident date ({claim.incident.incident_date.isoformat()}) occurred "
                        f"{days_since_inception} day(s) after policy inception "
                        f"({eff_from.isoformat()}); temporal indicator warranting verification."
                    ),
                    evidence_ids=prox_eids,
                    source_refs=(claim.source_file, policy_ref),
                )
            )

        if eff_to is not None and expiry_proximity_days is not None:
            days_to_expiry = (eff_to - claim.incident.incident_date).days
            if 0 <= days_to_expiry <= expiry_proximity_days:
                raised_prox = True
                signals.append(
                    FraudSignal(
                        signal_id="fs-l1-near-policy-expiry",
                        rule_id="l1_incident_near_expiry",
                        kind="temporal_anomaly",
                        severity="medium",
                        description=(
                            f"Incident date ({claim.incident.incident_date.isoformat()}) occurred "
                            f"{days_to_expiry} day(s) before policy expiry ({eff_to.isoformat()}); "
                            "temporal indicator warranting verification."
                        ),
                        evidence_ids=prox_eids,
                        source_refs=(claim.source_file, policy_ref),
                    )
                )

        checks.append(
            FraudCheckRecord(
                check_id="l1_policy_temporal_proximity",
                status="signal_raised" if raised_prox else "completed_clear",
                mandatory=True,
                detail=(
                    "Incident date proximity indicator raised."
                    if raised_prox
                    else f"Incident date is {days_since_inception} day(s) after policy inception."
                ),
                evidence_ids=prox_eids,
            )
        )
    else:
        limitations.append(
            "Policy effective_from date is unavailable; inception-proximity L1 check skipped."
        )
        checks.append(
            FraudCheckRecord(
                check_id="l1_policy_temporal_proximity",
                status="unavailable_optional",
                mandatory=False,
                detail="Policy effective_from date not present.",
            )
        )

    # 3. Intra-claim duplicate artifact hashes
    hashes = _compute_claim_attachment_hashes(claim, artifact_hashes)
    if len(hashes) >= 2:
        by_digest: dict[str, list[str]] = {}
        for ref, digest in hashes.items():
            by_digest.setdefault(digest, []).append(ref)
        dup_groups = [refs for refs in by_digest.values() if len(refs) > 1]
        if dup_groups:
            for idx, refs in enumerate(dup_groups, start=1):
                source_refs.extend(refs)
                signals.append(
                    FraudSignal(
                        signal_id=f"fs-l1-duplicate-artifact-{idx}",
                        rule_id="l1_duplicate_artifact_hash",
                        kind="duplicate_artifact",
                        severity="medium",
                        description=(
                            f"Duplicate attachment content hash detected across submitted "
                            f"artifacts {refs}; requires verification, not proof of fraud."
                        ),
                        source_refs=tuple(refs),
                    )
                )
            checks.append(
                FraudCheckRecord(
                    check_id="l1_duplicate_artifact_hashes",
                    status="signal_raised",
                    mandatory=True,
                    detail=f"Found {len(dup_groups)} duplicate attachment hash group(s).",
                )
            )
        else:
            checks.append(
                FraudCheckRecord(
                    check_id="l1_duplicate_artifact_hashes",
                    status="completed_clear",
                    mandatory=True,
                    detail=f"All {len(hashes)} hashed attachments have distinct SHA-256 digests.",
                )
            )
    else:
        checks.append(
            FraudCheckRecord(
                check_id="l1_duplicate_artifact_hashes",
                status="not_applicable",
                mandatory=False,
                detail="Fewer than two hashable attachments present in claim.",
            )
        )

    # 4. Form-internal coherence (incident_type vs description, zero amount with severe damage)
    desc = claim.incident.description
    desc_signals = extract_lexical_signals(desc)
    norm_type = normalize_text(claim.incident.incident_type) if claim.incident.incident_type else ""
    form_eids = _ordered_unique(
        [*_present_eid("ev-form-incident-description"), *_present_eid("ev-form-declared-amount")]
    )
    supporting_eids.extend(form_eids)
    form_signal_raised = False

    if (
        norm_type in _COLLISION_TYPE_ALIASES
        and desc_signals["negated_collision_terms"]
        and not desc_signals["collision_terms"]
    ):
        form_signal_raised = True
        signals.append(
            FraudSignal(
                signal_id="fs-l1-form-type-description-conflict",
                rule_id="l1_form_type_vs_description_conflict",
                kind="form_inconsistency",
                severity="medium",
                description=(
                    f"Declared incident.type={claim.incident.incident_type!r} conflicts with "
                    f"form description explicitly negating a collision ({desc!r})."
                ),
                evidence_ids=_present_eid("ev-form-incident-description"),
                source_refs=(claim.source_file,),
            )
        )

    if claim.declared_amount_eur == 0.0 and _SEVERE_DAMAGE_RE.search(desc_signals["normalized_text"]):
        form_signal_raised = True
        signals.append(
            FraudSignal(
                signal_id="fs-l1-zero-amount-major-damage",
                rule_id="l1_zero_amount_with_major_damage_description",
                kind="form_inconsistency",
                severity="medium",
                description=(
                    "Declared amount is 0 EUR while the incident description reports major/severe damage."
                ),
                evidence_ids=form_eids,
                source_refs=(claim.source_file, claim.declared_amount_source_ref),
            )
        )

    checks.append(
        FraudCheckRecord(
            check_id="l1_form_internal_coherence",
            status="signal_raised" if form_signal_raised else "completed_clear",
            mandatory=True,
            detail=(
                "Form-internal inconsistency detected."
                if form_signal_raised
                else "Structured claim form fields are internally coherent."
            ),
            evidence_ids=form_eids,
        )
    )

    # 5. Optional explicit declared-amount threshold (never invented)
    if declared_amount_alert_eur is not None:
        amt_eids = _present_eid("ev-form-declared-amount")
        supporting_eids.extend(amt_eids)
        if claim.declared_amount_eur > declared_amount_alert_eur:
            signals.append(
                FraudSignal(
                    signal_id="fs-l1-declared-amount-alert",
                    rule_id="l1_declared_amount_above_threshold",
                    kind="declared_amount_alert",
                    severity="medium",
                    description=(
                        f"Declared amount ({claim.declared_amount_eur:g} EUR) exceeds explicit "
                        f"alert threshold ({declared_amount_alert_eur:g} EUR)."
                    ),
                    evidence_ids=amt_eids,
                    source_refs=(claim.declared_amount_source_ref,),
                )
            )
            checks.append(
                FraudCheckRecord(
                    check_id="l1_declared_amount_threshold",
                    status="signal_raised",
                    mandatory=False,
                    detail="Declared amount exceeded explicit alert threshold.",
                    evidence_ids=amt_eids,
                )
            )
        else:
            checks.append(
                FraudCheckRecord(
                    check_id="l1_declared_amount_threshold",
                    status="completed_clear",
                    mandatory=False,
                    detail="Declared amount is within explicit alert threshold.",
                    evidence_ids=amt_eids,
                )
            )
    else:
        checks.append(
            FraudCheckRecord(
                check_id="l1_declared_amount_threshold",
                status="not_applicable",
                mandatory=False,
                detail="No explicit declared-amount threshold configured.",
            )
        )

    has_high = any(s.severity == "high" for s in signals)
    has_medium = any(s.severity == "medium" for s in signals)
    risk: FraudRiskBand
    if has_high:
        risk = "high"
        escalation = True
        investigate = True
        explanation = (
            f"Level 1 screening raised high-severity fraud indicator(s) for claim {claim.claim_id}; "
            "requires deeper assessment/review (signals are not proof of fraud)."
        )
    elif has_medium:
        risk = "medium"
        escalation = True
        investigate = True
        explanation = (
            f"Level 1 screening raised {len(signals)} basic anomaly indicator(s) for claim "
            f"{claim.claim_id}; escalation required for deeper review (not proof of fraud)."
        )
    else:
        risk = "low"
        escalation = False
        investigate = False
        explanation = (
            f"Level 1 deterministic screening completed all applicable basic checks for claim "
            f"{claim.claim_id} with no material anomaly signals."
        )

    return ClaimFraudAssessment(
        claim_id=claim.claim_id,
        level="basic",
        risk=risk,
        score=None,
        signals=tuple(signals),
        checks=tuple(checks),
        applicable_clause_ids=(),
        supporting_evidence_ids=_ordered_unique(supporting_eids),
        source_refs=_ordered_unique(source_refs),
        limitations=_ordered_unique(limitations),
        unknown_reasons=_ordered_unique(unknown_reasons),
        investigation_recommended=investigate,
        escalation_required=escalation,
        explanation=explanation,
    )


def evaluate_fraud_l2(
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
    *,
    final_analysis: FinalAnalysisResult | None = None,
    evaluated_requirements: Sequence[EvaluatedRequirement] | None = None,
    l1_assessment: ClaimFraudAssessment | None = None,
    policy_package: PolicyPackage | None = None,
    pdf_outputs: Sequence[PDFAnalysisOutput] | None = None,
    image_outputs: Sequence[ImageAnalysisOutput] | None = None,
) -> ClaimFraudAssessment:
    """Run deterministic Level 2 fraud assessment over validated evidence and analysis outputs.

    Strict invariants:
    - Never accepts ``CoverageAssessment`` (fraud and coverage remain independent).
    - Never treats missing evidence as fraud.
    - Never treats ``not_applicable`` evidence as a contradiction.
    - Uses ``low`` only when applicable mandatory fraud checks complete without material signals;
      uses ``unknown`` when a material applicable check cannot run due to missing, unusable,
      or ambiguous corroborating evidence or upstream validation failure.
    """
    if not isinstance(evidence_store, EvidenceStore):
        raise TypeError("evidence_store must be an EvidenceStore instance.")
    if not isinstance(analysis, ConsistencyAnalysisResult):
        raise TypeError("analysis must be a ConsistencyAnalysisResult instance.")
    if evidence_store.claim_id != analysis.claim_id:
        raise ValueError(
            f"claim_id mismatch: evidence_store={evidence_store.claim_id!r}, "
            f"analysis={analysis.claim_id!r}."
        )
    if final_analysis is not None:
        if not isinstance(final_analysis, FinalAnalysisResult):
            raise TypeError("final_analysis must be a FinalAnalysisResult instance or None.")
        if final_analysis.claim_id != evidence_store.claim_id:
            raise ValueError(
                f"claim_id mismatch: final_analysis={final_analysis.claim_id!r}, "
                f"evidence_store={evidence_store.claim_id!r}."
            )
    if l1_assessment is not None:
        if not isinstance(l1_assessment, ClaimFraudAssessment):
            raise TypeError("l1_assessment must be a ClaimFraudAssessment instance or None.")
        if l1_assessment.claim_id != evidence_store.claim_id:
            raise ValueError(
                f"claim_id mismatch: l1_assessment={l1_assessment.claim_id!r}, "
                f"evidence_store={evidence_store.claim_id!r}."
            )

    ev_by_id = _evidence_map(evidence_store)
    rel_map = analysis.relevance_by_id()
    c04_clauses = _c04_clause_tuple(policy_package)

    signals: list[FraudSignal] = []
    checks: list[FraudCheckRecord] = []
    limitations: list[str] = []
    unknown_reasons: list[str] = []
    applicable_clauses: list[str] = []
    supporting_eids: list[str] = []
    source_refs: list[str] = []

    # Carry over validated L1 signals & limitations (without mutating L1).
    if l1_assessment is not None:
        for sig in l1_assessment.signals:
            signals.append(sig)
            supporting_eids.extend(eid for eid in sig.evidence_ids if eid in ev_by_id)
            source_refs.extend(sig.source_refs)
            applicable_clauses.extend(sig.clause_ids)
        limitations.extend(l1_assessment.limitations)
        if l1_assessment.risk == "unknown":
            unknown_reasons.extend(l1_assessment.unknown_reasons)

    # 1. Upstream evidence analysis validation check
    if final_analysis is not None and not final_analysis.validation_passed:
        reason = (
            "Upstream evidence validation failed ("
            + ("; ".join(final_analysis.validation_errors) or "validation_passed=False")
            + "); cross-modal fraud checks cannot be relied upon."
        )
        unknown_reasons.append(reason)
        limitations.append(reason)
        checks.append(
            FraudCheckRecord(
                check_id="l2_analysis_validation",
                status="blocked_missing_evidence",
                mandatory=True,
                detail=reason,
            )
        )
        return ClaimFraudAssessment(
            claim_id=evidence_store.claim_id,
            level="full",
            risk="unknown",
            score=None,
            signals=tuple(signals),
            checks=tuple(checks),
            applicable_clause_ids=_ordered_unique(applicable_clauses),
            supporting_evidence_ids=_ordered_unique(supporting_eids),
            source_refs=_ordered_unique(source_refs),
            limitations=_ordered_unique(limitations),
            unknown_reasons=_ordered_unique(unknown_reasons),
            investigation_recommended=False,
            escalation_required=True,
            explanation=(
                f"Fraud risk is 'unknown' for claim {evidence_store.claim_id} because upstream "
                "evidence validation did not pass; technical failure is not treated as fraud."
            ),
        )

    checks.append(
        FraudCheckRecord(
            check_id="l2_analysis_validation",
            status="completed_clear",
            mandatory=True,
            detail="EvidenceStore and ConsistencyAnalysisResult passed structural preconditions.",
        )
    )

    # 2. Cross-modal material contradictions (C-04) & non-material inconsistencies
    contradiction_count = 0
    non_material_count = 0
    for finding in analysis.findings:
        if finding.check not in _MATERIAL_CONTRADICTION_CHECKS:
            continue

        valid_relevant_eids = _ordered_unique(
            [
                eid
                for eid in finding.evidence_ids
                if eid in ev_by_id
                and (eid not in rel_map or rel_map[eid].status == "relevant")
            ]
        )
        refs = _ordered_unique(
            [ev_by_id[eid].source_ref for eid in valid_relevant_eids if ev_by_id[eid].source_ref]
        )

        if finding.outcome == "inconsistent":
            if not valid_relevant_eids:
                limitations.append(
                    f"Ignored ungrounded or non-relevant inconsistent finding '{finding.check}'."
                )
                continue
            rule_id, base_desc = _MATERIAL_CONTRADICTION_CHECKS[finding.check]
            contradiction_count += 1
            sig = FraudSignal(
                signal_id=f"fs-l2-{finding.check.replace('_', '-')}",
                rule_id=rule_id,
                kind="material_contradiction",
                severity="high",
                description=f"{base_desc} Detail: {finding.message}",
                clause_ids=c04_clauses,
                evidence_ids=valid_relevant_eids,
                source_refs=refs,
            )
            signals.append(sig)
            applicable_clauses.extend(c04_clauses)
            supporting_eids.extend(valid_relevant_eids)
            source_refs.extend(refs)
            checks.append(
                FraudCheckRecord(
                    check_id=f"l2_check_{finding.check}",
                    status="signal_raised",
                    mandatory=True,
                    detail=f"Verified material contradiction in {finding.check}.",
                    evidence_ids=valid_relevant_eids,
                )
            )
        elif finding.outcome == "ambiguous" and finding.check == "declared_vs_estimate_amount":
            # Moderate numeric discrepancy (20%-50% between relevant form & estimate):
            # non-material inconsistency -> medium indicator, NOT high fraud.
            if valid_relevant_eids:
                non_material_count += 1
                sig = FraudSignal(
                    signal_id="fs-l2-moderate-amount-gap",
                    rule_id="l2_moderate_amount_discrepancy",
                    kind="non_material_inconsistency",
                    severity="medium",
                    description=(
                        f"Moderate discrepancy between declared amount and relevant estimate "
                        f"({finding.message}); warrants verification, insufficient for high fraud."
                    ),
                    clause_ids=(),
                    evidence_ids=valid_relevant_eids,
                    source_refs=refs,
                )
                signals.append(sig)
                supporting_eids.extend(valid_relevant_eids)
                source_refs.extend(refs)
                checks.append(
                    FraudCheckRecord(
                        check_id=f"l2_check_{finding.check}",
                        status="signal_raised",
                        mandatory=True,
                        detail="Moderate amount gap recorded as medium non-material inconsistency.",
                        evidence_ids=valid_relevant_eids,
                    )
                )
        elif finding.outcome == "consistent":
            supporting_eids.extend(valid_relevant_eids)
            source_refs.extend(refs)
            checks.append(
                FraudCheckRecord(
                    check_id=f"l2_check_{finding.check}",
                    status="completed_clear",
                    mandatory=True,
                    detail=f"Cross-modal check {finding.check} completed with consistent evidence.",
                    evidence_ids=valid_relevant_eids,
                )
            )
        elif finding.outcome == "skipped":
            checks.append(
                FraudCheckRecord(
                    check_id=f"l2_check_{finding.check}",
                    status="not_applicable",
                    mandatory=False,
                    detail=f"Check {finding.check} skipped ({finding.message}).",
                )
            )

    # 3. Reflection diagnostics (never automatically treated as fraud proof)
    if final_analysis is not None and final_analysis.reflection_output.critiques:
        for critique in final_analysis.reflection_output.critiques:
            if critique.category in ("insufficient_evidence", "inconsistent_assessment"):
                limitations.append(
                    f"Reflection audit note ({critique.category}): {critique.message}"
                )

    # 4. Optional document/image forensics indicators (when supplied by multimodal agents)
    forensic_checked = False
    for idx, pdf_out in enumerate(pdf_outputs or (), start=1):
        meta = pdf_out.extraction_metadata
        flags = meta.get("forensic_flags")
        manip = meta.get("manipulation_detected") is True
        if manip or (isinstance(flags, list) and flags):
            forensic_checked = True
            flag_text = ", ".join(str(x) for x in flags) if isinstance(flags, list) and flags else "manipulation_detected"
            signals.append(
                FraudSignal(
                    signal_id=f"fs-l2-pdf-forensics-{idx}",
                    rule_id="l2_document_manipulation_indicator",
                    kind="document_manipulation",
                    severity="high" if manip else "medium",
                    description=(
                        f"Document forensics indicator on {pdf_out.source_ref}: {flag_text} "
                        "(requires investigation; not proof of fraud)."
                    ),
                    clause_ids=c04_clauses if manip else (),
                    source_refs=(pdf_out.source_ref,),
                )
            )
            if manip:
                applicable_clauses.extend(c04_clauses)
            source_refs.append(pdf_out.source_ref)

    for idx, img_out in enumerate(image_outputs or (), start=1):
        meta = img_out.extraction_metadata
        flags = meta.get("forensic_flags")
        manip = meta.get("manipulation_detected") is True
        if manip or (isinstance(flags, list) and flags):
            forensic_checked = True
            flag_text = ", ".join(str(x) for x in flags) if isinstance(flags, list) and flags else "manipulation_detected"
            signals.append(
                FraudSignal(
                    signal_id=f"fs-l2-image-forensics-{idx}",
                    rule_id="l2_image_manipulation_indicator",
                    kind="document_manipulation",
                    severity="high" if manip else "medium",
                    description=(
                        f"Image forensics indicator on {img_out.source_ref}: {flag_text} "
                        "(requires investigation; not proof of fraud)."
                    ),
                    clause_ids=c04_clauses if manip else (),
                    source_refs=(img_out.source_ref,),
                )
            )
            if manip:
                applicable_clauses.extend(c04_clauses)
            source_refs.append(img_out.source_ref)

    checks.append(
        FraudCheckRecord(
            check_id="l2_file_forensics",
            status="signal_raised" if forensic_checked else "unavailable_optional",
            mandatory=False,
            detail=(
                "File forensics indicators recorded from multimodal metadata."
                if forensic_checked
                else "No file-forensics indicators available from multimodal backends (optional)."
            ),
        )
    )

    # 5. Cross-modal corroboration sufficiency check (Low vs Unknown semantics)
    corroboration_blocked_reasons: list[str] = []

    if evaluated_requirements is not None:
        for req in evaluated_requirements:
            if req.triggered and req.blocks_decision and "fraud_confidence" in req.blocking_for:
                corroboration_blocked_reasons.append(
                    f"Required corroborating evidence '{req.requirement_id}' has status "
                    f"'{req.status}' ({req.reason})."
                )
    else:
        # Standalone L2 path (when EvaluatedRequirements are not provided explicitly):
        # check whether applicable collision/damage corroboration was missing or ambiguous.
        findings_by_check: dict[str, ConsistencyFinding] = {f.check: f for f in analysis.findings}
        suff = findings_by_check.get("evidence_sufficiency")
        if suff is not None and suff.outcome == "ambiguous":
            corroboration_blocked_reasons.append(
                f"Applicable evidence sufficiency check is ambiguous: {suff.message}"
            )

    # Visual or temporal/spatial ambiguity (excluding moderate amount gap already handled above)
    for finding in analysis.findings:
        if (
            finding.check in ("declared_vs_visual_damage", "incident_vs_document_date", "incident_vs_estimate_damage")
            and finding.outcome == "ambiguous"
        ):
            corroboration_blocked_reasons.append(
                f"Applicable cross-modal check '{finding.check}' remained ambiguous: {finding.message}"
            )

    # Uncertain relevance on damage-modality evidence prevents reliable corroboration.
    uncertain_eids = [
        ev.evidence_id
        for ev in evidence_store.evidences
        if ev.source_type in ("pdf", "image", "audio")
        and ev.evidence_id in rel_map
        and rel_map[ev.evidence_id].status == "uncertain"
    ]
    if uncertain_eids:
        corroboration_blocked_reasons.append(
            f"Uncertain evidence relevance ({', '.join(uncertain_eids)}) prevents conclusive cross-modal fraud screening."
        )

    if corroboration_blocked_reasons:
        unknown_reasons.extend(corroboration_blocked_reasons)
        checks.append(
            FraudCheckRecord(
                check_id="l2_corroboration_sufficiency",
                status="blocked_missing_evidence",
                mandatory=True,
                detail=" ".join(corroboration_blocked_reasons),
            )
        )
    else:
        checks.append(
            FraudCheckRecord(
                check_id="l2_corroboration_sufficiency",
                status="completed_clear",
                mandatory=True,
                detail="All applicable mandatory fraud corroboration checks were able to complete.",
            )
        )

    # 6. Risk band aggregation (strictly preserving unknown != low and missing != fraud)
    has_high = any(s.severity == "high" for s in signals)
    has_medium = any(s.severity == "medium" for s in signals)

    risk: FraudRiskBand
    if has_high:
        risk = "high"
        escalation = True
        investigate = True
        explanation = (
            f"High fraud risk indicator(s) identified for claim {evidence_store.claim_id} based "
            f"on {contradiction_count} verified material contradiction(s) / high-severity signal(s); "
            "fraud review required under Clause C-04 (signals are not proof of fraud)."
        )
    elif has_medium:
        risk = "medium"
        escalation = True
        investigate = True
        if unknown_reasons:
            limitations.extend(unknown_reasons)
        explanation = (
            f"Medium fraud risk indicator(s) identified for claim {evidence_store.claim_id} "
            f"({len(signals)} signal(s)); human review recommended (not proof of fraud)."
        )
    elif unknown_reasons:
        risk = "unknown"
        escalation = True
        investigate = False
        explanation = (
            f"Fraud risk is 'unknown' for claim {evidence_store.claim_id} because applicable "
            f"corroboration check(s) could not be completed ({'; '.join(_ordered_unique(unknown_reasons))}); "
            "missing or ambiguous evidence is not treated as fraud nor as low risk."
        )
    else:
        risk = "low"
        escalation = False
        investigate = False
        explanation = (
            f"Low fraud risk for claim {evidence_store.claim_id}: all applicable mandatory "
            "fraud checks completed without material contradiction or anomaly signals."
        )

    return ClaimFraudAssessment(
        claim_id=evidence_store.claim_id,
        level="full",
        risk=risk,
        score=None,
        signals=tuple(signals),
        checks=tuple(checks),
        applicable_clause_ids=_ordered_unique(applicable_clauses),
        supporting_evidence_ids=_ordered_unique(supporting_eids),
        source_refs=_ordered_unique(source_refs),
        limitations=_ordered_unique(limitations),
        unknown_reasons=_ordered_unique(unknown_reasons) if risk == "unknown" else (),
        investigation_recommended=investigate,
        escalation_required=escalation,
        explanation=explanation,
    )
