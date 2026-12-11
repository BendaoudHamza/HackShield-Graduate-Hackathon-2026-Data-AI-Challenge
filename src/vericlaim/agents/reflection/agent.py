"""Implémentation hybride du ReflectionAgent (pré-validation -> LLM -> post-validation)."""

import json
import logging
import math
import time
from datetime import date
from typing import Any

from pydantic import ValidationError

from vericlaim.agents.reflection.models import (
    ReflectionConfig,
    ReflectionCorrection,
    ReflectionCritique,
    ReflectionInput,
    ReflectionOutput,
)
from vericlaim.agents.reflection.prompts import (
    REFLECTION_SYSTEM_PROMPT,
    serialize_reflection_context,
)
from vericlaim.analysis.consistency import (
    AMOUNT_AMBIGUOUS_RELATIVE_DIFF,
    AMOUNT_INCONSISTENT_RELATIVE_DIFF,
    extract_spatial_zones,
    zones_conflict,
)
from vericlaim.analysis.llm import LLMBackend
from vericlaim.analysis.relevance import classify_evidence_relevance
from vericlaim.analysis.validator import (
    AgentOutputValidationError,
    _strip_markdown_json_fence,
    assess_control_coverage,
    validate_agent_output,
)
from vericlaim.schemas.agent_contracts import (
    AgentExecutionContext,
    CorrectionTargetType,
    GeneratorOutput,
)
from vericlaim.schemas.analysis import (
    AgentExecutionMetrics,
    ConsistencyCheckName,
    ConsistencyFinding,
    ConsistencyFindingOutcome,
    EvidenceRelevance,
)
from vericlaim.schemas.claim import IngestionError
from vericlaim.schemas.evidence import Evidence, EvidenceStore
from vericlaim.validation.structural_checks import (
    compute_generator_output_diffs,
    inspect_structural_defects,
    validate_clean_candidate_structure,
    verify_correction_bijection,
)

logger = logging.getLogger(__name__)


def _parse_iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _evaluate_check_from_evidences(
    check: ConsistencyCheckName,
    candidate_ids: list[str],
    ev_by_id: dict[str, Evidence],
) -> tuple[ConsistencyFindingOutcome, list[str], str]:
    """Recalcule déterministement un contrôle à partir des valeurs stockées dans l'EvidenceStore.

    Retourne ``(outcome, participating_evidence_ids, message)`` en ne conservant que les
    ``evidence_id`` qui participent réellement au contrôle (jamais de résidu sur ``skipped``).
    """
    evs = [ev_by_id[eid] for eid in candidate_ids]

    if check == "incident_vs_document_date":
        form_evs = [e for e in evs if e.source_type == "form" and "incident_date" in e.attributes]
        pdf_evs = [e for e in evs if e.source_type == "pdf" and "estimate_date" in e.attributes]
        if not form_evs or not pdf_evs:
            return (
                "skipped",
                [],
                "Contrôle ignoré : paire form:incident_date + pdf:estimate_date incomplète.",
            )
        # Parsing individuel : une date PDF invalide n'empêche pas d'évaluer un autre candidat valide
        valid_forms = [
            (d, fe)
            for fe in form_evs
            if (d := _parse_iso_date(fe.attributes["incident_date"])) is not None
        ]
        valid_pdfs = [
            (d, pe)
            for pe in pdf_evs
            if (d := _parse_iso_date(pe.attributes["estimate_date"])) is not None
        ]
        if not valid_forms or not valid_pdfs:
            all_ids = list(dict.fromkeys(e.evidence_id for e in (*form_evs, *pdf_evs)))
            return (
                "ambiguous",
                all_ids,
                "Date(s) invalides ou non exploitables pour la comparaison temporelle.",
            )
        contradicting = [
            (fe.evidence_id, pe.evidence_id)
            for inc_d, fe in valid_forms
            for est_d, pe in valid_pdfs
            if est_d < inc_d
        ]
        if contradicting:
            used = list(dict.fromkeys(eid for pair in contradicting for eid in pair))
            return (
                "inconsistent",
                used,
                "Contradiction temporelle établie : date de document antérieure à la date du sinistre.",
            )
        used = list(dict.fromkeys(e.evidence_id for _, e in (*valid_forms, *valid_pdfs)))
        return (
            "consistent",
            used,
            "Dates cohérentes entre la déclaration et le document pertinent.",
        )

    if check == "declared_vs_estimate_amount":
        form_evs = [
            e for e in evs if e.source_type == "form" and "declared_amount_eur" in e.attributes
        ]
        pdf_evs = [e for e in evs if e.source_type == "pdf" and "amount_eur" in e.attributes]
        if not form_evs or not pdf_evs:
            return (
                "skipped",
                [],
                "Contrôle ignoré : paire form:declared_amount_eur + pdf:amount_eur incomplète.",
            )
        valid_pairs: list[tuple[Evidence, Evidence, float]] = []
        for fe in form_evs:
            try:
                decl = float(fe.attributes["declared_amount_eur"])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(decl):
                continue
            for pe in pdf_evs:
                try:
                    est = float(pe.attributes["amount_eur"])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(est) and est > 0:
                    valid_pairs.append((fe, pe, abs(decl - est) / est))
        if not valid_pairs:
            all_ids = list(dict.fromkeys(e.evidence_id for e in (*form_evs, *pdf_evs)))
            return (
                "ambiguous",
                all_ids,
                "Montant(s) invalides ou nuls pour la comparaison.",
            )
        inc_pairs = [
            (fe.evidence_id, pe.evidence_id)
            for fe, pe, rd in valid_pairs
            if rd >= AMOUNT_INCONSISTENT_RELATIVE_DIFF
        ]
        if inc_pairs:
            used = list(dict.fromkeys(eid for pair in inc_pairs for eid in pair))
            return (
                "inconsistent",
                used,
                "Écart majeur de montant confirmé entre le montant déclaré et le devis.",
            )
        amb_pairs = [
            (fe.evidence_id, pe.evidence_id)
            for fe, pe, rd in valid_pairs
            if AMOUNT_AMBIGUOUS_RELATIVE_DIFF <= rd < AMOUNT_INCONSISTENT_RELATIVE_DIFF
        ]
        if amb_pairs:
            used = list(dict.fromkeys(eid for pair in amb_pairs for eid in pair))
            return (
                "ambiguous",
                used,
                "Écart modéré de montant entre le montant déclaré et le devis ; vérification requise.",
            )
        used = list(
            dict.fromkeys(eid for fe, pe, _ in valid_pairs for eid in (fe.evidence_id, pe.evidence_id))
        )
        return (
            "consistent",
            used,
            "Montants cohérents entre la déclaration et le devis pertinent.",
        )

    if check == "incident_vs_estimate_damage":
        form_evs = [e for e in evs if e.source_type == "form" and "description" in e.attributes]
        pdf_evs = [e for e in evs if e.source_type == "pdf" and "damaged_zone" in e.attributes]
        if not form_evs or not pdf_evs:
            return (
                "skipped",
                [],
                "Contrôle ignoré : paire form:description + pdf:damaged_zone incomplète.",
            )
        conflicting: list[tuple[str, str]] = []
        has_unextractable = False
        comparable_ids: list[str] = []
        for fe in form_evs:
            fz = extract_spatial_zones(str(fe.attributes["description"]))
            for pe in pdf_evs:
                pz = extract_spatial_zones(str(pe.attributes["damaged_zone"]))
                comparable_ids.extend((fe.evidence_id, pe.evidence_id))
                if fz and pz and zones_conflict(fz, pz):
                    conflicting.append((fe.evidence_id, pe.evidence_id))
                elif not fz or not pz:
                    has_unextractable = True
        if conflicting:
            used = list(dict.fromkeys(eid for pair in conflicting for eid in pair))
            return (
                "inconsistent",
                used,
                "Divergence de zone de dommages établie entre la déclaration et le devis.",
            )
        used = list(dict.fromkeys(comparable_ids))
        if has_unextractable:
            return (
                "ambiguous",
                used,
                "Zone spatiale non extractible sur au moins une preuve ; impossible de confirmer la cohérence.",
            )
        return (
            "consistent",
            used,
            "Zones de dommages cohérentes entre la déclaration et le devis pertinent.",
        )

    if check == "declared_vs_visual_damage":
        img_evs = [e for e in evs if e.source_type == "image"]
        desc_evs = [e for e in evs if e.source_type == "form" and "description" in e.attributes]
        zone_evs = [e for e in evs if e.source_type == "pdf" and "damaged_zone" in e.attributes]
        if not img_evs:
            return (
                "skipped",
                [],
                "Contrôle visuel ignoré : aucune preuve image applicable disponible.",
            )
        damaged_imgs = [e for e in img_evs if e.attributes.get("damage_detected") is True]
        ref_evs = [*desc_evs, *zone_evs]
        participating = list(dict.fromkeys(e.evidence_id for e in (*ref_evs, *img_evs)))
        if not damaged_imgs:
            return (
                "ambiguous",
                participating,
                "Aucune image avec dommage détecté (damage_detected=false ou indéterminé) ; revue humaine requise.",
            )
        if not ref_evs:
            return (
                "skipped",
                [],
                "Contrôle visuel ignoré : aucune référence déclarative ou documentaire applicable.",
            )
        img_zone_pairs = [
            (e, extract_spatial_zones(str(e.attributes.get("zone", "")))) for e in damaged_imgs
        ]
        valid_img_zones = [(e, z) for e, z in img_zone_pairs if z]
        has_unextractable_img = len(valid_img_zones) < len(damaged_imgs)
        if not valid_img_zones:
            return (
                "ambiguous",
                participating,
                "Zone spatiale non extractible sur l'image endommagée ; vérification humaine requise.",
            )

        for fe in desc_evs:
            dz = extract_spatial_zones(str(fe.attributes["description"]))
            if dz and all(zones_conflict(dz, iz) for _, iz in valid_img_zones):
                used = [fe.evidence_id, *(e.evidence_id for e, _ in valid_img_zones)]
                return (
                    "inconsistent",
                    list(dict.fromkeys(used)),
                    "Contradiction visuelle établie entre la zone déclarée et l'image endommagée.",
                )
        for pe in zone_evs:
            ez = extract_spatial_zones(str(pe.attributes["damaged_zone"]))
            if ez and all(zones_conflict(ez, iz) for _, iz in valid_img_zones):
                used = [pe.evidence_id, *(e.evidence_id for e, _ in valid_img_zones)]
                return (
                    "inconsistent",
                    list(dict.fromkeys(used)),
                    "Contradiction visuelle établie entre la zone du devis et l'image endommagée.",
                )

        has_extractable_ref = any(
            extract_spatial_zones(str(fe.attributes["description"])) for fe in desc_evs
        ) or any(
            extract_spatial_zones(str(pe.attributes["damaged_zone"])) for pe in zone_evs
        )
        if not has_extractable_ref or has_unextractable_img:
            return (
                "ambiguous",
                participating,
                "Zone spatiale non extractible sur une preuve visuelle ou de référence ; impossible de conclure consistent.",
            )
        return (
            "consistent",
            participating,
            "Les éléments visuels confirment un dommage cohérent avec la référence.",
        )

    return (
        "ambiguous",
        [],
        "Le contrôle evidence_sufficiency ne constitue jamais une contradiction ; vérification humaine requise.",
    )


