"""Contrôles structurels déterministes et diff bijectif pour ReflectionAgent et EvidenceValidator."""

from collections import Counter
from typing import Any

from vericlaim.analysis.validator import AgentOutputValidationError
from vericlaim.schemas.agent_contracts import (
    CorrectionOperation,
    CorrectionTargetType,
    EditableFieldName,
    GeneratorOutput,
    ReflectionCorrection,
    ReflectionCritique,
    ReflectionOutput,
)
from vericlaim.schemas.analysis import ConsistencyFinding
from vericlaim.schemas.evidence import EvidenceStore

DiffKey = tuple[
    CorrectionTargetType,
    CorrectionOperation,
    str | None,
    EditableFieldName | None,
]


def _ordered_duplicates(items: list[str]) -> list[str]:
    counts = Counter(items)
    seen: set[str] = set()
    duplicates: list[str] = []
    for item in items:
        if counts[item] > 1 and item not in seen:
            duplicates.append(item)
            seen.add(item)
    return duplicates


def _ordered_unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def inspect_structural_defects(
    output: GeneratorOutput,
    store: EvidenceStore,
) -> list[ReflectionCritique]:
    """Détecte les défauts structurels non réparables de manière sûre sur un GeneratorOutput.

    N'altère jamais ``output`` ni ``store`` et ne cite jamais d'``evidence_id`` inexistant
    dans ``ReflectionCritique.evidence_ids``.
    """
    valid_ids = {ev.evidence_id for ev in store.evidences}
    defects: list[ReflectionCritique] = []

    def _add(
        *,
        category: Any,
        message: str,
        why_incorrect: str,
        affected_target_type: CorrectionTargetType | None = None,
        affected_target_key: str | None = None,
        evidence_ids: list[str] | None = None,
    ) -> None:
        safe_eids = _ordered_unique([eid for eid in (evidence_ids or []) if eid in valid_ids])
        defects.append(
            ReflectionCritique(
                critique_id=f"cr-{len(defects) + 1}",
                category=category,
                severity="error",
                message=message,
                affected_target_type=affected_target_type,
                affected_target_key=affected_target_key,
                why_incorrect=why_incorrect,
                evidence_ids=safe_eids,
            )
        )

    # 1. Cohérence d'identité du sinistre
    if output.claim_id != store.claim_id:
        _add(
            category="inconsistent_assessment",
            message=(
                f"Incohérence de claim_id : GeneratorOutput={output.claim_id!r} "
                f"vs EvidenceStore={store.claim_id!r}."
            ),
            why_incorrect="La sortie ne porte pas sur le sinistre de l'EvidenceStore courant.",
        )

    # 2. Doublons d'evidence_id dans relevance_assessments
    for dup_eid in _ordered_duplicates([r.evidence_id for r in output.relevance_assessments]):
        _add(
            category="inconsistent_assessment",
            message=f"Doublon d'evidence_id dans relevance_assessments : {dup_eid}.",
            why_incorrect="Chaque preuve de l'EvidenceStore doit posséder au plus une évaluation de pertinence.",
            affected_target_type="relevance_assessment",
            affected_target_key=dup_eid,
            evidence_ids=[dup_eid],
        )

    # 3. Identifiants inexistants dans relevance_assessments
    unknown_rel = _ordered_unique(
        [r.evidence_id for r in output.relevance_assessments if r.evidence_id not in valid_ids]
    )
    for bad_eid in unknown_rel:
        _add(
            category="invalid_citation",
            message=f"Identifiant de preuve inexistant dans relevance_assessments : {bad_eid}.",
            why_incorrect="Cet evidence_id est absent de l'EvidenceStore fourni.",
            affected_target_type="relevance_assessment",
            affected_target_key=bad_eid,
            evidence_ids=[],
        )

    # 4. Doublons de check dans consistency_findings
    for dup_check in _ordered_duplicates([f.check for f in output.consistency_findings]):
        _add(
            category="inconsistent_assessment",
            message=f"Doublon de contrôle dans consistency_findings : {dup_check}.",
            why_incorrect="Chaque contrôle de cohérence doit apparaître au plus une fois.",
            affected_target_type="consistency_finding",
            affected_target_key=dup_check,
        )

    # 5. Défauts par finding : doublons internes, chevauchement, citations inexistantes, constats sans preuve
    for finding in output.consistency_findings:
        dup_ev_ids = _ordered_duplicates(finding.evidence_ids)
        if dup_ev_ids:
            _add(
                category="inconsistent_assessment",
                message=(
                    f"Doublon(s) dans {finding.check}.evidence_ids : {', '.join(dup_ev_ids)}."
                ),
                why_incorrect="Un même evidence_id ne peut pas être répété dans evidence_ids.",
                affected_target_type="consistency_finding",
                affected_target_key=finding.check,
                evidence_ids=dup_ev_ids,
            )

        dup_excl_ids = _ordered_duplicates(finding.excluded_evidence_ids)
        if dup_excl_ids:
            _add(
                category="inconsistent_assessment",
                message=(
                    f"Doublon(s) dans {finding.check}.excluded_evidence_ids : "
                    f"{', '.join(dup_excl_ids)}."
                ),
                why_incorrect="Un même evidence_id ne peut pas être répété dans excluded_evidence_ids.",
                affected_target_type="consistency_finding",
                affected_target_key=finding.check,
                evidence_ids=dup_excl_ids,
            )

        overlap = sorted(set(finding.evidence_ids) & set(finding.excluded_evidence_ids))
        if overlap:
            _add(
                category="logical_contradiction",
                message=(
                    f"Chevauchement entre evidence_ids et excluded_evidence_ids dans "
                    f"{finding.check} : {', '.join(overlap)}."
                ),
                why_incorrect="Une preuve ne peut pas être simultanément citée et exclue dans un même contrôle.",
                affected_target_type="consistency_finding",
                affected_target_key=finding.check,
                evidence_ids=overlap,
            )

        unknown_in_finding = _ordered_unique(
            [
                eid
                for eid in (*finding.evidence_ids, *finding.excluded_evidence_ids)
                if eid not in valid_ids
            ]
        )
        if unknown_in_finding:
            _add(
                category="invalid_citation",
                message=(
                    f"Identifiant(s) de preuve inexistant(s) dans {finding.check} : "
                    f"{', '.join(unknown_in_finding)}."
                ),
                why_incorrect="Les citations doivent référencer uniquement des evidence_id présents dans l'EvidenceStore.",
                affected_target_type="consistency_finding",
                affected_target_key=finding.check,
                evidence_ids=[],
            )

        if finding.outcome == "inconsistent" and not finding.evidence_ids:
            _add(
                category="unsupported_claim",
                message=f"Contradiction sans preuve citée dans {finding.check}.",
                why_incorrect="Un constat 'inconsistent' doit obligatoirement citer au moins un evidence_id existant.",
                affected_target_type="consistency_finding",
                affected_target_key=finding.check,
            )

        if (
            finding.outcome == "consistent"
            and finding.check != "evidence_sufficiency"
            and not finding.evidence_ids
        ):
            _add(
                category="unsupported_claim",
                message=f"Constat 'consistent' sans preuve justificative dans {finding.check}.",
                why_incorrect="Un contrôle marqué 'consistent' doit citer ses preuves justificatives.",
                affected_target_type="consistency_finding",
                affected_target_key=finding.check,
            )

    return defects


