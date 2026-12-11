"""Deterministic, three-valued CoverageEngine (final path first — Milestone 2)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

from vericlaim.analysis.relevance import extract_lexical_signals
from vericlaim.coverage.logic import TriBool, check_outcome_invariance, tri_and, tri_not
from vericlaim.coverage.manifest_gate import ManifestAssessment
from vericlaim.coverage.models import (
    BlockingUnknown,
    CoverageAssessment,
    CoverageDecision,
    CoverageStage,
    DeductibleComputation,
    DeterminacyStatus,
    EvaluatedRequirement,
    FactBasis,
    RuleEvaluationStatus,
    RuleEvaluationTrace,
    validate_assessment_provenance,
)
from vericlaim.coverage.sufficiency import evaluate_evidence_sufficiency
from vericlaim.fraud.models import ClaimFraudAssessment
from vericlaim.policy.models import PolicyPackage
from vericlaim.schemas.agent_contracts import FinalAnalysisResult
from vericlaim.schemas.analysis import ConsistencyAnalysisResult, ConsistencyFinding
from vericlaim.schemas.evidence import Evidence, EvidenceStore
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput

if TYPE_CHECKING:
    from vericlaim.orchestration.basic_facts import BasicClaimFacts

_CROSS_MODAL_CHECKS = frozenset(
    {
        "incident_vs_document_date",
        "declared_vs_estimate_amount",
        "incident_vs_estimate_damage",
        "declared_vs_visual_damage",
    }
)
_DAMAGE_CHECKS = frozenset({"incident_vs_estimate_damage", "declared_vs_visual_damage"})


def _ordered_unique(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _clause_refs(policy_package: PolicyPackage, clause_ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        policy_package.clauses[cid].source_ref
        for cid in clause_ids
        if cid in policy_package.clauses
    )


def _extract_causation_predicates(
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
) -> tuple[TriBool, TriBool, TriBool, tuple[str, ...]]:
    """Derive deterministic (is_mechanical_failure, no_insured_collision, is_collision_event, form_eids).

    Preserves exact C-02 causation semantics:
    - Mechanical failure without an insured collision -> (TRUE, TRUE, FALSE)
    - Mechanical failure caused by an insured collision -> (TRUE, FALSE, TRUE)
    - Mechanical failure with unestablished collision causation -> (TRUE, UNKNOWN, UNKNOWN)
    - Collision without mechanical failure -> (FALSE, FALSE, TRUE)
    """
    form_evidences = [ev for ev in evidence_store.evidences if ev.source_type == "form"]
    form_ids = _ordered_unique(
        [
            ev.evidence_id
            for ev in form_evidences
            if "description" in ev.attributes
            or "incident_type" in ev.attributes
            or "caused_by_collision" in ev.attributes
        ]
    )

    descriptions: list[str] = []
    explicit_caused_by_collision: bool | None = None
    for ev in form_evidences:
        raw_desc = ev.attributes.get("description")
        if isinstance(raw_desc, str) and raw_desc.strip():
            descriptions.append(raw_desc.strip())
        if isinstance(ev.attributes.get("caused_by_collision"), bool):
            explicit_caused_by_collision = ev.attributes["caused_by_collision"]

    combined_desc = " ".join(descriptions)
    signals = extract_lexical_signals(combined_desc) if combined_desc else {
        "collision_terms": [],
        "mechanical_terms": [],
        "negated_collision_terms": [],
    }
    has_negated_collision = bool(signals["negated_collision_terms"])
    has_collision_terms = bool(signals["collision_terms"])
    has_mechanical_terms = bool(signals["mechanical_terms"])

    if analysis.incident_category == "mechanical_failure" or has_mechanical_terms:
        is_mechanical_failure = TriBool.TRUE
    elif analysis.incident_category == "collision":
        is_mechanical_failure = TriBool.FALSE
    else:
        is_mechanical_failure = TriBool.UNKNOWN

    if explicit_caused_by_collision is True:
        no_insured_collision = TriBool.FALSE
    elif explicit_caused_by_collision is False:
        no_insured_collision = TriBool.TRUE
    elif has_negated_collision and not has_collision_terms:
        no_insured_collision = TriBool.TRUE
    elif analysis.incident_category == "collision" or has_collision_terms:
        no_insured_collision = TriBool.FALSE
    else:
        no_insured_collision = TriBool.UNKNOWN

    is_collision_event = tri_not(no_insured_collision)
    return is_mechanical_failure, no_insured_collision, is_collision_event, form_ids


def _evaluate_damage_consistency(
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
    evaluated_requirements: Sequence[EvaluatedRequirement],
) -> tuple[TriBool, bool, tuple[str, ...], list[str], list[BlockingUnknown]]:
    """Evaluate C-01's second condition: whether reported damage is consistent with declared event.

    Returns ``(predicate_value, has_material_contradiction, supporting_eids, reason_codes, unknowns)``.
    """
    rel_map = analysis.relevance_by_id()
    findings_by_check: dict[str, ConsistencyFinding] = {f.check: f for f in analysis.findings}
    reason_codes: list[str] = []
    unknowns: list[BlockingUnknown] = []
    supporting_eids: list[str] = []

    contradicting_findings = [
        f
        for f in analysis.findings
        if f.check in _CROSS_MODAL_CHECKS and f.outcome == "inconsistent"
    ]
    if contradicting_findings:
        cited = _ordered_unique(
            [eid for f in contradicting_findings for eid in f.evidence_ids]
        )
        supporting_eids.extend(cited)
        checks = ", ".join(f.check for f in contradicting_findings)
        reason_codes.append("material_contradiction_prevents_c01_consistency")
        unknowns.append(
            BlockingUnknown(
                predicate_name="reported_damage_consistent",
                reason=(
                    f"Verified material contradiction(s) in {checks} prevent establishing that "
                    "reported damage is consistent with the declared event under Clause C-01 "
                    "(contradictions require fraud review under C-04 and are not treated as an "
                    "automatic coverage exclusion)."
                ),
                blocking_for=("coverage",),
                clause_ids=("C-01", "C-04"),
                related_evidence_ids=cited,
                resolvable_by=("fraud_review", "human_review"),
            )
        )
        return TriBool.UNKNOWN, True, _ordered_unique(supporting_eids), reason_codes, unknowns

    blocking_reqs = [
        r for r in evaluated_requirements if r.blocks_decision and "coverage" in r.blocking_for
    ]
    if blocking_reqs:
        req_eids = _ordered_unique([eid for r in blocking_reqs for eid in r.supporting_evidence_ids])
        supporting_eids.extend(req_eids)
        for req in blocking_reqs:
            reason_codes.append(f"evidence_requirement_{req.status}")
            unknowns.append(
                BlockingUnknown(
                    predicate_name="reported_damage_consistent",
                    reason=req.reason,
                    blocking_for=req.blocking_for,
                    clause_ids=req.clause_ids,
                    related_evidence_ids=req.supporting_evidence_ids,
                    resolvable_by=("repair_estimate", "corroborating_damage_image", "human_review"),
                )
            )
        return TriBool.UNKNOWN, False, _ordered_unique(supporting_eids), reason_codes, unknowns

    ambiguous_checks = [
        f
        for f in analysis.findings
        if f.check in _CROSS_MODAL_CHECKS and f.outcome == "ambiguous"
    ]
    uncertain_damage_eids = [
        ev.evidence_id
        for ev in evidence_store.evidences
        if ev.source_type in ("pdf", "image")
        and ev.evidence_id in rel_map
        and rel_map[ev.evidence_id].status == "uncertain"
    ]
    if ambiguous_checks or uncertain_damage_eids:
        cited = _ordered_unique(
            [
                *(eid for f in ambiguous_checks for eid in f.evidence_ids),
                *uncertain_damage_eids,
            ]
        )
        supporting_eids.extend(cited)
        reason_codes.append("ambiguous_or_uncertain_damage_evidence")
        unknowns.append(
            BlockingUnknown(
                predicate_name="reported_damage_consistent",
                reason=(
                    "Damage consistency remains ambiguous or relies on uncertain evidence; "
                    "Clause C-01 consistency cannot be established without human review."
                ),
                blocking_for=("coverage",),
                clause_ids=("C-01", "C-03"),
                related_evidence_ids=cited,
                resolvable_by=("human_review", "corroborating_damage_image", "repair_estimate"),
            )
        )
        return TriBool.UNKNOWN, False, _ordered_unique(supporting_eids), reason_codes, unknowns

    consistent_damage_findings = [
        f
        for check_name in _DAMAGE_CHECKS
        if (f := findings_by_check.get(check_name)) is not None and f.outcome == "consistent"
    ]
    if consistent_damage_findings:
        cited = _ordered_unique(
            [
                *(eid for f in consistent_damage_findings for eid in f.evidence_ids),
                *(
                    eid
                    for check_name in ("incident_vs_document_date", "declared_vs_estimate_amount")
                    if (f := findings_by_check.get(check_name)) is not None
                    and f.outcome == "consistent"
                    for eid in f.evidence_ids
                ),
            ]
        )
        supporting_eids.extend(cited)
        return TriBool.TRUE, False, _ordered_unique(supporting_eids), reason_codes, unknowns

    reason_codes.append("damage_consistency_not_established")
    unknowns.append(
        BlockingUnknown(
            predicate_name="reported_damage_consistent",
            reason="No completed damage-consistency check confirmed consistency under Clause C-01.",
            blocking_for=("coverage",),
            clause_ids=("C-01", "C-03"),
            related_evidence_ids=(),
            resolvable_by=("repair_estimate", "corroborating_damage_image", "human_review"),
        )
    )
    return TriBool.UNKNOWN, False, _ordered_unique(supporting_eids), reason_codes, unknowns


def _compute_deductible(
    *,
    policy_package: PolicyPackage,
    evidence_store: EvidenceStore,
    analysis: ConsistencyAnalysisResult,
) -> tuple[DeductibleComputation | None, RuleEvaluationTrace | None, list[str], list[str]]:
    """Compute C-05 deductible strictly for covered claims with established eligible amount."""
    if policy_package.deductible is None or "C-05" not in policy_package.clauses:
        return None, None, [], []

    rel_map = analysis.relevance_by_id()
    amount_evidences: list[tuple[Evidence, float]] = []
    for ev in evidence_store.evidences:
        if ev.source_type != "pdf" or "amount_eur" not in ev.attributes:
            continue
        rel = rel_map.get(ev.evidence_id)
        if rel is not None and rel.status != "relevant":
            continue
        raw = ev.attributes["amount_eur"]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        val = float(raw)
        if math.isfinite(val) and val >= 0.0:
            amount_evidences.append((ev, val))

    if not amount_evidences:
        trace = RuleEvaluationTrace(
            rule_id="deductible:c05",
            rule_type="deductible",
            clause_ids=("C-05",),
            clause_source_refs=_clause_refs(policy_package, ("C-05",)),
            predicates={"eligible_repair_amount_established": TriBool.FALSE},
            result=TriBool.UNKNOWN,
            status="unknown",
            supporting_evidence_ids=(),
            explanation=(
                "Coverage is established, but no relevant repair estimate amount is available; "
                "Clause C-05 deductible subtraction is deferred until eligible amount is established."
            ),
        )
        return (
            None,
            trace,
            ["eligible_repair_amount_not_established"],
            [
                "Eligible repair amount is not yet established by a relevant repair estimate; "
                "Clause C-05 payable amount cannot be computed."
            ],
        )

    distinct_amounts = {round(val, 2) for _, val in amount_evidences}
    if len(distinct_amounts) > 1:
        eids = _ordered_unique([ev.evidence_id for ev, _ in amount_evidences])
        trace = RuleEvaluationTrace(
            rule_id="deductible:c05",
            rule_type="deductible",
            clause_ids=("C-05",),
            clause_source_refs=_clause_refs(policy_package, ("C-05",)),
            predicates={"eligible_repair_amount_established": TriBool.UNKNOWN},
            result=TriBool.UNKNOWN,
            status="unknown",
            supporting_evidence_ids=eids,
            explanation=(
                "Multiple relevant repair estimates report differing amounts; eligible repair "
                "amount is ambiguous and Clause C-05 deductible cannot be computed."
            ),
        )
        return (
            None,
            trace,
            ["ambiguous_eligible_repair_amount"],
            [
                "Conflicting relevant repair estimate amounts prevent deterministic C-05 deductible computation."
            ],
        )

    ev, eligible_amount = amount_evidences[0]
    deductible_eur = policy_package.deductible.deductible_eur
    raw_net = round(eligible_amount - deductible_eur, 2)
    payable = round(max(0.0, raw_net), 2)
    applied = round(min(eligible_amount, deductible_eur), 2)
    below_or_eq = eligible_amount <= deductible_eur

    if below_or_eq:
        formula = (
            f"max(0, {eligible_amount:g} - {deductible_eur:g}) = {payable:g} EUR "
            f"(eligible amount <= deductible; raw difference {raw_net:g} EUR)"
        )
    else:
        formula = f"{eligible_amount:g} - {deductible_eur:g} = {payable:g} EUR"

    computation = DeductibleComputation(
        clause_ids=("C-05",),
        deductible_eur=deductible_eur,
        eligible_repair_amount_eur=eligible_amount,
        deductible_applied_eur=applied,
        payable_amount_eur=payable,
        raw_net_eur=raw_net,
        amount_below_or_equal_deductible=below_or_eq,
        supporting_evidence_ids=(ev.evidence_id,),
        formula=formula,
    )
    trace = RuleEvaluationTrace(
        rule_id="deductible:c05",
        rule_type="deductible",
        clause_ids=("C-05",),
        clause_source_refs=_clause_refs(policy_package, ("C-05",)),
        predicates={"eligible_repair_amount_established": TriBool.TRUE},
        result=TriBool.TRUE,
        status="satisfied",
        supporting_evidence_ids=(ev.evidence_id,),
        explanation=f"Clause C-05 deductible applied: {formula}.",
    )
    extra_codes = ["eligible_amount_within_deductible"] if below_or_eq else ["deductible_applied"]
    return computation, trace, extra_codes, []


class CoverageEngine:
    """Deterministic, three-valued coverage engine operating on M1 PolicyPackage."""

    def evaluate(
        self,
        policy_package: PolicyPackage,
        evidence_store: EvidenceStore,
        analysis: ConsistencyAnalysisResult,
        *,
        stage: CoverageStage = "final",
        fact_basis: FactBasis = "validated",
        final_analysis: FinalAnalysisResult | None = None,
        image_outputs: Sequence[ImageAnalysisOutput] | None = None,
        pdf_outputs: Sequence[PDFAnalysisOutput] | None = None,
    ) -> CoverageAssessment:
        """Evaluate coverage deterministically using Kleene K3 logic and outcome invariance.

        Milestone 2 implements ``stage="final"`` only; ``stage="preliminary"`` is deferred
        to Milestone 5.
        """
        if stage != "final":
            raise NotImplementedError(
                "Preliminary coverage evaluation (stage='preliminary') is deferred to Milestone 5."
            )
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
        if final_analysis is not None:
            if not isinstance(final_analysis, FinalAnalysisResult):
                raise TypeError("final_analysis must be a FinalAnalysisResult instance or None.")
            if final_analysis.claim_id != evidence_store.claim_id:
                raise ValueError(
                    f"claim_id mismatch: final_analysis={final_analysis.claim_id!r}, "
                    f"evidence_store={evidence_store.claim_id!r}."
                )

        # 1. Fail closed to undetermined if upstream EvidenceValidator rejected the analysis.
        if final_analysis is not None and not final_analysis.validation_passed:
            assessment = CoverageAssessment(
                stage="final",
                decision="undetermined",
                determinacy="indeterminate",
                policy_id=policy_package.policy_id,
                policy_source_revision=policy_package.source_revision_id,
                policy_catalogue_revision=policy_package.catalogue_revision,
                policy_resolution_status=policy_package.resolution_status,
                policy_validity_status=policy_package.validity_status,
                fact_basis=fact_basis,
                applicable_clause_ids=(),
                supporting_evidence_ids=(),
                rule_trace=(
                    RuleEvaluationTrace(
                        rule_id="validation:upstream_evidence_analysis",
                        rule_type="evidence_requirement",
                        predicates={"evidence_validation_passed": TriBool.FALSE},
                        result=TriBool.UNKNOWN,
                        status="unknown",
                        explanation=(
                            "Upstream evidence validation failed; coverage cannot be determined "
                            "from unvalidated analysis."
                        ),
                    ),
                ),
                blocking_unknowns=(
                    BlockingUnknown(
                        predicate_name="evidence_validation_passed",
                        reason=(
                            "Evidence analysis failed deterministic validation: "
                            + ("; ".join(final_analysis.validation_errors) or "validation_passed=False")
                        ),
                        blocking_for=("coverage", "payable_amount", "fraud_confidence"),
                        resolvable_by=("human_review",),
                    ),
                ),
                evaluated_requirements=(),
                deductible=None,
                limitations=tuple(final_analysis.validation_errors)
                or ("Upstream evidence validation did not pass.",),
                reason_codes=("evidence_validation_failed",),
                explanation=(
                    "Coverage is undetermined because upstream evidence analysis did not pass "
                    "deterministic validation."
                ),
            )
            validate_assessment_provenance(
                assessment, policy_package=policy_package, evidence_store=evidence_store
            )
            return assessment

        # 2. Unresolved policy (not_found or ambiguous_version) -> undetermined.
        if policy_package.resolution_status != "resolved":
            assessment = self._build_unresolved_policy_assessment(
                stage="final",
                fact_basis=fact_basis,
                policy_package=policy_package,
            )
            validate_assessment_provenance(
                assessment, policy_package=policy_package, evidence_store=evidence_store
            )
            return assessment

        # 3. Derive validated predicates and evidence sufficiency for final evaluation.
        policy_ev_ids = _ordered_unique(
            [
                ev.evidence_id
                for ev in evidence_store.evidences
                if ev.source_type == "contract"
                or (ev.source_type == "form" and "incident_date" in ev.attributes)
            ]
        )

        is_mechanical_failure, no_insured_collision, is_collision_event, causation_eids = (
            _extract_causation_predicates(evidence_store, analysis)
        )

        evaluated_requirements = evaluate_evidence_sufficiency(
            policy_package,
            evidence_store,
            analysis,
            image_outputs=image_outputs,
            pdf_outputs=pdf_outputs,
            has_collision_causation=(is_collision_event is TriBool.TRUE),
        )

        (
            reported_damage_consistent,
            has_material_contradiction,
            damage_eids,
            damage_reason_codes,
            damage_unknowns,
        ) = _evaluate_damage_consistency(evidence_store, analysis, evaluated_requirements)

        assessment = self._evaluate_resolved_rules(
            stage="final",
            fact_basis=fact_basis,
            policy_package=policy_package,
            policy_ev_ids=policy_ev_ids,
            causation_eids=causation_eids,
            damage_eids=damage_eids,
            is_mechanical_failure=is_mechanical_failure,
            no_insured_collision=no_insured_collision,
            is_collision_event=is_collision_event,
            reported_damage_consistent=reported_damage_consistent,
            has_material_contradiction=has_material_contradiction,
            damage_reason_codes=damage_reason_codes,
            damage_unknowns=damage_unknowns,
            evaluated_requirements=evaluated_requirements,
            extra_limitations=(),
            evidence_store=evidence_store,
            analysis=analysis,
        )
        validate_assessment_provenance(
            assessment, policy_package=policy_package, evidence_store=evidence_store
        )
        return assessment

    def evaluate_preliminary(
        self,
        policy_package: PolicyPackage,
        basic_facts: BasicClaimFacts,
        fraud_l1: ClaimFraudAssessment,
        manifest_result: ManifestAssessment,
        *,
        evidence_store: EvidenceStore | None = None,
    ) -> CoverageAssessment:
        """Evaluate preliminary coverage over declared BasicClaimFacts (Stage S3).

        Reuses the exact same Kleene three-valued policy rules and outcome-invariance
        engine as ``evaluate(..., stage="final")`` without duplicating C-01..C-05.
        - Never treats declared facts or unextracted attachments as verified physical evidence.
        - Never computes an approved deductible/payable amount.
        """
        if not isinstance(policy_package, PolicyPackage):
            raise TypeError("policy_package must be a PolicyPackage instance.")
        if not isinstance(fraud_l1, ClaimFraudAssessment):
            raise TypeError("fraud_l1 must be a ClaimFraudAssessment instance.")
        if not isinstance(manifest_result, ManifestAssessment):
            raise TypeError("manifest_result must be a ManifestAssessment instance.")
        if manifest_result.claim_id != basic_facts.claim_id:
            raise ValueError(
                f"claim_id mismatch: manifest_result={manifest_result.claim_id!r}, "
                f"basic_facts={basic_facts.claim_id!r}."
            )
        if fraud_l1.claim_id != basic_facts.claim_id:
            raise ValueError(
                f"claim_id mismatch: fraud_l1={fraud_l1.claim_id!r}, "
                f"basic_facts={basic_facts.claim_id!r}."
            )
        if evidence_store is not None and evidence_store.claim_id != basic_facts.claim_id:
            raise ValueError(
                f"claim_id mismatch: evidence_store={evidence_store.claim_id!r}, "
                f"basic_facts={basic_facts.claim_id!r}."
            )

        if policy_package.resolution_status != "resolved":
            assessment = self._build_unresolved_policy_assessment(
                stage="preliminary",
                fact_basis="declared",
                policy_package=policy_package,
            )
            if evidence_store is not None:
                validate_assessment_provenance(
                    assessment, policy_package=policy_package, evidence_store=evidence_store
                )
            return assessment

        policy_ev_ids = _ordered_unique(
            [
                eid
                for eid in (
                    basic_facts.policy_id.evidence_id,
                    basic_facts.incident_date.evidence_id,
                )
                if eid is not None
            ]
        )
        causation_eids = _ordered_unique(
            [
                eid
                for eid in (
                    basic_facts.declared_incident_category.evidence_id,
                    basic_facts.declared_mechanical_failure.evidence_id,
                    basic_facts.declared_collision_involvement.evidence_id,
                )
                if eid is not None
            ]
        )

        # Preliminary causation predicates strictly respect epistemic status:
        # uncertain or model-inferred-only facts remain UNKNOWN rather than FALSE/TRUE.
        mech_fact = basic_facts.declared_mechanical_failure
        if mech_fact.status == "established" and mech_fact.value is True:
            is_mechanical_failure = TriBool.TRUE
        elif mech_fact.status == "established" and mech_fact.value is False:
            is_mechanical_failure = TriBool.FALSE
        else:
            is_mechanical_failure = TriBool.UNKNOWN

        coll_fact = basic_facts.declared_collision_involvement
        if coll_fact.status == "established" and coll_fact.value is False:
            no_insured_collision = TriBool.TRUE
        elif coll_fact.status == "established" and coll_fact.value is True:
            no_insured_collision = TriBool.FALSE
        else:
            no_insured_collision = TriBool.UNKNOWN

        is_collision_event = tri_not(no_insured_collision)

        # Project ManifestAssessment requirements into EvaluatedRequirement without
        # ever claiming an unextracted attachment is 'satisfied' or 'unusable'.
        projected_reqs = tuple(
            EvaluatedRequirement(
                requirement_id=mr.requirement_id,
                evidence_kind=mr.evidence_kind,
                status=mr.status,
                triggered=mr.triggered,
                blocking_for=mr.blocking_for,
                blocks_decision=mr.blocks_preliminary_path,
                supporting_evidence_ids=mr.present_evidence_ids,
                clause_ids=mr.clause_ids,
                reason=mr.reason,
            )
            for mr in manifest_result.requirements
        )

        # Prior to full S4 extraction & cross-modal validation, damage consistency is ALWAYS UNKNOWN.
        prelim_damage_unknown = BlockingUnknown(
            predicate_name="reported_damage_consistent",
            reason=(
                "Preliminary stage has not yet executed multimodal extraction or cross-modal "
                "consistency validation; reported damage consistency under Clause C-01 remains UNKNOWN."
            ),
            blocking_for=("coverage",),
            clause_ids=tuple(cid for cid in ("C-01", "C-03") if cid in policy_package.clauses),
            related_evidence_ids=causation_eids,
            resolvable_by=("full_evidence_analysis",),
        )
        extra_lims: list[str] = [
            "Preliminary coverage assessment is based on declared facts prior to full multimodal evidence analysis.",
            *manifest_result.limitations,
        ]
        if fraud_l1.risk != "low":
            extra_lims.append(
                f"Fraud L1 basic screening returned risk={fraud_l1.risk!r}; full analysis required."
            )

        assessment = self._evaluate_resolved_rules(
            stage="preliminary",
            fact_basis="declared",
            policy_package=policy_package,
            policy_ev_ids=policy_ev_ids,
            causation_eids=causation_eids,
            damage_eids=(),
            is_mechanical_failure=is_mechanical_failure,
            no_insured_collision=no_insured_collision,
            is_collision_event=is_collision_event,
            reported_damage_consistent=TriBool.UNKNOWN,
            has_material_contradiction=False,
            damage_reason_codes=["preliminary_evidence_not_yet_analyzed"],
            damage_unknowns=[prelim_damage_unknown],
            evaluated_requirements=projected_reqs,
            extra_limitations=tuple(extra_lims),
            evidence_store=None,
            analysis=None,
        )
        if evidence_store is not None:
            validate_assessment_provenance(
                assessment, policy_package=policy_package, evidence_store=evidence_store
            )
        return assessment

    @staticmethod
    def _build_unresolved_policy_assessment(
        *,
        stage: CoverageStage,
        fact_basis: FactBasis,
        policy_package: PolicyPackage,
    ) -> CoverageAssessment:
        reason_code = (
            "policy_not_found"
            if policy_package.resolution_status == "not_found"
            else "policy_ambiguous_version"
        )
        pred_val = (
            TriBool.FALSE
            if policy_package.resolution_status == "not_found"
            else TriBool.UNKNOWN
        )
        note_text = (
            " ".join(policy_package.resolution_notes)
            if policy_package.resolution_notes
            else f"Policy resolution status is {policy_package.resolution_status!r}."
        )
        return CoverageAssessment(
            stage=stage,
            decision="undetermined",
            determinacy="indeterminate",
            policy_id=policy_package.policy_id,
            policy_source_revision=policy_package.source_revision_id,
            policy_catalogue_revision=policy_package.catalogue_revision,
            policy_resolution_status=policy_package.resolution_status,
            policy_validity_status=policy_package.validity_status,
            fact_basis=fact_basis,
            applicable_clause_ids=(),
            supporting_evidence_ids=(),
            rule_trace=(
                RuleEvaluationTrace(
                    rule_id="policy:resolution",
                    rule_type="policy_validity",
                    predicates={"policy_resolved": pred_val},
                    result=pred_val,
                    status="not_satisfied" if pred_val is TriBool.FALSE else "unknown",
                    explanation=note_text,
                ),
            ),
            blocking_unknowns=(
                BlockingUnknown(
                    predicate_name="policy_resolved",
                    reason=note_text,
                    blocking_for=("coverage", "payable_amount"),
                    resolvable_by=("policy_verification", "human_review"),
                ),
            ),
            evaluated_requirements=(),
            deductible=None,
            limitations=policy_package.resolution_notes,
            reason_codes=(reason_code,),
            explanation=f"Coverage is undetermined: {note_text}",
        )

    def _evaluate_resolved_rules(
        self,
        *,
        stage: CoverageStage,
        fact_basis: FactBasis,
        policy_package: PolicyPackage,
        policy_ev_ids: tuple[str, ...],
        causation_eids: tuple[str, ...],
        damage_eids: tuple[str, ...],
        is_mechanical_failure: TriBool,
        no_insured_collision: TriBool,
        is_collision_event: TriBool,
        reported_damage_consistent: TriBool,
        has_material_contradiction: bool,
        damage_reason_codes: list[str],
        damage_unknowns: list[BlockingUnknown],
        evaluated_requirements: tuple[EvaluatedRequirement, ...],
        extra_limitations: tuple[str, ...],
        evidence_store: EvidenceStore | None,
        analysis: ConsistencyAnalysisResult | None,
    ) -> CoverageAssessment:
        """Single shared deterministic Kleene rule evaluator for both preliminary and final stages."""
        rule_traces: list[RuleEvaluationTrace] = []
        blocking_unknowns: list[BlockingUnknown] = []
        limitations: list[str] = [*policy_package.resolution_notes, *extra_limitations]
        reason_codes: list[str] = []
        applicable_clauses: list[str] = []
        supporting_eids: list[str] = []

        if policy_package.validity_status == "in_force":
            policy_in_force = TriBool.TRUE
            validity_status_label: RuleEvaluationStatus = "satisfied"
            validity_expl = (
                f"Policy {policy_package.policy_id} is in force on "
                f"{policy_package.incident_date.isoformat()}."
            )
        elif policy_package.validity_status == "not_in_force":
            policy_in_force = TriBool.FALSE
            validity_status_label = "not_satisfied"
            validity_expl = (
                f"Policy {policy_package.policy_id} is not in force on "
                f"{policy_package.incident_date.isoformat()}."
            )
            reason_codes.append("policy_not_in_force")
        else:
            policy_in_force = TriBool.UNKNOWN
            validity_status_label = "unknown"
            validity_expl = (
                f"Policy {policy_package.policy_id} validity on "
                f"{policy_package.incident_date.isoformat()} is unknown due to missing effective dates."
            )
            reason_codes.append("policy_validity_unknown")

        rule_traces.append(
            RuleEvaluationTrace(
                rule_id="policy:validity",
                rule_type="policy_validity",
                clause_ids=(),
                clause_source_refs=(),
                predicates={"policy_in_force": policy_in_force},
                result=policy_in_force,
                status=validity_status_label,
                supporting_evidence_ids=policy_ev_ids,
                explanation=validity_expl,
            )
        )
        supporting_eids.extend(policy_ev_ids)
        supporting_eids.extend(causation_eids)

        for req in evaluated_requirements:
            if req.triggered:
                supporting_eids.extend(req.supporting_evidence_ids)
                if req.blocks_decision:
                    applicable_clauses.extend(req.clause_ids)

        if is_collision_event is TriBool.TRUE or is_collision_event is TriBool.UNKNOWN:
            supporting_eids.extend(damage_eids)

        # Evaluate grounded coverage parts (C-01 collision_damage) and exclusions (C-02).
        has_grounded_collision = any(
            part.coverage_id == "collision_damage" for part in policy_package.coverage_parts
        )
        c02_overridden_by_endorsement = False

        for part in policy_package.coverage_parts:
            if part.coverage_id == "collision_damage":
                grant_result = tri_and(
                    policy_in_force, is_collision_event, reported_damage_consistent
                )
                grant_status: RuleEvaluationStatus = (
                    "satisfied"
                    if grant_result is TriBool.TRUE
                    else "not_satisfied"
                    if grant_result is TriBool.FALSE
                    else "unknown"
                )
                part_eids = _ordered_unique([*policy_ev_ids, *causation_eids, *damage_eids])
                applicable_clauses.extend(part.clause_ids)
                rule_traces.append(
                    RuleEvaluationTrace(
                        rule_id=f"grant:{part.coverage_id}",
                        rule_type="coverage_grant",
                        clause_ids=part.clause_ids,
                        clause_source_refs=_clause_refs(policy_package, part.clause_ids),
                        predicates={
                            "policy_in_force": policy_in_force,
                            "is_collision_event": is_collision_event,
                            "reported_damage_consistent": reported_damage_consistent,
                        },
                        result=grant_result,
                        status=grant_status,
                        supporting_evidence_ids=part_eids,
                        explanation=(
                            f"Clause C-01 collision_damage grant evaluated to {grant_result.value} "
                            f"(policy_in_force={policy_in_force.value}, "
                            f"is_collision_event={is_collision_event.value}, "
                            f"reported_damage_consistent={reported_damage_consistent.value})."
                        ),
                    )
                )

        for excl in policy_package.exclusions:
            excl_applies_to_declared_coverage = any(
                cov.canonical_name in excl.applies_to_coverages
                for cov in policy_package.declared_coverages
            )
            excl_trigger = tri_and(is_mechanical_failure, no_insured_collision)

            overriding_endorsements = [
                end
                for end in policy_package.endorsements
                if end.effect == "override_exclusion"
                and excl.exclusion_id in end.overrides_exclusion_ids
            ]
            if overriding_endorsements and excl_applies_to_declared_coverage:
                c02_overridden_by_endorsement = True
                for end in overriding_endorsements:
                    applicable_clauses.extend(end.clause_ids)
                    rule_traces.append(
                        RuleEvaluationTrace(
                            rule_id=f"endorsement:{end.endorsement_id}",
                            rule_type="endorsement",
                            clause_ids=end.clause_ids,
                            clause_source_refs=_clause_refs(policy_package, end.clause_ids),
                            predicates={"endorsement_overrides_exclusion": TriBool.TRUE},
                            result=TriBool.TRUE,
                            status="triggered",
                            supporting_evidence_ids=policy_ev_ids,
                            explanation=(
                                f"Endorsement {end.endorsement_id} explicitly overrides exclusion "
                                f"{excl.exclusion_id}."
                            ),
                        )
                    )

            if not excl_applies_to_declared_coverage:
                # Preserve exact C-02 scope: do NOT extend C-02 to unrelated coverages.
                rule_traces.append(
                    RuleEvaluationTrace(
                        rule_id=f"excl:{excl.exclusion_id}",
                        rule_type="exclusion",
                        clause_ids=excl.clause_ids,
                        clause_source_refs=_clause_refs(policy_package, excl.clause_ids),
                        predicates={
                            "is_mechanical_failure": is_mechanical_failure,
                            "no_insured_collision": no_insured_collision,
                            "target_coverage_declared": TriBool.FALSE,
                        },
                        result=TriBool.FALSE,
                        status="not_triggered",
                        supporting_evidence_ids=causation_eids,
                        explanation=(
                            f"Clause {', '.join(excl.clause_ids)} applies strictly to "
                            f"{list(excl.applies_to_coverages)}, which is not declared on policy "
                            f"{policy_package.policy_id}; factual trigger would be {excl_trigger.value}, "
                            "but this exclusion is not extended beyond its contractual scope."
                        ),
                    )
                )
                if excl_trigger is TriBool.TRUE:
                    reason_codes.append("c02_scope_limited_to_collision_damage")
                    limitations.append(
                        f"Clause C-02 excludes mechanical failure without an insured collision from "
                        f"collision_damage coverage only; policy {policy_package.policy_id} does "
                        f"not declare collision_damage."
                    )
            else:
                if excl_trigger is TriBool.TRUE or is_mechanical_failure is TriBool.TRUE:
                    applicable_clauses.extend(excl.clause_ids)
                effective_excl = TriBool.FALSE if c02_overridden_by_endorsement else excl_trigger
                excl_status: RuleEvaluationStatus = (
                    "triggered"
                    if effective_excl is TriBool.TRUE
                    else "not_triggered"
                    if effective_excl is TriBool.FALSE
                    else "unknown"
                )
                rule_traces.append(
                    RuleEvaluationTrace(
                        rule_id=f"excl:{excl.exclusion_id}",
                        rule_type="exclusion",
                        clause_ids=excl.clause_ids,
                        clause_source_refs=_clause_refs(policy_package, excl.clause_ids),
                        predicates={
                            "is_mechanical_failure": is_mechanical_failure,
                            "no_insured_collision": no_insured_collision,
                        },
                        result=effective_excl,
                        status=excl_status,
                        supporting_evidence_ids=causation_eids,
                        explanation=(
                            f"Clause C-02 exclusion evaluated to {effective_excl.value} for "
                            f"collision_damage (is_mechanical_failure={is_mechanical_failure.value}, "
                            f"no_insured_collision={no_insured_collision.value}"
                            + (
                                ", overridden by explicit endorsement)."
                                if c02_overridden_by_endorsement
                                else ")."
                            )
                        ),
                    )
                )

        # Evaluate declared coverages that lack grounded contractual clauses honestly.
        ungrounded_coverages = [
            cov for cov in policy_package.declared_coverages if not cov.has_grounded_contractual_rule
        ]
        for cov in ungrounded_coverages:
            if policy_in_force is TriBool.FALSE:
                cov_result = TriBool.FALSE
                cov_status: RuleEvaluationStatus = "not_satisfied"
                cov_expl = (
                    f"Declared coverage '{cov.canonical_name}' cannot apply because policy "
                    f"{policy_package.policy_id} is not in force on "
                    f"{policy_package.incident_date.isoformat()}."
                )
            else:
                cov_result = TriBool.UNKNOWN
                cov_status = "unsupported"
                cov_expl = cov.rule_gap_note or (
                    f"Declared coverage '{cov.canonical_name}' has no grounded contractual rule."
                )
                limitations.append(cov_expl)

            rule_traces.append(
                RuleEvaluationTrace(
                    rule_id=f"ungrounded_coverage:{cov.canonical_name}",
                    rule_type="ungrounded_coverage",
                    clause_ids=(),
                    clause_source_refs=(),
                    predicates={
                        "policy_in_force": policy_in_force,
                        f"ungrounded_coverage:{cov.canonical_name}": cov_result,
                    },
                    result=cov_result,
                    status=cov_status,
                    supporting_evidence_ids=policy_ev_ids,
                    explanation=cov_expl,
                )
            )

        # Outcome-invariance test across all independent predicates.
        predicates: dict[str, TriBool] = {"policy_in_force": policy_in_force}
        if has_grounded_collision:
            predicates["is_collision_event"] = is_collision_event
            predicates["is_mechanical_failure"] = is_mechanical_failure
            predicates["reported_damage_consistent"] = reported_damage_consistent

        for cov in ungrounded_coverages:
            predicates[f"ungrounded_coverage:{cov.canonical_name}"] = (
                TriBool.FALSE if policy_in_force is TriBool.FALSE else TriBool.UNKNOWN
            )

        def _evaluate_concrete(assignment: dict[str, bool]) -> str:
            if not assignment["policy_in_force"]:
                return "not_covered"

            any_covered = False
            if has_grounded_collision:
                c01_grant = (
                    assignment["policy_in_force"]
                    and assignment["is_collision_event"]
                    and assignment["reported_damage_consistent"]
                )
                c02_excl = (
                    (not c02_overridden_by_endorsement)
                    and assignment["is_mechanical_failure"]
                    and (not assignment["is_collision_event"])
                )
                if c01_grant and not c02_excl:
                    any_covered = True

            for cov in ungrounded_coverages:
                if assignment[f"ungrounded_coverage:{cov.canonical_name}"]:
                    any_covered = True

            return "covered" if any_covered else "not_covered"

        invariance = check_outcome_invariance(predicates, _evaluate_concrete)

        decision: CoverageDecision
        determinacy: DeterminacyStatus
        if invariance.is_invariant and invariance.invariant_outcome in ("covered", "not_covered"):
            decision = invariance.invariant_outcome  # type: ignore[assignment]
            determinacy = "determinate"
        else:
            decision = "undetermined"
            determinacy = "indeterminate"

        # Populate outcome-sensitive BlockingUnknowns & reason codes.
        if decision == "undetermined":
            sensitive = set(invariance.sensitive_predicates)
            if "policy_in_force" in sensitive:
                blocking_unknowns.append(
                    BlockingUnknown(
                        predicate_name="policy_in_force",
                        reason=(
                            f"Policy {policy_package.policy_id} effective dates are missing; "
                            "policy validity on the incident date is unknown."
                        ),
                        blocking_for=("coverage",),
                        clause_ids=(
                            ("C-01",)
                            if has_grounded_collision and "C-01" in policy_package.clauses
                            else ()
                        ),
                        related_evidence_ids=policy_ev_ids,
                        resolvable_by=("policy_effective_dates", "human_review"),
                    )
                )
            if "is_collision_event" in sensitive:
                reason_codes.append("causation_unknown")
                blocking_unknowns.append(
                    BlockingUnknown(
                        predicate_name="is_collision_event",
                        reason=(
                            "Whether the mechanical failure occurred with or without an insured "
                            "collision is not established; neither Clause C-01 coverage nor "
                            "Clause C-02 exclusion can be determined."
                        ),
                        blocking_for=("coverage",),
                        clause_ids=tuple(
                            cid for cid in ("C-01", "C-02") if cid in policy_package.clauses
                        ),
                        related_evidence_ids=causation_eids,
                        resolvable_by=("causation_investigation", "human_review"),
                    )
                )
            if "reported_damage_consistent" in sensitive:
                reason_codes.extend(damage_reason_codes)
                blocking_unknowns.extend(damage_unknowns)
                if has_material_contradiction and "C-04" in policy_package.clauses:
                    applicable_clauses.append("C-04")
                elif "C-03" in policy_package.clauses:
                    applicable_clauses.append("C-03")
            for cov in ungrounded_coverages:
                key = f"ungrounded_coverage:{cov.canonical_name}"
                if key in sensitive:
                    reason_codes.append("unsupported_declared_coverage_rule")
                    blocking_unknowns.append(
                        BlockingUnknown(
                            predicate_name=key,
                            reason=(
                                cov.rule_gap_note
                                or f"No contractual rule exists for declared coverage '{cov.canonical_name}'."
                            ),
                            blocking_for=("coverage",),
                            clause_ids=(),
                            related_evidence_ids=policy_ev_ids,
                            resolvable_by=("policy_contract_clarification", "human_review"),
                        )
                    )
            if not has_grounded_collision and ungrounded_coverages:
                reason_codes.append("collision_damage_not_declared")
        elif decision == "covered":
            reason_codes.append("collision_damage_covered")
        else:
            if policy_in_force is TriBool.FALSE:
                reason_codes.append("outside_policy_effective_dates")
            elif (
                has_grounded_collision
                and is_mechanical_failure is TriBool.TRUE
                and no_insured_collision is TriBool.TRUE
                and not c02_overridden_by_endorsement
            ):
                reason_codes.append("excluded_mechanical_failure_without_collision")
            else:
                reason_codes.append("no_applicable_coverage_grant")

        # C-05 Deductible computation (ONLY when stage == "final" and decision == "covered").
        deductible_comp: DeductibleComputation | None = None
        if (
            stage == "final"
            and decision == "covered"
            and evidence_store is not None
            and analysis is not None
        ):
            deductible_comp, ded_trace, ded_codes, ded_lims = _compute_deductible(
                policy_package=policy_package,
                evidence_store=evidence_store,
                analysis=analysis,
            )
            if ded_trace is not None:
                rule_traces.append(ded_trace)
            if deductible_comp is not None:
                applicable_clauses.extend(deductible_comp.clause_ids)
                supporting_eids.extend(deductible_comp.supporting_evidence_ids)
            reason_codes.extend(ded_codes)
            limitations.extend(ded_lims)

        explanation = self._build_explanation(
            decision=decision,
            policy_package=policy_package,
            deductible=deductible_comp,
            blocking_unknowns=blocking_unknowns,
            reason_codes=_ordered_unique(reason_codes),
        )

        return CoverageAssessment(
            stage=stage,
            decision=decision,
            determinacy=determinacy,
            policy_id=policy_package.policy_id,
            policy_source_revision=policy_package.source_revision_id,
            policy_catalogue_revision=policy_package.catalogue_revision,
            policy_resolution_status=policy_package.resolution_status,
            policy_validity_status=policy_package.validity_status,
            fact_basis=fact_basis,
            applicable_clause_ids=_ordered_unique(applicable_clauses),
            supporting_evidence_ids=_ordered_unique(supporting_eids),
            rule_trace=tuple(rule_traces),
            blocking_unknowns=tuple(blocking_unknowns),
            evaluated_requirements=evaluated_requirements,
            deductible=deductible_comp,
            limitations=_ordered_unique(limitations),
            reason_codes=_ordered_unique(reason_codes),
            explanation=explanation,
        )

    @staticmethod
    def _build_explanation(
        *,
        decision: CoverageDecision,
        policy_package: PolicyPackage,
        deductible: DeductibleComputation | None,
        blocking_unknowns: Sequence[BlockingUnknown],
        reason_codes: tuple[str, ...],
    ) -> str:
        if decision == "covered":
            base = (
                f"Coverage determined as 'covered' under policy {policy_package.policy_id} "
                f"(Clause C-01 collision_damage conditions satisfied and no exclusion triggered)."
            )
            if deductible is not None:
                return f"{base} Clause C-05 deductible calculation: {deductible.formula}."
            return (
                f"{base} Eligible repair amount is not yet established; Clause C-05 deductible "
                "computation is deferred."
            )

        if decision == "not_covered":
            if "outside_policy_effective_dates" in reason_codes:
                return (
                    f"Coverage determined as 'not_covered': incident date "
                    f"{policy_package.incident_date.isoformat()} falls outside the effective "
                    f"dates of policy {policy_package.policy_id}."
                )
            if "excluded_mechanical_failure_without_collision" in reason_codes:
                return (
                    f"Coverage determined as 'not_covered' under policy {policy_package.policy_id}: "
                    "mechanical failure without an insured collision is excluded from "
                    "collision_damage coverage (Clause C-02)."
                )
            return (
                f"Coverage determined as 'not_covered' under policy {policy_package.policy_id}: "
                "no applicable coverage grant is satisfied."
            )

        reasons = "; ".join(u.reason for u in blocking_unknowns) if blocking_unknowns else (
            "Outcome-sensitive predicates remain unresolved."
        )
        return (
            f"Coverage is 'undetermined' under policy {policy_package.policy_id}: {reasons}"
        )