def _validate_pairwise_tool_eids(
    raw_eids: Any,
    *,
    tool_name: str,
    check_name: ConsistencyCheckName,
    ev_by_id: dict[str, Evidence],
    rel_map: dict[str, EvidenceRelevance],
    expected_form_attr: str,
    expected_pdf_attr: str,
) -> tuple[list[str] | None, str | None]:
    """Valide une paire d'evidence_id issue d'un outil + revérifie la contradiction dans EvidenceStore.

    Retourne ``(valid_ids, diagnostic_message)``.
    - ``diagnostic_message is None`` et ``valid_ids is None`` signifie exclusion légitime par pertinence.
    - ``diagnostic_message is not None`` signale un résultat d'outil malformé ou incohérent avec l'EvidenceStore.
    """
    if not isinstance(raw_eids, list) or not all(isinstance(eid, str) for eid in raw_eids):
        msg = f"Résultat d'outil malformé ({tool_name}) : evidence_ids absent ou non-liste de chaînes."
        logger.warning(msg)
        return None, msg
    if len(raw_eids) != len(set(raw_eids)):
        msg = f"Résultat d'outil malformé ({tool_name}) : doublons dans evidence_ids={raw_eids!r}."
        logger.warning(msg)
        return None, msg
    if any(eid not in ev_by_id for eid in raw_eids):
        msg = f"Résultat d'outil malformé ({tool_name}) : evidence_id inconnu dans {raw_eids!r}."
        logger.warning(msg)
        return None, msg
    if len(raw_eids) != 2:
        msg = (
            f"Résultat d'outil malformé ({tool_name}) : exactement 2 preuves requises pour une "
            f"contradiction par paire, reçu {len(raw_eids)}."
        )
        logger.warning(msg)
        return None, msg
    evs = [ev_by_id[eid] for eid in raw_eids]
    has_form = any(ev.source_type == "form" and expected_form_attr in ev.attributes for ev in evs)
    has_pdf = any(ev.source_type == "pdf" and expected_pdf_attr in ev.attributes for ev in evs)
    if not (has_form and has_pdf):
        msg = (
            f"Résultat d'outil malformé ({tool_name}) : types/attributs attendus "
            f"(form:{expected_form_attr} + pdf:{expected_pdf_attr}) absents dans {raw_eids!r}."
        )
        logger.warning(msg)
        return None, msg
    if not all(rel_map[eid].status == "relevant" for eid in raw_eids):
        return None, None

    # Revérification déterministe contre les valeurs réelles stockées dans l'EvidenceStore (F-07)
    evaluated, verified_ids, _ = _evaluate_check_from_evidences(check_name, list(raw_eids), ev_by_id)
    if evaluated != "inconsistent":
        msg = (
            f"Résultat d'outil rejeté ({tool_name}) : les valeurs de l'EvidenceStore pour "
            f"{raw_eids!r} donnent {evaluated!r} et non une contradiction."
        )
        logger.warning(msg)
        return None, msg
    return verified_ids, None