def validate_clean_candidate_structure(
    output: GeneratorOutput,
    store: EvidenceStore,
) -> None:
    """Valide qu'un GeneratorOutput candidat est structurellement propre avant validation finale."""
    defects = inspect_structural_defects(output, store)
    if defects:
        error_code = (
            "citation_invalid"
            if any(d.category == "invalid_citation" for d in defects)
            else "extraction_failed"
        )
        summary = "; ".join(d.message for d in defects)
        raise AgentOutputValidationError(
            error_code,
            f"Défaut(s) structurel(s) dans GeneratorOutput : {summary}",
            source_ref=store.claim_id,
        )

    if any(not isinstance(item, str) or not item.strip() for item in output.limitations):
        raise AgentOutputValidationError(
            "extraction_failed",
            "GeneratorOutput.limitations ne doit pas contenir de chaîne vide ou blanche.",
            source_ref=store.claim_id,
        )
    if len(output.limitations) != len(set(output.limitations)):
        raise AgentOutputValidationError(
            "extraction_failed",
            "GeneratorOutput.limitations ne doit pas contenir de doublons.",
            source_ref=store.claim_id,
        )


def _assert_diff_preconditions(
    original: GeneratorOutput,
    corrected: GeneratorOutput,
) -> None:
    claim_id = original.claim_id
    for label, candidate in (("original", original), ("corrected_output", corrected)):
        dup_rel = _ordered_duplicates([r.evidence_id for r in candidate.relevance_assessments])
        if dup_rel:
            raise AgentOutputValidationError(
                "extraction_failed",
                f"Doublon d'evidence_id dans {label}.relevance_assessments : {dup_rel}",
                source_ref=claim_id,
            )
        dup_chk = _ordered_duplicates([f.check for f in candidate.consistency_findings])
        if dup_chk:
            raise AgentOutputValidationError(
                "extraction_failed",
                f"Doublon de check dans {label}.consistency_findings : {dup_chk}",
                source_ref=claim_id,
            )
        for f in candidate.consistency_findings:
            if len(f.evidence_ids) != len(set(f.evidence_ids)):
                raise AgentOutputValidationError(
                    "extraction_failed",
                    f"Doublon dans {label}.consistency_findings[{f.check}].evidence_ids : {f.evidence_ids}",
                    source_ref=claim_id,
                )
            if len(f.excluded_evidence_ids) != len(set(f.excluded_evidence_ids)):
                raise AgentOutputValidationError(
                    "extraction_failed",
                    f"Doublon dans {label}.consistency_findings[{f.check}].excluded_evidence_ids : "
                    f"{f.excluded_evidence_ids}",
                    source_ref=claim_id,
                )

    if any(not isinstance(s, str) or not s.strip() for s in corrected.limitations):
        raise AgentOutputValidationError(
            "extraction_failed",
            "corrected_output.limitations ne doit pas contenir de chaîne vide.",
            source_ref=claim_id,
        )
    if len(corrected.limitations) != len(set(corrected.limitations)):
        raise AgentOutputValidationError(
            "extraction_failed",
            "corrected_output.limitations ne doit pas contenir de doublons.",
            source_ref=claim_id,
        )


