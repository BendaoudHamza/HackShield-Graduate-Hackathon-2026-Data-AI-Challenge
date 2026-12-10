"""Deterministic cross-modal Consistency Auditor over EvidenceStore items."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from vericlaim.schemas.claim_input import ErrorState
from vericlaim.schemas.evidence_store import (
    ConsistencyAssessment,
    ConsistencyStatus,
    EvidenceItem,
    SourceType,
)


@dataclass(slots=True)
class AuditContext:
    """Structured diagnostic signals passed from ConsistencyAuditor to FraudScorer."""

    assessment: ConsistencyAssessment
    excluded_by_policy: bool = False
    exclusion_reason: str | None = None
    out_of_policy_period: bool = False
    missing_repair_estimate: bool = False
    missing_damage_evidence: bool = False
    no_damage_visible_on_images: bool = False
    requires_vision_confirmation: bool = False
    estimate_predates_incident: bool = False
    estimate_predates_days: int = 0
    amount_mismatch_ratio: float = 0.0
    amount_underclaim_gap: bool = False
    severity_narrative_mismatch: bool = False
    zone_mismatch: bool = False
    duplicate_image_reuse: bool = False
    duplicate_image_claims: list[str] = field(default_factory=list)
    weak_vision_only: bool = False
    area_amount_discrepancy: bool = False
    image_exif_predates_incident: bool = False
    audio_date_mismatch: bool = False
    audio_amount_mismatch: bool = False
    audio_zone_mismatch: bool = False
    prompt_injection_detected: bool = False
    specialist_errors: list[str] = field(default_factory=list)


def _extract_attr(evidences: list[EvidenceItem], key: str) -> Any:
    for item in evidences:
        if key in item.attributes and item.attributes[key] is not None:
            return item.attributes[key]
    return None


def _parse_iso(date_str: str | None) -> date | None:
    if not date_str:
        return None
    try:
        return date.fromisoformat(date_str)
    except ValueError:
        return None


def _zone_side(zone_text: str) -> str | None:
    low = zone_text.lower()
    if any(w in low for w in ("gauche", "left", "portiere")):
        return "left"
    if any(w in low for w in ("droite", "right")):
        return "right"
    if any(w in low for w in ("avant", "front", "pare-chocs")):
        return "front"
    if any(w in low for w in ("arriere", "rear")):
        return "rear"
    return None


class ConsistencyAuditor:
    """Cross-checks form, policy, image, and document evidences deterministically."""

    def audit(
        self,
        evidences: list[EvidenceItem],
        *,
        error_states: list[ErrorState] | None = None,
    ) -> AuditContext:
        """Audit all extracted evidences and return deterministic consistency & risk signals."""
        errs = error_states or []
        issues: list[str] = []

        incident_date_str = _extract_attr(evidences, "incident_date")
        incident_type = str(_extract_attr(evidences, "incident_type") or "collision")
        description = str(_extract_attr(evidences, "description") or "").lower()
        declared_amount = _extract_attr(evidences, "declared_amount_eur")
        coverage = _extract_attr(evidences, "coverage") or []
        policy_active = _extract_attr(evidences, "policy_active_on_incident_date")

        pdf_items = [e for e in evidences if e.source_type == SourceType.PDF]
        image_items = [e for e in evidences if e.source_type == SourceType.IMAGE]
        audio_items = [e for e in evidences if e.source_type == SourceType.AUDIO]

        estimate_amount = _extract_attr(pdf_items, "amount_eur")
        estimate_date_str = _extract_attr(pdf_items, "estimate_date")
        estimate_zone = _extract_attr(pdf_items, "damaged_zone")
        prompt_injection = any(
            bool(e.attributes.get("prompt_injection_detected")) for e in (*pdf_items, *audio_items)
        )

        # 1. Pre-payout Policy Exclusion Gate (Clause C-02 / uncovered peril)
        coverage_list = [str(c) for c in coverage] if isinstance(coverage, list) else []
        excluded_by_policy = False
        exclusion_reason: str | None = None
        if incident_type == "mechanical_failure" and "collision_damage" not in coverage_list:
            excluded_by_policy = True
            exclusion_reason = (
                "Panne mecanique sans collision exclue de la garantie (Clause C-02) "
                "et police sans garantie collision_damage."
            )
        elif incident_type == "mechanical_failure":
            excluded_by_policy = True
            exclusion_reason = "Panne mecanique sans collision exclue par la Clause C-02."
        elif incident_type == "collision" and "collision_damage" not in coverage_list:
            excluded_by_policy = True
            exclusion_reason = "La police ne couvre pas la garantie dommages collision."

        if policy_active is False:
            issues.append(
                f"La date du sinistre ({incident_date_str}) est en dehors de la "
                "periode de validite de la police."
            )

        # 2. Specialist / quality error states
        specialist_errors: list[str] = []
        if (
            ErrorState.LOW_QUALITY in errs
            or ErrorState.EXTRACTION_FAILED in errs
            or ErrorState.INVALID_INPUT in errs
        ):
            specialist_errors.append(
                "Une ou plusieurs pieces sont manquantes, illisibles ou de qualite insuffisante."
            )
            issues.extend(specialist_errors)

        if prompt_injection:
            issues.append("Tentative d'injection d'instructions detectee dans une piece jointe.")

        # 3. Missing evidence checks (Clause C-03)
        missing_repair_estimate = estimate_amount is None
        damaged_images = [e for e in image_items if e.attributes.get("damage_detected") is True]
        clear_images = [e for e in image_items if e.attributes.get("damage_detected") is False]
        undetermined_images = [
            e for e in image_items if e.attributes.get("damage_detected") is None
        ]
        weak_vision_only = bool(damaged_images) and all(
            e.attributes.get("support_tier") == "weak" for e in damaged_images
        )
        requires_vision = any(
            bool(e.attributes.get("requires_vision_confirmation")) for e in image_items
        ) or bool(undetermined_images)
        no_damage_visible = (
            bool(image_items)
            and not damaged_images
            and bool(clear_images)
            and not undetermined_images
        )
        missing_damage_evidence = (
            not damaged_images and not undetermined_images and missing_repair_estimate
        )

        if not excluded_by_policy:
            if missing_repair_estimate:
                issues.append("Devis de reparation manquant pour justifier le montant demande.")
            if not image_items:
                issues.append("Aucune preuve photographique de dommage fournie.")
            elif no_damage_visible:
                issues.append(
                    "Les images fournies ne montrent aucun dommage notable "
                    "malgre le sinistre declare."
                )
            elif undetermined_images and not damaged_images:
                issues.append(
                    "Presence de dommage indeterminee sur image(s) sans Vision LLM ; "
                    "confirmation visuelle humaine requise."
                )
            elif weak_vision_only:
                issues.append(
                    "Dommage visuel faible ou classe fragile uniquement ; "
                    "confirmation visuelle humaine requise (Clause C-03)."
                )

        # 4. Cross-modal temporal, amount, and zone checks (suppressed when peril is excluded)
        estimate_predates_incident = False
        estimate_predates_days = 0
        amount_mismatch_ratio = 0.0
        amount_underclaim_gap = False
        severity_narrative_mismatch = False
        zone_mismatch = False
        duplicate_image_reuse = False
        duplicate_claims_set: set[str] = set()
        area_amount_discrepancy = False
        image_exif_predates_incident = False
        audio_date_mismatch = False
        audio_amount_mismatch = False
        audio_zone_mismatch = False

        if not excluded_by_policy:
            inc_dt = _parse_iso(str(incident_date_str) if incident_date_str else None)
            est_dt = _parse_iso(str(estimate_date_str) if estimate_date_str else None)
            if inc_dt and est_dt and est_dt < inc_dt:
                estimate_predates_incident = True
                estimate_predates_days = (inc_dt - est_dt).days
                issues.append(
                    f"Contradiction temporelle : le devis ({est_dt.isoformat()}) est anterieur "
                    f"de {estimate_predates_days}j a la date du sinistre declaree "
                    f"({inc_dt.isoformat()})."
                )

            # Image EXIF capture date vs incident date
            for img_ev in image_items:
                exif_dt = _parse_iso(
                    str(img_ev.attributes["exif_date"])
                    if img_ev.attributes.get("exif_date")
                    else None
                )
                if inc_dt and exif_dt and exif_dt < inc_dt:
                    image_exif_predates_incident = True
                    issues.append(
                        f"Contradiction EXIF ({img_ev.evidence_id}) : photo prise le "
                        f"{exif_dt.isoformat()} avant le sinistre ({inc_dt.isoformat()})."
                    )

            # Audio declaration cross-modal checks
            for aud_ev in audio_items:
                aud_date = aud_ev.attributes.get("claimed_incident_date")
                if aud_date and incident_date_str and str(aud_date) != str(incident_date_str):
                    audio_date_mismatch = True
                    issues.append(
                        f"Divergence audio ({aud_ev.evidence_id}) : date vocale {aud_date} "
                        f"differente du formulaire ({incident_date_str})."
                    )
                aud_amt = aud_ev.attributes.get("claimed_amount_eur")
                if isinstance(aud_amt, (int, float)) and isinstance(declared_amount, (int, float)):
                    ref_amt = max(float(declared_amount), 1.0)
                    if abs(float(aud_amt) - float(declared_amount)) / ref_amt > 0.25:
                        audio_amount_mismatch = True
                        issues.append(
                            f"Divergence audio ({aud_ev.evidence_id}) : {float(aud_amt):.0f} EUR "
                            f"annonces contre {float(declared_amount):.0f} EUR declares."
                        )
                aud_zone = aud_ev.attributes.get("claimed_zone")
                if aud_zone and damaged_images:
                    aud_side = _zone_side(str(aud_zone))
                    img_sides_raw = [
                        _zone_side(str(e.attributes.get("zone", "")))
                        for e in damaged_images
                        if e.attributes.get("zone") not in {None, "undetermined", "vehicule"}
                    ]
                    valid_img_sides = {s for s in img_sides_raw if s is not None}
                    if aud_side and valid_img_sides and aud_side not in valid_img_sides:
                        audio_zone_mismatch = True
                        issues.append(
                            f"Divergence audio/image : zone vocale ({aud_zone}) "
                            f"differente des photos ({sorted(valid_img_sides)})."
                        )

            if isinstance(declared_amount, (int, float)) and isinstance(
                estimate_amount, (int, float)
            ):
                est_val = float(estimate_amount)
                dec_val = float(declared_amount)
                if dec_val >= est_val:
                    base = max(est_val, 1.0)
                    amount_mismatch_ratio = (dec_val - est_val) / base
                    if amount_mismatch_ratio > 0.25:
                        issues.append(
                            f"Ecart majeur de montant (surdeclaration) : {dec_val:.0f} EUR "
                            f"declares contre {est_val:.0f} EUR sur le devis."
                        )
                else:
                    under_ratio = (est_val - dec_val) / max(est_val, 1.0)
                    if dec_val > 0 and under_ratio > 0.35:
                        amount_underclaim_gap = True
                        issues.append(
                            f"Ecart a verifier : montant initialement declare ({dec_val:.0f} EUR) "
                            f"inferieur au devis garage ({est_val:.0f} EUR)."
                        )

            # Narrative severity vs image severity
            is_major_claim = (
                "major" in description
                or "majeur" in description
                or "overnight" in description
                or (isinstance(declared_amount, (int, float)) and float(declared_amount) >= 6000.0)
            )
            if is_major_claim and damaged_images:
                severities = {str(e.attributes.get("severity", "")) for e in damaged_images}
                if severities.issubset({"minor", "moderate"}):
                    severity_narrative_mismatch = True
                    issues.append(
                        "Divergence gravite : dommage majeur declare "
                        "face a un dommage visuel modere."
                    )

            # Zone consistency when both image zone and estimate zone are known
            if estimate_zone and damaged_images:
                est_side = _zone_side(str(estimate_zone))
                raw_sides = [
                    _zone_side(str(e.attributes.get("zone", "")))
                    for e in damaged_images
                    if e.attributes.get("zone") not in {None, "undetermined", "vehicule"}
                ]
                img_sides = {s for s in raw_sides if s is not None}
                if est_side and img_sides and est_side not in img_sides:
                    zone_mismatch = True
                    issues.append(
                        f"Zone incoherente entre l'image ({sorted(img_sides)}) "
                        f"et le devis ({estimate_zone})."
                    )

            # Cross-claim or duplicate-photo reuse audit via SHA-256 / pHash
            for img_ev in image_items:
                dup_claims = img_ev.attributes.get("duplicate_of_claim_ids")
                if isinstance(dup_claims, list) and dup_claims:
                    duplicate_image_reuse = True
                    for cid in dup_claims:
                        duplicate_claims_set.add(str(cid))
                    issues.append(
                        f"Reutilisation d'image suspectee ({img_ev.evidence_id}) : empreinte "
                        f"perceptuelle similaire detectee dans {', '.join(map(str, dup_claims))}."
                    )

            # Segmentation pixel-mask area vs claimed amount proportionality check
            ref_claim_eur = max(
                float(estimate_amount) if isinstance(estimate_amount, (int, float)) else 0.0,
                float(declared_amount) if isinstance(declared_amount, (int, float)) else 0.0,
            )
            seg_area_imgs = [
                e
                for e in damaged_images
                if isinstance(e.attributes.get("total_damage_area_pct"), (int, float))
            ]
            if ref_claim_eur >= 4000.0 and seg_area_imgs:
                max_area_pct = max(
                    float(e.attributes["total_damage_area_pct"]) for e in seg_area_imgs
                )
                all_classes = {
                    str(cls_name)
                    for e in seg_area_imgs
                    for cls_name in (e.attributes.get("damage_classes") or [])
                }
                if max_area_pct < 2.0 and all_classes.issubset({"scratch", "dent"}):
                    area_amount_discrepancy = True
                    issues.append(
                        f"Disproportion surface/montant : surface masquee totale "
                        f"{max_area_pct:.2f}% ({', '.join(sorted(all_classes))}) pour un "
                        f"montant de {ref_claim_eur:.0f} EUR."
                    )

        # Determine final ConsistencyStatus (bare out_of_policy_period is contractual, not fraud)
        has_contradiction = (
            estimate_predates_incident
            or amount_mismatch_ratio > 0.25
            or zone_mismatch
            or duplicate_image_reuse
            or image_exif_predates_incident
            or audio_date_mismatch
            or audio_amount_mismatch
            or audio_zone_mismatch
            or prompt_injection
        )
        has_ambiguity = (
            bool(specialist_errors)
            or (
                not excluded_by_policy
                and (missing_repair_estimate or no_damage_visible or amount_underclaim_gap)
            )
            or requires_vision
        )

        if has_contradiction:
            status = ConsistencyStatus.INCONSISTENT
        elif has_ambiguity:
            status = ConsistencyStatus.AMBIGUOUS
        else:
            status = ConsistencyStatus.CONSISTENT

        return AuditContext(
            assessment=ConsistencyAssessment(status=status, issues=issues),
            excluded_by_policy=excluded_by_policy,
            exclusion_reason=exclusion_reason,
            out_of_policy_period=(policy_active is False),
            missing_repair_estimate=missing_repair_estimate,
            missing_damage_evidence=missing_damage_evidence,
            no_damage_visible_on_images=no_damage_visible,
            requires_vision_confirmation=requires_vision,
            estimate_predates_incident=estimate_predates_incident,
            estimate_predates_days=estimate_predates_days,
            amount_mismatch_ratio=round(amount_mismatch_ratio, 3),
            amount_underclaim_gap=amount_underclaim_gap,
            severity_narrative_mismatch=severity_narrative_mismatch,
            zone_mismatch=zone_mismatch,
            duplicate_image_reuse=duplicate_image_reuse,
            duplicate_image_claims=sorted(duplicate_claims_set),
            weak_vision_only=weak_vision_only,
            area_amount_discrepancy=area_amount_discrepancy,
            image_exif_predates_incident=image_exif_predates_incident,
            audio_date_mismatch=audio_date_mismatch,
            audio_amount_mismatch=audio_amount_mismatch,
            audio_zone_mismatch=audio_zone_mismatch,
            prompt_injection_detected=prompt_injection,
            specialist_errors=specialist_errors,
        )