def _validate_visual_conflict_tool_eids(
    raw_eids: Any,
    *,
    ev_by_id: dict[str, Evidence],
    rel_map: dict[str, EvidenceRelevance],
) -> tuple[list[str] | None, str | None]:
    """Valide strictement les evidence_id d'un conflit visuel issu de compare_damage_locations."""
    if not isinstance(raw_eids, list) or not all(isinstance(eid, str) for eid in raw_eids):
        msg = "Résultat compare_damage_locations malformé : visual_conflict_evidence_ids absent ou invalide."
        logger.warning(msg)
        return None, msg
    if len(raw_eids) != len(set(raw_eids)):
        msg = f"Résultat compare_damage_locations malformé : doublons dans visual_conflict_evidence_ids={raw_eids!r}."
        logger.warning(msg)
        return None, msg
    if any(eid not in ev_by_id for eid in raw_eids):
        msg = f"Résultat compare_damage_locations malformé : evidence_id inconnu dans {raw_eids!r}."
        logger.warning(msg)
        return None, msg
    if len(raw_eids) < 2:
        msg = (
            f"Résultat compare_damage_locations malformé : au moins 2 preuves requises pour "
            f"un conflit visuel, reçu {len(raw_eids)}."
        )
        logger.warning(msg)
        return None, msg

    has_reference = False
    has_damaged_image = False
    has_non_relevant = False
    for eid in raw_eids:
        ev = ev_by_id[eid]
        is_ref = (ev.source_type == "form" and "description" in ev.attributes) or (
            ev.source_type == "pdf" and "damaged_zone" in ev.attributes
        )
        is_dmg_img = (
            ev.source_type == "image"
            and ev.attributes.get("damage_detected") is True
            and bool(extract_spatial_zones(str(ev.attributes.get("zone", ""))))
        )
        if not (is_ref or is_dmg_img):
            msg = (
                f"Résultat compare_damage_locations rejeté : preuve {eid} incompatible avec "
                "un conflit visuel (attendu référence ou image endommagée avec zone exploitable)."
            )
            logger.warning(msg)
            return None, msg
        if rel_map[eid].status != "relevant":
            has_non_relevant = True
        has_reference = has_reference or is_ref
        has_damaged_image = has_damaged_image or is_dmg_img

    if not (has_reference and has_damaged_image):
        msg = (
            "Résultat compare_damage_locations malformé : au moins une référence et une image "
            f"endommagée sont requises dans {raw_eids!r}."
        )
        logger.warning(msg)
        return None, msg
    if has_non_relevant:
        return None, None

    # Revérification déterministe contre l'EvidenceStore (F-07)
    evaluated, verified_ids, _ = _evaluate_check_from_evidences(
        "declared_vs_visual_damage", list(raw_eids), ev_by_id
    )
    if evaluated != "inconsistent":
        msg = (
            f"Résultat compare_damage_locations rejeté : les valeurs de l'EvidenceStore pour "
            f"{raw_eids!r} donnent {evaluated!r} et non un conflit visuel."
        )
        logger.warning(msg)
        return None, msg
    return verified_ids, None


def _extract_verified_tool_contradictions(
    *,
    ctx: AgentExecutionContext,
    ev_by_id: dict[str, Evidence],
    rel_map: dict[str, EvidenceRelevance],
) -> tuple[dict[ConsistencyCheckName, list[str]], list[str]]:
    """Audite tous les résultats d'outils : retourne contradictions vérifiées + diagnostics observables."""
    verified: dict[ConsistencyCheckName, list[str]] = {}
    diagnostics: list[str] = []

    def _add_diag(message: str) -> None:
        if message not in diagnostics:
            diagnostics.append(message)

    # 1. Outils déclarés dans tool_calls_used mais absents de tool_results
    for called_tool in ctx.tool_calls_used:
        if called_tool in ("compare_dates", "compare_amounts", "compare_damage_locations"):
            if called_tool not in ctx.tool_results:
                msg = f"Outil {called_tool} absent de tool_results bien que déclaré exécuté."
                logger.warning(msg)
                _add_diag(msg)

    # 2. compare_dates & compare_amounts
    pairwise_specs: tuple[tuple[str, ConsistencyCheckName, str, str], ...] = (
        ("compare_dates", "incident_vs_document_date", "incident_date", "estimate_date"),
        ("compare_amounts", "declared_vs_estimate_amount", "declared_amount_eur", "amount_eur"),
    )
    for tool_name, check_name, form_attr, pdf_attr in pairwise_specs:
        if tool_name not in ctx.tool_results:
            continue
        res = ctx.tool_results[tool_name]
        if not isinstance(res, dict):
            msg = f"Résultat d'outil malformé ({tool_name}) : dictionnaire attendu."
            logger.warning(msg)
            _add_diag(msg)
            continue
        status = res.get("status")
        if status == "error":
            msg = (
                f"Outil {tool_name} en erreur ({res.get('error', 'erreur inconnue')}) : "
                "comparaison déterministe non exécutée."
            )
            logger.warning(msg)
            _add_diag(msg)
            continue
        if status not in ("consistent", "ambiguous", "inconsistent", "unavailable"):
            msg = f"Résultat d'outil malformé ({tool_name}) : statut inconnu {status!r}."
            logger.warning(msg)
            _add_diag(msg)
            continue
        if status != "inconsistent":
            continue

        # Support multi-candidats (`candidate_pairs`) ou paire unique (`evidence_ids`)
        raw_pairs = res.get("candidate_pairs")
        if isinstance(raw_pairs, list):
            inconsistent_candidates = [
                p.get("evidence_ids")
                for p in raw_pairs
                if isinstance(p, dict) and p.get("status") == "inconsistent"
            ]
        else:
            inconsistent_candidates = [res.get("evidence_ids")]

        found_ids: list[str] | None = None
        candidate_diags: list[str] = []
        for cand in inconsistent_candidates:
            valid_ids, diag = _validate_pairwise_tool_eids(
                cand,
                tool_name=tool_name,
                check_name=check_name,
                ev_by_id=ev_by_id,
                rel_map=rel_map,
                expected_form_attr=form_attr,
                expected_pdf_attr=pdf_attr,
            )
            if valid_ids is not None:
                found_ids = valid_ids
                break
            if diag is not None:
                candidate_diags.append(diag)

        if found_ids is not None:
            verified[check_name] = found_ids
        elif candidate_diags:
            for d in candidate_diags:
                _add_diag(d)

    # 3. compare_damage_locations
    if "compare_damage_locations" in ctx.tool_results:
        loc_res = ctx.tool_results["compare_damage_locations"]
        if not isinstance(loc_res, dict):
            msg = "Résultat d'outil malformé (compare_damage_locations) : dictionnaire attendu."
            logger.warning(msg)
            _add_diag(msg)
        else:
            loc_status = loc_res.get("status")
            if loc_status == "error":
                msg = (
                    f"Outil compare_damage_locations en erreur ({loc_res.get('error', 'erreur inconnue')}) : "
                    "comparaison spatiale non exécutée."
                )
                logger.warning(msg)
                _add_diag(msg)
            elif loc_status not in ("consistent", "ambiguous", "inconsistent", "unavailable"):
                msg = f"Résultat d'outil malformé (compare_damage_locations) : statut inconnu {loc_status!r}."
                logger.warning(msg)
                _add_diag(msg)
            elif loc_status == "inconsistent":
                if loc_res.get("description_vs_document_conflict") is True:
                    raw_doc_pairs = loc_res.get("description_vs_document_candidate_pairs")
                    if isinstance(raw_doc_pairs, list):
                        doc_candidates = [
                            p.get("evidence_ids")
                            for p in raw_doc_pairs
                            if isinstance(p, dict) and p.get("status") == "inconsistent"
                        ]
                    else:
                        doc_candidates = [loc_res.get("description_vs_document_evidence_ids")]

                    doc_found: list[str] | None = None
                    doc_diags: list[str] = []
                    for cand in doc_candidates:
                        valid_ids, diag = _validate_pairwise_tool_eids(
                            cand,
                            tool_name="compare_damage_locations",
                            check_name="incident_vs_estimate_damage",
                            ev_by_id=ev_by_id,
                            rel_map=rel_map,
                            expected_form_attr="description",
                            expected_pdf_attr="damaged_zone",
                        )
                        if valid_ids is not None:
                            doc_found = valid_ids
                            break
                        if diag is not None:
                            doc_diags.append(diag)
                    if doc_found is not None:
                        verified["incident_vs_estimate_damage"] = doc_found
                    elif doc_diags:
                        for d in doc_diags:
                            _add_diag(d)

                if loc_res.get("visual_conflicts") is True:
                    raw_vis_pairs = loc_res.get("visual_conflict_candidate_pairs")
                    if isinstance(raw_vis_pairs, list) and raw_vis_pairs:
                        vis_candidates = [
                            p.get("evidence_ids")
                            for p in raw_vis_pairs
                            if isinstance(p, dict) and p.get("status") == "inconsistent"
                        ]
                    else:
                        vis_candidates = [loc_res.get("visual_conflict_evidence_ids")]

                    vis_found: list[str] | None = None
                    vis_diags: list[str] = []
                    for cand in vis_candidates:
                        valid_ids, diag = _validate_visual_conflict_tool_eids(
                            cand,
                            ev_by_id=ev_by_id,
                            rel_map=rel_map,
                        )
                        if valid_ids is not None:
                            vis_found = valid_ids
                            break
                        if diag is not None:
                            vis_diags.append(diag)
                    if vis_found is not None:
                        verified["declared_vs_visual_damage"] = vis_found
                    elif vis_diags:
                        for d in vis_diags:
                            _add_diag(d)

    return verified, diagnostics