def compute_generator_output_diffs(
    original: GeneratorOutput,
    corrected: GeneratorOutput,
) -> dict[DiffKey, tuple[Any, Any]]:
    """Calcule le diff canonique sur les 13 combinaisons autorisées sans jamais dédupliquer silencieusement.

    - ``relevance_assessments`` et ``consistency_findings`` sont normalisés par clé métier
      (``evidence_id`` et ``check``) après vérification stricte d'unicité : un simple
      réordonnancement des collections ne génère aucun diff.
    - ``evidence_ids``, ``excluded_evidence_ids`` et ``limitations`` sont comparés via
      ``sorted(lst)`` sans ``set()`` ni ``dict.fromkeys()`` ni ``.strip()`` afin de
      préserver la multiplicité et les chaînes vides éventuelles.
    """
    _assert_diff_preconditions(original, corrected)

    diffs: dict[DiffKey, tuple[Any, Any]] = {}

    # 1. incident_category
    if original.incident_category != corrected.incident_category:
        diffs[("incident_category", "update", None, None)] = (
            original.incident_category,
            corrected.incident_category,
        )

    # 2. relevance_assessments (normalisés par evidence_id)
    orig_rel = {r.evidence_id: r for r in original.relevance_assessments}
    corr_rel = {r.evidence_id: r for r in corrected.relevance_assessments}

    for eid in sorted(set(orig_rel) | set(corr_rel)):
        in_orig = eid in orig_rel
        in_corr = eid in corr_rel
        if not in_orig and in_corr:
            diffs[("relevance_assessment", "add", eid, None)] = (None, corr_rel[eid])
        elif in_orig and not in_corr:
            diffs[("relevance_assessment", "remove", eid, None)] = (orig_rel[eid], None)
        else:
            r0, r1 = orig_rel[eid], corr_rel[eid]
            if r0.status != r1.status:
                diffs[("relevance_assessment", "update", eid, "status")] = (r0.status, r1.status)
            if r0.reason != r1.reason:
                diffs[("relevance_assessment", "update", eid, "reason")] = (r0.reason, r1.reason)
            if r0.evidence_domain != r1.evidence_domain:
                diffs[("relevance_assessment", "update", eid, "evidence_domain")] = (
                    r0.evidence_domain,
                    r1.evidence_domain,
                )

    # 3. consistency_findings (normalisés par check)
    orig_find = {f.check: f for f in original.consistency_findings}
    corr_find = {f.check: f for f in corrected.consistency_findings}

    for chk in sorted(set(orig_find) | set(corr_find)):
        in_orig = chk in orig_find
        in_corr = chk in corr_find
        if not in_orig and in_corr:
            diffs[("consistency_finding", "add", chk, None)] = (None, corr_find[chk])
        elif in_orig and not in_corr:
            diffs[("consistency_finding", "remove", chk, None)] = (orig_find[chk], None)
        else:
            f0, f1 = orig_find[chk], corr_find[chk]
            if f0.outcome != f1.outcome:
                diffs[("consistency_finding", "update", chk, "outcome")] = (f0.outcome, f1.outcome)
            if f0.message != f1.message:
                diffs[("consistency_finding", "update", chk, "message")] = (f0.message, f1.message)
            if sorted(f0.evidence_ids) != sorted(f1.evidence_ids):
                diffs[("consistency_finding", "update", chk, "evidence_ids")] = (
                    list(f0.evidence_ids),
                    list(f1.evidence_ids),
                )
            if sorted(f0.excluded_evidence_ids) != sorted(f1.excluded_evidence_ids):
                diffs[("consistency_finding", "update", chk, "excluded_evidence_ids")] = (
                    list(f0.excluded_evidence_ids),
                    list(f1.excluded_evidence_ids),
                )

    # 4. limitations (tri sans déduplication ni strip)
    if sorted(original.limitations) != sorted(corrected.limitations):
        diffs[("limitations", "update", None, None)] = (
            list(original.limitations),
            list(corrected.limitations),
        )

    return diffs


def _values_match_for_key(key: DiffKey, declared: Any, actual: Any) -> bool:
    target_type, operation, _, field_name = key
    if target_type == "limitations" or (
        target_type == "consistency_finding"
        and field_name in ("evidence_ids", "excluded_evidence_ids")
    ):
        return (
            isinstance(declared, list)
            and isinstance(actual, list)
            and sorted(declared) == sorted(actual)
        )
    if target_type == "consistency_finding" and operation in ("add", "remove"):
        if declared is None or actual is None:
            return declared is None and actual is None
        if isinstance(declared, ConsistencyFinding) and isinstance(actual, ConsistencyFinding):
            return (
                declared.check == actual.check
                and declared.outcome == actual.outcome
                and declared.message == actual.message
                and sorted(declared.evidence_ids) == sorted(actual.evidence_ids)
                and sorted(declared.excluded_evidence_ids) == sorted(actual.excluded_evidence_ids)
            )
        return False
    return bool(declared == actual)


def verify_correction_bijection(
    *,
    original: GeneratorOutput,
    reflection: ReflectionOutput,
    store: EvidenceStore,
) -> None:
    """Vérifie déterministement la bijection stricte entre modifications réelles et corrections déclarées."""
    claim_id = store.claim_id
    if reflection.claim_id != claim_id or original.claim_id != claim_id:
        raise AgentOutputValidationError(
            "invalid_input",
            f"Incohérence claim_id lors de la vérification bijective : "
            f"store={claim_id}, original={original.claim_id}, reflection={reflection.claim_id}.",
            source_ref=claim_id,
        )

    valid_ids = {ev.evidence_id for ev in store.evidences}
    for critique in reflection.critiques:
        for eid in critique.evidence_ids:
            if eid not in valid_ids:
                raise AgentOutputValidationError(
                    "citation_invalid",
                    f"Identifiant de preuve inexistant dans ReflectionCritique : {eid}",
                    source_ref=claim_id,
                )

    for corr in reflection.corrections:
        if corr.target_type == "relevance_assessment" and corr.target_key not in valid_ids:
            raise AgentOutputValidationError(
                "citation_invalid",
                f"target_key inexistant dans ReflectionCorrection : {corr.target_key}",
                source_ref=claim_id,
            )
        for eid in corr.supporting_evidence_ids:
            if eid not in valid_ids:
                raise AgentOutputValidationError(
                    "citation_invalid",
                    f"Identifiant de preuve inexistant dans ReflectionCorrection.supporting_evidence_ids : {eid}",
                    source_ref=claim_id,
                )

    if reflection.decision != "corrected":
        return

    if reflection.corrected_output is None:
        raise AgentOutputValidationError(
            "extraction_failed",
            "Décision 'corrected' sans corrected_output.",
            source_ref=claim_id,
        )

    actual_diffs = compute_generator_output_diffs(original, reflection.corrected_output)
    if not actual_diffs:
        raise AgentOutputValidationError(
            "extraction_failed",
            "Décision 'corrected' sans aucune modification réelle entre original et corrected_output.",
            source_ref=claim_id,
        )

    declared: dict[DiffKey, ReflectionCorrection] = {}
    for corr in reflection.corrections:
        key: DiffKey = (corr.target_type, corr.operation, corr.target_key, corr.field_name)
        if key in declared:
            raise AgentOutputValidationError(
                "extraction_failed",
                f"Doublon de cible dans ReflectionOutput.corrections : {key!r}",
                source_ref=claim_id,
            )
        declared[key] = corr

    missing_keys = set(actual_diffs) - set(declared)
    if missing_keys:
        raise AgentOutputValidationError(
            "extraction_failed",
            f"Modification(s) silencieuse(s) non déclarée(s) dans corrections : {sorted(missing_keys, key=str)}",
            source_ref=claim_id,
        )

    phantom_keys = set(declared) - set(actual_diffs)
    if phantom_keys:
        raise AgentOutputValidationError(
            "extraction_failed",
            f"Correction(s) fantôme(s) non appliquée(s) dans corrected_output : {sorted(phantom_keys, key=str)}",
            source_ref=claim_id,
        )

    critique_by_id = {
        c.critique_id: c for c in reflection.critiques if c.critique_id is not None
    }
    for key, corr in declared.items():
        actual_orig, actual_corr = actual_diffs[key]
        if not _values_match_for_key(key, corr.original_value, actual_orig):
            raise AgentOutputValidationError(
                "extraction_failed",
                f"original_value déclaré inexact pour {key!r} : "
                f"déclaré={corr.original_value!r} vs réel={actual_orig!r}",
                source_ref=claim_id,
            )
        if not _values_match_for_key(key, corr.corrected_value, actual_corr):
            raise AgentOutputValidationError(
                "extraction_failed",
                f"corrected_value déclaré inexact pour {key!r} : "
                f"déclaré={corr.corrected_value!r} vs réel={actual_corr!r}",
                source_ref=claim_id,
            )
        missing_cids = [cid for cid in corr.critique_ids if cid not in critique_by_id]
        if missing_cids:
            raise AgentOutputValidationError(
                "extraction_failed",
                f"ReflectionCorrection référence des critique_id inexistants : {missing_cids}",
                source_ref=claim_id,
            )
        linked = [critique_by_id[cid] for cid in corr.critique_ids]
        if not any(
            cr.affected_target_type == corr.target_type
            and (corr.target_key is None or cr.affected_target_key == corr.target_key)
            for cr in linked
        ):
            raise AgentOutputValidationError(
                "extraction_failed",
                f"Aucune critique référencée par {corr.critique_ids} ne cible "
                f"({corr.target_type}, {corr.target_key}).",
                source_ref=claim_id,
            )