def _validate_candidate_business_rules(
    candidate: GeneratorOutput,
    *,
    store: EvidenceStore,
) -> None:
    """Exécute la validation structurelle puis la validation métier déterministe d'un candidat."""
    validate_clean_candidate_structure(candidate, store)
    payload = json.dumps(
        {
            "incident_category": candidate.incident_category,
            "relevance_assessments": [r.model_dump() for r in candidate.relevance_assessments],
            "consistency_findings": [f.model_dump() for f in candidate.consistency_findings],
            "limitations": list(candidate.limitations),
        },
        ensure_ascii=False,
    )
    validate_agent_output(
        payload,
        store=store,
        tool_calls_used=[],
        require_minimum_coverage=True,
    )


class ReflectionAgent:
    """Pipeline hybride d'audit : pré-validation déterministe -> réflexion LLM -> post-validation."""

    def __init__(
        self,
        backend: LLMBackend | None = None,
        config: ReflectionConfig | None = None,
    ) -> None:
        self._backend = backend
        self._config = config or ReflectionConfig()

    def run(self, reflection_input: ReflectionInput) -> ReflectionOutput:
        if not isinstance(reflection_input, ReflectionInput):
            raise IngestionError("invalid_input", "Un ReflectionInput valide est requis.")

        t_start = time.perf_counter()
        ctx = reflection_input.context
        store = ctx.evidence_store.model_copy(deep=True)
        gen = reflection_input.generator_output.model_copy(deep=True)

        # Étape 1 : Pré-validation structurelle déterministe (AVANT tout appel LLM)
        defects = inspect_structural_defects(gen, store)
        if defects:
            rejection_reason = (
                "Pré-validation structurelle échouée : "
                + "; ".join(d.message for d in defects)
            )
            elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
            return ReflectionOutput(
                claim_id=ctx.claim_id,
                decision="rejected",
                justification=rejection_reason,
                critiques=defects,
                corrections=[],
                corrected_output=None,
                rejection_reason=rejection_reason,
                confidence=None,
                requires_human_review=True,
                metrics=AgentExecutionMetrics(
                    llm_calls=0,
                    latency_ms=elapsed_ms,
                    context_chars=0,
                ),
            )

        # Étape 2 : Fallback déterministe (sans backend) ou réflexion sémantique LLM + post-validation
        if self._backend is None:
            return self._run_deterministic(reflection_input, gen=gen, store=store, t_start=t_start)

        return self._run_llm(reflection_input, gen=gen, store=store, t_start=t_start)

    def _post_validate(
        self,
        *,
        original: GeneratorOutput,
        reflection: ReflectionOutput,
        store: EvidenceStore,
        context: AgentExecutionContext,
    ) -> None:
        """Post-validation déterministe stricte : le LLM ne valide jamais sa propre sortie."""
        claim_ids = {
            context.claim_id,
            context.claim.claim_id,
            store.claim_id,
            original.claim_id,
            reflection.claim_id,
        }
        if len(claim_ids) != 1:
            raise AgentOutputValidationError(
                "invalid_input",
                f"Incohérence de claim_id en post-validation : "
                f"context={context.claim_id}, reflection={reflection.claim_id}, store={store.claim_id}.",
                source_ref=store.claim_id,
            )

        valid_ids = {ev.evidence_id for ev in store.evidences}
        for critique in reflection.critiques:
            for eid in critique.evidence_ids:
                if eid not in valid_ids:
                    raise AgentOutputValidationError(
                        "citation_invalid",
                        f"Identifiant de preuve inexistant dans critiques : {eid}",
                        source_ref=store.claim_id,
                    )

        for corr in reflection.corrections:
            if corr.target_type == "relevance_assessment" and corr.target_key not in valid_ids:
                raise AgentOutputValidationError(
                    "citation_invalid",
                    f"target_key inexistant dans corrections : {corr.target_key}",
                    source_ref=store.claim_id,
                )
            for eid in corr.supporting_evidence_ids:
                if eid not in valid_ids:
                    raise AgentOutputValidationError(
                        "citation_invalid",
                        f"Identifiant de preuve inexistant dans supporting_evidence_ids : {eid}",
                        source_ref=store.claim_id,
                    )

        if reflection.decision == "approved":
            _validate_candidate_business_rules(original, store=store)
            return

        if reflection.decision == "corrected":
            assert reflection.corrected_output is not None
            _validate_candidate_business_rules(reflection.corrected_output, store=store)
            verify_correction_bijection(
                original=original,
                reflection=reflection,
                store=store,
            )

    def _run_deterministic(
        self,
        reflection_input: ReflectionInput,
        *,
        gen: GeneratorOutput,
        store: EvidenceStore,
        t_start: float,
    ) -> ReflectionOutput:
        """Mode déterministe sans LLM : réparations objectives traçables + post-validation."""
        ctx = reflection_input.context
        valid_ids = {ev.evidence_id for ev in store.evidences}
        ev_by_id = {ev.evidence_id: ev for ev in store.evidences}
        user_content = serialize_reflection_context(reflection_input)

        critiques: list[ReflectionCritique] = []
        corrected = gen.model_copy(deep=True)
        extra_limitations: list[str] = []

        def _add_critique(
            *,
            category: Any,
            severity: Any,
            message: str,
            why_incorrect: str,
            affected_target_type: CorrectionTargetType | None,
            affected_target_key: str | None = None,
            evidence_ids: list[str] | None = None,
        ) -> None:
            safe_eids = list(
                dict.fromkeys(eid for eid in (evidence_ids or []) if eid in valid_ids)
            )
            critiques.append(
                ReflectionCritique(
                    critique_id=f"cr-{len(critiques) + 1}",
                    category=category,
                    severity=severity,
                    message=message,
                    affected_target_type=affected_target_type,
                    affected_target_key=affected_target_key,
                    why_incorrect=why_incorrect,
                    evidence_ids=safe_eids,
                )
            )

        # 1. Compléter toute preuve existante omise dans relevance_assessments
        rel_map: dict[str, EvidenceRelevance] = {
            r.evidence_id: r for r in corrected.relevance_assessments
        }
        if len(rel_map) < len(valid_ids):
            _, fallback_rel = classify_evidence_relevance(store)
            fallback_by_id = {r.evidence_id: r for r in fallback_rel}
            missing = [ev.evidence_id for ev in store.evidences if ev.evidence_id not in rel_map]
            for eid in missing:
                rel_map[eid] = fallback_by_id[eid]
                _add_critique(
                    category="insufficient_evidence",
                    severity="warning",
                    message=f"Complément de pertinence ajouté pour la preuve omise {eid}.",
                    why_incorrect="Cette preuve présente dans l'EvidenceStore manquait dans relevance_assessments.",
                    affected_target_type="relevance_assessment",
                    affected_target_key=eid,
                    evidence_ids=[eid],
                )
            corrected.relevance_assessments = [rel_map[ev.evidence_id] for ev in store.evidences]

        # 2. Pré-audit des tool_results (vérifié contre EvidenceStore + diagnostics observables)
        verified_tool_contradictions, tool_diagnostics = _extract_verified_tool_contradictions(
            ctx=ctx,
            ev_by_id=ev_by_id,
            rel_map=rel_map,
        )
        extra_limitations.extend(tool_diagnostics)

        # Disponibilité réelle des images par statut de pertinence (F-02)
        has_relevant_image_ev = any(
            ev.source_type == "image" and rel_map[ev.evidence_id].status == "relevant"
            for ev in store.evidences
        )
        has_uncertain_image_ev = any(
            ev.source_type == "image" and rel_map[ev.evidence_id].status == "uncertain"
            for ev in store.evidences
        )
        not_applicable_image_ids = [
            ev.evidence_id
            for ev in store.evidences
            if ev.source_type == "image" and rel_map[ev.evidence_id].status == "not_applicable"
        ]

        # 3. Audit déterministe unifié par finding (F-01, F-02, F-05, F-06, F-09, F-10)
        uncertainty_locked_checks: set[ConsistencyCheckName] = set()
        new_findings: list[ConsistencyFinding] = []

        for finding in corrected.consistency_findings:
            updated_finding = finding.model_copy(deep=True)

            # 3a. Hygiène : un constat 'skipped' ne doit jamais conserver d'evidence_ids résiduels (F-09)
            if updated_finding.outcome == "skipped" and updated_finding.evidence_ids:
                dropped = list(updated_finding.evidence_ids)
                updated_finding.evidence_ids = []
                _add_critique(
                    category="inconsistent_assessment",
                    severity="warning",
                    message="Nettoyage d'evidence_ids résiduels sur un constat skipped.",
                    why_incorrect="Un contrôle ignoré (skipped) ne doit pas citer d'evidence_ids actifs.",
                    affected_target_type="consistency_finding",
                    affected_target_key=updated_finding.check,
                    evidence_ids=dropped,
                )

            # 3b. Image damage_detected=False ne peut jamais fonder consistent (F-10)
            elif (
                updated_finding.outcome == "consistent"
                and updated_finding.check == "declared_vs_visual_damage"
            ):
                not_app = [
                    eid
                    for eid in updated_finding.evidence_ids
                    if rel_map[eid].status == "not_applicable"
                ]
                if not_app:
                    updated_finding.evidence_ids = [
                        eid for eid in updated_finding.evidence_ids if eid not in not_app
                    ]
                    updated_finding.excluded_evidence_ids = list(
                        dict.fromkeys([*updated_finding.excluded_evidence_ids, *not_app])
                    )
                evaluated, participating_ids, eval_msg = _evaluate_check_from_evidences(
                    "declared_vs_visual_damage", updated_finding.evidence_ids, ev_by_id
                )
                if evaluated != "consistent":
                    updated_finding.outcome = evaluated
                    updated_finding.evidence_ids = participating_ids
                    updated_finding.message = eval_msg
                    _add_critique(
                        category="unsupported_claim",
                        severity="warning",
                        message=(
                            "Un constat visuel consistent exige au moins une image avec dommage "
                            "détecté et zone exploitable."
                        ),
                        why_incorrect=eval_msg,
                        affected_target_type="consistency_finding",
                        affected_target_key=updated_finding.check,
                        evidence_ids=list(finding.evidence_ids),
                    )
                elif not_app:
                    updated_finding.evidence_ids = participating_ids
                    _add_critique(
                        category="irrelevant_evidence",
                        severity="warning",
                        message="Retrait d'une preuve non applicable d'un constat visuel.",
                        why_incorrect="Une preuve not_applicable ne doit pas figurer dans evidence_ids.",
                        affected_target_type="consistency_finding",
                        affected_target_key=updated_finding.check,
                        evidence_ids=not_app,
                    )

            # 3c. Audit systématique de TOUT constat 'inconsistent' (F-01, F-05, F-06, F-09, F-10)
            elif updated_finding.outcome == "inconsistent":
                not_app = [
                    eid
                    for eid in updated_finding.evidence_ids
                    if rel_map[eid].status == "not_applicable"
                ]
                if not_app:
                    updated_finding.evidence_ids = [
                        eid for eid in updated_finding.evidence_ids if eid not in not_app
                    ]
                    updated_finding.excluded_evidence_ids = list(
                        dict.fromkeys([*updated_finding.excluded_evidence_ids, *not_app])
                    )

                remaining_ids = list(updated_finding.evidence_ids)
                uncertain_ids = [
                    eid for eid in remaining_ids if rel_map[eid].status == "uncertain"
                ]

                if not remaining_ids:
                    updated_finding.outcome = "skipped"
                    updated_finding.evidence_ids = []
                    updated_finding.message = (
                        "Contrôle ignoré : aucune preuve applicable restante après exclusion des preuves non applicables."
                    )
                    _add_critique(
                        category="irrelevant_evidence",
                        severity="warning",
                        message="Exclusion des preuves non applicables d'un constat de contradiction.",
                        why_incorrect="Des preuves not_applicable ne doivent jamais fonder une contradiction.",
                        affected_target_type="consistency_finding",
                        affected_target_key=updated_finding.check,
                        evidence_ids=not_app,
                    )

                elif uncertain_ids:
                    # F-06 : une paire pertinente indépendante confirmée par outil peut soutenir inconsistent
                    # sans citer la preuve uncertain, tout en préservant l'incertitude séparément.
                    indep_pair = verified_tool_contradictions.get(updated_finding.check)
                    if indep_pair is not None and not (set(indep_pair) & set(uncertain_ids)):
                        updated_finding.evidence_ids = list(indep_pair)
                        updated_finding.excluded_evidence_ids = list(
                            dict.fromkeys(
                                [
                                    *updated_finding.excluded_evidence_ids,
                                    *[eid for eid in uncertain_ids if eid not in indep_pair],
                                ]
                            )
                        )
                        extra_limitations.append(
                            f"Preuve(s) de pertinence incertaine non utilisée(s) comme base de contradiction "
                            f"pour {updated_finding.check} et conservée(s) pour revue humaine : "
                            f"{', '.join(uncertain_ids)}."
                        )
                        _add_critique(
                            category="inconsistent_assessment",
                            severity="warning",
                            message=(
                                "Contradiction restreinte à la paire pertinente indépendante ; "
                                "preuve(s) incertaine(s) isolée(s)."
                            ),
                            why_incorrect=(
                                "Une preuve uncertain ne doit pas être citée dans evidence_ids "
                                "d'un constat inconsistent."
                            ),
                            affected_target_type="consistency_finding",
                            affected_target_key=updated_finding.check,
                            evidence_ids=[*not_app, *uncertain_ids],
                        )
                    else:
                        # Sinon déclassement en ambiguous et verrouillage contre réécrasement ultérieur (F-06)
                        if (
                            updated_finding.check == "declared_vs_visual_damage"
                            and all(
                                ev_by_id[eid].source_type == "image"
                                and ev_by_id[eid].attributes.get("damage_detected") is False
                                for eid in remaining_ids
                                if ev_by_id[eid].source_type == "image"
                            )
                        ):
                            pass
                        updated_finding.outcome = "ambiguous"
                        updated_finding.message = (
                            "Contrôle ambigu : présence d'au moins une preuve de pertinence incertaine "
                            "ne pouvant soutenir une contradiction."
                        )
                        uncertainty_locked_checks.add(updated_finding.check)
                        _add_critique(
                            category="irrelevant_evidence" if not_app else "unsupported_claim",
                            severity="warning",
                            message="Déclassement en ambiguous : une preuve uncertain ne peut soutenir inconsistent.",
                            why_incorrect=(
                                "Une preuve de pertinence incertaine ne peut jamais fonder une contradiction."
                            ),
                            affected_target_type="consistency_finding",
                            affected_target_key=updated_finding.check,
                            evidence_ids=[*not_app, *uncertain_ids],
                        )

                else:
                    # Toutes les preuves restantes sont 'relevant' -> recalcul systématique sur EvidenceStore (F-01)
                    evaluated, participating_ids, eval_msg = _evaluate_check_from_evidences(
                        updated_finding.check, remaining_ids, ev_by_id
                    )
                    if evaluated == "inconsistent":
                        updated_finding.evidence_ids = participating_ids
                        if not_app or sorted(participating_ids) != sorted(finding.evidence_ids):
                            removed_extras = [
                                eid for eid in remaining_ids if eid not in participating_ids
                            ]
                            _add_critique(
                                category="irrelevant_evidence" if not_app else "inconsistent_assessment",
                                severity="warning",
                                message=(
                                    "Nettoyage des preuves citées tout en conservant la contradiction "
                                    "établie par les preuves pertinentes participantes."
                                ),
                                why_incorrect=(
                                    "Seules les preuves pertinentes participant réellement à la contradiction "
                                    "doivent figurer dans evidence_ids."
                                ),
                                affected_target_type="consistency_finding",
                                affected_target_key=updated_finding.check,
                                evidence_ids=[*not_app, *removed_extras],
                            )
                    else:
                        updated_finding.outcome = evaluated
                        updated_finding.evidence_ids = participating_ids
                        updated_finding.message = eval_msg
                        cat = "irrelevant_evidence" if not_app else "unsupported_claim"
                        _add_critique(
                            category=cat,
                            severity="warning",
                            message=(
                                f"Contradiction non établie par les valeurs de l'EvidenceStore "
                                f"({updated_finding.check} -> {evaluated})."
                            ),
                            why_incorrect=eval_msg,
                            affected_target_type="consistency_finding",
                            affected_target_key=updated_finding.check,
                            evidence_ids=not_app or list(finding.evidence_ids),
                        )

            # 3d. Constat 'ambiguous' : retrait des not_applicable + gestion propre des images (F-02, F-09)
            elif updated_finding.outcome == "ambiguous":
                not_app = [
                    eid
                    for eid in updated_finding.evidence_ids
                    if rel_map[eid].status == "not_applicable"
                ]
                if not_app:
                    updated_finding.evidence_ids = [
                        eid for eid in updated_finding.evidence_ids if eid not in not_app
                    ]
                    updated_finding.excluded_evidence_ids = list(
                        dict.fromkeys([*updated_finding.excluded_evidence_ids, *not_app])
                    )

                if updated_finding.check == "declared_vs_visual_damage":
                    # F-02 : une image 'uncertain' ne doit JAMAIS être convertie en 'skipped' !
                    if has_uncertain_image_ev:
                        if not_app:
                            _add_critique(
                                category="irrelevant_evidence",
                                severity="warning",
                                message="Retrait d'une preuve not_applicable d'un contrôle visuel ambigu.",
                                why_incorrect="Une preuve not_applicable ne doit pas rester dans evidence_ids.",
                                affected_target_type="consistency_finding",
                                affected_target_key=updated_finding.check,
                                evidence_ids=not_app,
                            )
                    elif not has_relevant_image_ev and (
                        corrected.incident_category == "mechanical_failure"
                        or bool(not_applicable_image_ids)
                    ):
                        # Aucune image relevant ni uncertain : soit panne mécanique sans image,
                        # soit uniquement des images not_applicable (même en collision -> F-02 & F-09).
                        updated_finding.evidence_ids = []
                        if not_applicable_image_ids:
                            updated_finding.excluded_evidence_ids = list(
                                dict.fromkeys(
                                    [*updated_finding.excluded_evidence_ids, *not_applicable_image_ids]
                                )
                            )
                        updated_finding.outcome = "skipped"
                        updated_finding.message = (
                            "Contrôle visuel ignoré : aucune image pertinente ou incertaine applicable."
                        )
                        _add_critique(
                            category="irrelevant_evidence",
                            severity="warning",
                            message="Contrôle visuel ignoré faute d'image applicable.",
                            why_incorrect=(
                                "Aucune image pertinente ou incertaine n'est disponible ; "
                                "un identifiant form résiduel ou une image not_applicable ne fonde pas un constat visuel."
                            ),
                            affected_target_type="consistency_finding",
                            affected_target_key=updated_finding.check,
                            evidence_ids=list(dict.fromkeys([*not_app, *not_applicable_image_ids])),
                        )
                    elif not_app:
                        _add_critique(
                            category="irrelevant_evidence",
                            severity="warning",
                            message="Retrait d'une preuve not_applicable d'un constat visuel ambiguous.",
                            why_incorrect="Une preuve not_applicable ne doit pas créer artificiellement une ambiguïté.",
                            affected_target_type="consistency_finding",
                            affected_target_key=updated_finding.check,
                            evidence_ids=not_app,
                        )
                elif not_app:
                    if not updated_finding.evidence_ids and updated_finding.check != "evidence_sufficiency":
                        updated_finding.outcome = "skipped"
                        updated_finding.message = (
                            "Contrôle ignoré : aucune preuve pertinente restante après exclusion des preuves non applicables."
                        )
                    _add_critique(
                        category="irrelevant_evidence",
                        severity="warning",
                        message="Retrait d'une preuve not_applicable citée dans un finding ambiguous.",
                        why_incorrect="Une preuve not_applicable ne doit pas créer artificiellement une ambiguïté.",
                        affected_target_type="consistency_finding",
                        affected_target_key=updated_finding.check,
                        evidence_ids=not_app,
                    )

            new_findings.append(updated_finding)
        corrected.consistency_findings = new_findings

        # 4. Réintégration des contradictions d'outils vérifiées contre EvidenceStore (F-04, F-06, F-07)
        check_messages: dict[ConsistencyCheckName, tuple[str, str]] = {
            "incident_vs_document_date": (
                "Contradiction temporelle confirmée par compare_dates et vérifiée sur l'EvidenceStore.",
                "compare_dates",
            ),
            "declared_vs_estimate_amount": (
                "Écart de montant confirmé par compare_amounts et vérifié sur l'EvidenceStore.",
                "compare_amounts",
            ),
            "incident_vs_estimate_damage": (
                "Divergence de zone de dommages confirmée par compare_damage_locations et vérifiée sur l'EvidenceStore.",
                "compare_damage_locations",
            ),
            "declared_vs_visual_damage": (
                "Divergence visuelle de zone confirmée par compare_damage_locations et vérifiée sur l'EvidenceStore.",
                "compare_damage_locations",
            ),
        }
        for check_name, verified_ids in verified_tool_contradictions.items():
            if check_name in uncertainty_locked_checks:
                continue
            existing = next(
                (f for f in corrected.consistency_findings if f.check == check_name),
                None,
            )
            if existing is not None and existing.outcome == "inconsistent":
                continue
            preserved_excl = (
                [eid for eid in existing.excluded_evidence_ids if eid not in verified_ids]
                if existing is not None
                else []
            )
            msg, tool_label = check_messages[check_name]
            corrected.consistency_findings = [
                f for f in corrected.consistency_findings if f.check != check_name
            ]
            corrected.consistency_findings.append(
                ConsistencyFinding(
                    check=check_name,
                    outcome="inconsistent",
                    message=msg,
                    evidence_ids=list(verified_ids),
                    excluded_evidence_ids=preserved_excl,
                )
            )
            _add_critique(
                category="missing_contradiction",
                severity="warning",
                message=f"Contradiction déterministe de {tool_label} réintégrée ({check_name}).",
                why_incorrect=(
                    f"Le résultat vérifié de {tool_label} établit une contradiction entre preuves pertinentes."
                ),
                affected_target_type="consistency_finding",
                affected_target_key=check_name,
                evidence_ids=list(verified_ids),
            )

        # 5. Couverture minimale des contrôles (F-03) : jamais d'approbation d'une analyse vide/incomplète
        coverage = assess_control_coverage(
            corrected.consistency_findings,
            store=store,
            rel_map=rel_map,
            incident_category=corrected.incident_category,
        )
        if not corrected.consistency_findings and coverage["expected_checks"]:
            reason = (
                "Analyse de cohérence incomplète : aucun contrôle fourni dans consistency_findings "
                f"alors que des contrôles sont attendus ({', '.join(coverage['expected_checks'])})."
            )
            elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
            reject_critiques: list[ReflectionCritique] = [
                ReflectionCritique(
                    critique_id="cr-1",
                    category="insufficient_evidence",
                    severity="error",
                    message=reason,
                    affected_target_type=None,
                    affected_target_key=None,
                    why_incorrect="Une liste consistency_findings vide ne peut pas être approuvée.",
                    evidence_ids=[],
                )
            ]
            for diag in tool_diagnostics:
                reject_critiques.append(
                    ReflectionCritique(
                        critique_id=f"cr-{len(reject_critiques) + 1}",
                        category="insufficient_evidence",
                        severity="info",
                        message=diag,
                        affected_target_type="limitations",
                        affected_target_key=None,
                        why_incorrect="Diagnostic d'outil non exploitable.",
                        evidence_ids=[],
                    )
                )
            return ReflectionOutput(
                claim_id=ctx.claim_id,
                decision="rejected",
                justification=reason,
                critiques=reject_critiques,
                corrections=[],
                corrected_output=None,
                rejection_reason=reason,
                confidence=None,
                requires_human_review=True,
                metrics=AgentExecutionMetrics(
                    llm_calls=0,
                    latency_ms=elapsed_ms,
                    context_chars=len(user_content),
                ),
            )

        # Si problèmes d'ingestion non résolus ou preuves uncertain sans constat ambiguous/inconsistent -> evidence_sufficiency
        needs_sufficiency_ambiguity = (
            coverage["has_unresolved_ingestion_issues"]
            or bool(coverage["uncertain_evidence_ids"])
        ) and not any(
            f.outcome in ("ambiguous", "inconsistent") for f in corrected.consistency_findings
        )
        if needs_sufficiency_ambiguity:
            existing_suff = next(
                (f for f in corrected.consistency_findings if f.check == "evidence_sufficiency"),
                None,
            )
            uncertain_ids_all = list(coverage["uncertain_evidence_ids"])
            if coverage["has_unresolved_ingestion_issues"] and uncertain_ids_all:
                suff_msg = (
                    "Problèmes d'ingestion non résolus et preuve(s) de pertinence incertaine : "
                    "revue humaine requise."
                )
            elif coverage["has_unresolved_ingestion_issues"]:
                suff_msg = (
                    " ; ".join(store.consistency.issues)
                    if store.consistency.issues
                    else "Pièce justificative attendue manquante : revue humaine requise."
                )
            else:
                suff_msg = "Preuve(s) de pertinence incertaine nécessitant une revue humaine."

            preserved_excl = (
                [eid for eid in existing_suff.excluded_evidence_ids if eid not in uncertain_ids_all]
                if existing_suff is not None
                else []
            )
            corrected.consistency_findings = [
                f for f in corrected.consistency_findings if f.check != "evidence_sufficiency"
            ]
            corrected.consistency_findings.append(
                ConsistencyFinding(
                    check="evidence_sufficiency",
                    outcome="ambiguous",
                    message=suff_msg,
                    evidence_ids=uncertain_ids_all,
                    excluded_evidence_ids=preserved_excl,
                )
            )
            _add_critique(
                category="insufficient_evidence",
                severity="warning",
                message="Ajout/mise à jour de evidence_sufficiency='ambiguous' pour préserver l'incertitude.",
                why_incorrect=(
                    "Des problèmes d'ingestion ou preuves incertaines ne peuvent pas aboutir à un statut consistent."
                ),
                affected_target_type="consistency_finding",
                affected_target_key="evidence_sufficiency",
                evidence_ids=uncertain_ids_all,
            )

        # 6. Nettoyage de limitations + ajout des diagnostics d'outils / incertitudes (F-06, F-08)
        cleaned_lims = list(
            dict.fromkeys(
                [
                    *(s for s in corrected.limitations if isinstance(s, str) and s.strip()),
                    *(s for s in extra_limitations if isinstance(s, str) and s.strip()),
                ]
            )
        )
        if sorted(cleaned_lims) != sorted(corrected.limitations):
            corrected.limitations = cleaned_lims
            if extra_limitations:
                _add_critique(
                    category="insufficient_evidence",
                    severity="info",
                    message="; ".join(dict.fromkeys(extra_limitations)),
                    why_incorrect=(
                        "Des diagnostics d'outils ou d'incertitude doivent rester observables dans limitations."
                    ),
                    affected_target_type="limitations",
                    affected_target_key=None,
                    evidence_ids=[],
                )
            else:
                _add_critique(
                    category="inconsistent_assessment",
                    severity="info",
                    message="Nettoyage de chaînes vides ou doublons dans limitations.",
                    why_incorrect="limitations ne doit contenir ni chaîne vide ni doublon.",
                    affected_target_type="limitations",
                    affected_target_key=None,
                    evidence_ids=[],
                )

        # 7. Construire les ReflectionCorrection exactes à partir du diff canonique
        actual_diffs = compute_generator_output_diffs(gen, corrected)
        corrections: list[ReflectionCorrection] = []
        for (target_type, operation, target_key, field_name), (orig_val, corr_val) in actual_diffs.items():
            matching = [
                c
                for c in critiques
                if c.affected_target_type == target_type
                and (target_key is None or c.affected_target_key == target_key)
                and c.critique_id is not None
            ]
            linked_cids = [c.critique_id for c in matching if c.critique_id is not None]
            supporting = list(
                dict.fromkeys(eid for c in matching for eid in c.evidence_ids if eid in valid_ids)
            )
            corrections.append(
                ReflectionCorrection(
                    target_type=target_type,
                    operation=operation,
                    target_key=target_key,
                    field_name=field_name,
                    original_value=orig_val,
                    corrected_value=corr_val,
                    reason=matching[0].message,
                    critique_ids=linked_cids,
                    supporting_evidence_ids=supporting,
                )
            )

        elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
        metrics = AgentExecutionMetrics(
            llm_calls=0,
            latency_ms=elapsed_ms,
            context_chars=len(user_content),
        )

        if corrections:
            requires_hr = (
                any(f.outcome == "ambiguous" for f in corrected.consistency_findings)
                or bool(coverage["uncertain_evidence_ids"])
            )
            output = ReflectionOutput(
                claim_id=ctx.claim_id,
                decision="corrected",
                justification=f"{len(corrections)} correction(s) traçable(s) appliquée(s) par le ReflectionAgent.",
                critiques=critiques,
                corrections=corrections,
                corrected_output=corrected,
                rejection_reason=None,
                confidence=None,
                requires_human_review=requires_hr,
                metrics=metrics,
            )
        else:
            requires_hr = (
                any(f.outcome == "ambiguous" for f in gen.consistency_findings)
                or bool(coverage["uncertain_evidence_ids"])
            )
            output = ReflectionOutput(
                claim_id=ctx.claim_id,
                decision="approved",
                justification="Analyse initiale cohérente et étayée par les preuves et outils.",
                critiques=[],
                corrections=[],
                corrected_output=None,
                rejection_reason=None,
                confidence=None,
                requires_human_review=requires_hr,
                metrics=metrics,
            )

        # Étape 3 : Post-validation déterministe
        self._post_validate(original=gen, reflection=output, store=store, context=ctx)
        return output

    def _run_llm(
        self,
        reflection_input: ReflectionInput,
        *,
        gen: GeneratorOutput,
        store: EvidenceStore,
        t_start: float,
    ) -> ReflectionOutput:
        assert self._backend is not None
        ctx = reflection_input.context
        user_content = serialize_reflection_context(reflection_input)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": REFLECTION_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]

        llm_calls = 0
        validation_retries = 0
        prompt_tokens = 0
        completion_tokens = 0
        has_tokens = False
        http_429_count = 0
        rate_limit_retries = 0

        while True:
            # Les erreurs LLMProviderError se propagent explicitement sans masquage
            response = self._backend.complete(messages, [])
            llm_calls += 1
            http_429_count += response.http_429_count
            rate_limit_retries += response.retry_count
            if response.prompt_tokens is not None:
                prompt_tokens += response.prompt_tokens
                has_tokens = True
            if response.completion_tokens is not None:
                completion_tokens += response.completion_tokens
                has_tokens = True

            if response.tool_calls:
                raise AgentOutputValidationError(
                    "extraction_failed",
                    "ReflectionAgent ne doit jamais appeler ou ré-exécuter les outils Python.",
                    source_ref=ctx.claim_id,
                )
            if response.content is None:
                raise AgentOutputValidationError(
                    "extraction_failed",
                    "Réponse vide du ReflectionAgent.",
                    source_ref=ctx.claim_id,
                )

            try:
                parsed = json.loads(_strip_markdown_json_fence(response.content))
                if not isinstance(parsed, dict):
                    raise ValueError("La sortie ReflectionAgent doit être un objet JSON.")
                if "claim_id" in parsed and parsed["claim_id"] != ctx.claim_id:
                    raise AgentOutputValidationError(
                        "invalid_input",
                        f"claim_id incohérent : {parsed['claim_id']!r} != {ctx.claim_id!r}.",
                        source_ref=ctx.claim_id,
                    )
                parsed.setdefault("claim_id", ctx.claim_id)
                parsed.pop("metrics", None)
                output = ReflectionOutput.model_validate(parsed)

                # Étape 3 : Post-validation déterministe complète (bijection, citations, règles métier)
                self._post_validate(original=gen, reflection=output, store=store, context=ctx)

                elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
                return output.model_copy(
                    update={
                        "metrics": AgentExecutionMetrics(
                            llm_calls=llm_calls,
                            prompt_tokens=prompt_tokens if has_tokens else None,
                            completion_tokens=completion_tokens if has_tokens else None,
                            latency_ms=elapsed_ms,
                            http_429_count=http_429_count,
                            rate_limit_retries=rate_limit_retries,
                            validation_retries=validation_retries,
                            context_chars=len(user_content),
                        )
                    }
                )
            except (json.JSONDecodeError, ValueError, ValidationError, AgentOutputValidationError) as exc:
                if validation_retries >= self._config.max_validation_retries:
                    if isinstance(exc, AgentOutputValidationError):
                        raise
                    raise AgentOutputValidationError(
                        "extraction_failed",
                        f"Sortie ReflectionAgent invalide : {exc}",
                        source_ref=ctx.claim_id,
                    ) from exc
                validation_retries += 1
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Sortie JSON invalide ({exc}). Corrige uniquement le JSON pour "
                            "respecter le schéma ReflectionOutput et la bijection exacte des corrections."
                        ),
                    }
                )
