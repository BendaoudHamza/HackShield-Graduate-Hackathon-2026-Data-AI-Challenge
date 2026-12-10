"""Analyseur déterministe de cohérence inter-sources à partir des preuves pertinentes."""

import re
from datetime import date

from vericlaim.analysis.relevance import classify_evidence_relevance, normalize_text
from vericlaim.schemas.analysis import (
    ConsistencyAnalysisResult,
    ConsistencyFinding,
    EvidenceRelevance,
    IncidentCategory,
)
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    ConsistencyStatus,
    Evidence,
    EvidenceStore,
)

AMOUNT_INCONSISTENT_RELATIVE_DIFF = 0.50
AMOUNT_AMBIGUOUS_RELATIVE_DIFF = 0.20

_LEFT_RE = re.compile(r"\b(gauche|left|cote\s+conducteur|conducteur)\b")
_RIGHT_RE = re.compile(r"\b(droite?|right)\b")
_LATERAL_RE = re.compile(r"\b(laterale?|flanc|portieres?|portes?|ailes?)\b")
_REAR_RE = re.compile(r"\b(arriere|rear|coffre|hayon)\b")
_FRONTAL_RE = re.compile(r"\b(pare-chocs\s+avant|front\s+impact|front\s+bumper|capot|hood|calandre|choc\s+avant|choc\s+frontal)\b")
_FRONT_WORD_RE = re.compile(r"\b(avant|front)\b")
_ROOF_RE = re.compile(r"\b(toit|roof)\b")


def extract_spatial_zones(text: str) -> set[str]:
    """Extrait les zones spatiales normalisées sans confondre 'aile avant gauche' avec un choc frontal."""
    norm = normalize_text(text)
    zones: set[str] = set()
    if _LEFT_RE.search(norm):
        zones.add("left")
    if _RIGHT_RE.search(norm):
        zones.add("right")
    if _LATERAL_RE.search(norm):
        zones.add("lateral")
    if _REAR_RE.search(norm):
        zones.add("rear")
    if _ROOF_RE.search(norm):
        zones.add("roof")
    if _FRONTAL_RE.search(norm):
        zones.add("front")
    elif _FRONT_WORD_RE.search(norm) and not (zones & {"left", "right", "lateral"}):
        zones.add("front")
    return zones


_extract_spatial_zones = extract_spatial_zones


def zones_conflict(zones_a: set[str], zones_b: set[str]) -> bool:
    if not zones_a or not zones_b:
        return False
    if ("left" in zones_a and "right" in zones_b) or ("right" in zones_a and "left" in zones_b):
        return True
    if ("front" in zones_a and "rear" in zones_b) or ("rear" in zones_a and "front" in zones_b):
        return True
    if zones_a & zones_b:
        return False
    if ("rear" in zones_a and "lateral" in zones_b) or ("lateral" in zones_a and "rear" in zones_b):
        return True
    if ("front" in zones_a and "lateral" in zones_b) or ("lateral" in zones_a and "front" in zones_b):
        return True
    return False


_zones_conflict = zones_conflict


def _find_attr(evidences: list[Evidence], source_type: str, key: str) -> Evidence | None:
    for ev in evidences:
        if ev.source_type == source_type and key in ev.attributes:
            return ev
    return None


def _excluded_pdfs(
    store: EvidenceStore, rel_map: dict[str, EvidenceRelevance], attr: str | None = None
) -> list[str]:
    return [
        ev.evidence_id
        for ev in store.evidences
        if ev.source_type == "pdf"
        and rel_map[ev.evidence_id].status != "relevant"
        and (attr is None or attr in ev.attributes)
    ]


def _check_dates(
    relevant: list[Evidence], store: EvidenceStore, rel_map: dict[str, EvidenceRelevance]
) -> ConsistencyFinding:
    inc_ev = _find_attr(relevant, "form", "incident_date")
    est_ev = _find_attr(relevant, "pdf", "estimate_date")
    excluded = _excluded_pdfs(store, rel_map, "estimate_date")

    if inc_ev is None or est_ev is None:
        return ConsistencyFinding(
            check="incident_vs_document_date",
            outcome="skipped",
            message=(
                "Comparaison des dates non appliquée : aucun devis pertinent disponible."
                if excluded
                else "Comparaison des dates ignorée : date du sinistre ou du devis absente."
            ),
            excluded_evidence_ids=excluded,
        )

    inc_date = date.fromisoformat(str(inc_ev.attributes["incident_date"]))
    est_date = date.fromisoformat(str(est_ev.attributes["estimate_date"]))
    ids = [inc_ev.evidence_id, est_ev.evidence_id]
    if est_date < inc_date:
        return ConsistencyFinding(
            check="incident_vs_document_date",
            outcome="inconsistent",
            message=(
                f"Contradiction temporelle : le devis ({est_date.isoformat()}) est antérieur "
                f"à la date de sinistre déclarée ({inc_date.isoformat()})."
            ),
            evidence_ids=ids,
        )
    return ConsistencyFinding(
        check="incident_vs_document_date",
        outcome="consistent",
        message=(
            f"Dates cohérentes : devis du {est_date.isoformat()} postérieur ou égal "
            f"au sinistre du {inc_date.isoformat()}."
        ),
        evidence_ids=ids,
    )


def _check_amounts(
    relevant: list[Evidence], store: EvidenceStore, rel_map: dict[str, EvidenceRelevance]
) -> ConsistencyFinding:
    decl_ev = _find_attr(relevant, "form", "declared_amount_eur")
    est_ev = _find_attr(relevant, "pdf", "amount_eur")
    excluded = _excluded_pdfs(store, rel_map, "amount_eur")

    if decl_ev is None or est_ev is None:
        return ConsistencyFinding(
            check="declared_vs_estimate_amount",
            outcome="skipped",
            message=(
                "Comparaison des montants non appliquée : aucun devis pertinent disponible."
                if excluded
                else "Comparaison des montants ignorée : montant déclaré ou devis absent."
            ),
            excluded_evidence_ids=excluded,
        )

    declared = float(decl_ev.attributes["declared_amount_eur"])
    estimated = float(est_ev.attributes["amount_eur"])
    ids = [decl_ev.evidence_id, est_ev.evidence_id]
    if estimated <= 0:
        return ConsistencyFinding(
            check="declared_vs_estimate_amount",
            outcome="ambiguous",
            message="Montant du devis nul ou invalide pour la comparaison.",
            evidence_ids=ids,
        )

    rel_diff = abs(declared - estimated) / estimated
    if rel_diff >= AMOUNT_INCONSISTENT_RELATIVE_DIFF:
        return ConsistencyFinding(
            check="declared_vs_estimate_amount",
            outcome="inconsistent",
            message=(
                f"Écart majeur de montant : {declared:g} EUR déclarés contre {estimated:g} EUR "
                f"sur le devis (écart de {rel_diff * 100:.0f} %)."
            ),
            evidence_ids=ids,
        )
    if rel_diff >= AMOUNT_AMBIGUOUS_RELATIVE_DIFF:
        return ConsistencyFinding(
            check="declared_vs_estimate_amount",
            outcome="ambiguous",
            message=(
                f"Écart modéré de montant : {declared:g} EUR déclarés contre {estimated:g} EUR "
                f"sur le devis (écart de {rel_diff * 100:.0f} %)."
            ),
            evidence_ids=ids,
        )
    return ConsistencyFinding(
        check="declared_vs_estimate_amount",
        outcome="consistent",
        message=f"Montants cohérents : {declared:g} EUR déclarés et {estimated:g} EUR au devis.",
        evidence_ids=ids,
    )


def _check_description_vs_estimate(
    relevant: list[Evidence], store: EvidenceStore, rel_map: dict[str, EvidenceRelevance]
) -> ConsistencyFinding:
    desc_ev = _find_attr(relevant, "form", "description")
    zone_ev = _find_attr(relevant, "pdf", "damaged_zone")
    excluded = _excluded_pdfs(store, rel_map, "damaged_zone")

    if desc_ev is None or zone_ev is None:
        return ConsistencyFinding(
            check="incident_vs_estimate_damage",
            outcome="skipped",
            message=(
                "Comparaison description/devis non appliquée : aucun devis pertinent disponible."
                if excluded
                else "Comparaison description/devis ignorée : description ou zone de devis absente."
            ),
            excluded_evidence_ids=excluded,
        )

    desc_zones = _extract_spatial_zones(str(desc_ev.attributes["description"]))
    est_zones = _extract_spatial_zones(str(zone_ev.attributes["damaged_zone"]))
    ids = [desc_ev.evidence_id, zone_ev.evidence_id]

    if _zones_conflict(desc_zones, est_zones):
        return ConsistencyFinding(
            check="incident_vs_estimate_damage",
            outcome="inconsistent",
            message=(
                f"Zone déclarée incompatible avec la zone du devis "
                f"({zone_ev.attributes['damaged_zone']})."
            ),
            evidence_ids=ids,
        )
    return ConsistencyFinding(
        check="incident_vs_estimate_damage",
        outcome="consistent",
        message="La description des dommages déclarés est compatible avec le devis pertinent.",
        evidence_ids=ids,
    )


def _check_visual_consistency(
    relevant: list[Evidence], store: EvidenceStore, rel_map: dict[str, EvidenceRelevance]
) -> ConsistencyFinding:
    desc_ev = _find_attr(relevant, "form", "description")
    zone_ev = _find_attr(relevant, "pdf", "damaged_zone")
    images = [e for e in relevant if e.source_type == "image"]
    excluded = [
        e.evidence_id
        for e in store.evidences
        if e.source_type == "image" and rel_map[e.evidence_id].status != "relevant"
    ]

    if not images:
        return ConsistencyFinding(
            check="declared_vs_visual_damage",
            outcome="skipped",
            message="Aucune image pertinente disponible pour le contrôle visuel.",
            excluded_evidence_ids=excluded,
        )

    ambiguous_imgs = [e for e in images if e.attributes.get("damage_detected") is None]
    damaged_imgs = [e for e in images if e.attributes.get("damage_detected") is True]
    clear_imgs = [e for e in images if e.attributes.get("damage_detected") is False]
    ids = ([desc_ev.evidence_id] if desc_ev else []) + ([zone_ev.evidence_id] if zone_ev else []) + [e.evidence_id for e in images]

    if ambiguous_imgs and not damaged_imgs:
        return ConsistencyFinding(
            check="declared_vs_visual_damage",
            outcome="ambiguous",
            message="Analyse visuelle ambiguë : une revue humaine est nécessaire.",
            evidence_ids=ids,
        )

    desc_zones = _extract_spatial_zones(str(desc_ev.attributes["description"])) if desc_ev else set()
    est_zones = _extract_spatial_zones(str(zone_ev.attributes["damaged_zone"])) if zone_ev else set()

    if damaged_imgs:
        damaged_zones = [
            _extract_spatial_zones(str(e.attributes.get("zone", ""))) for e in damaged_imgs
        ]
        if desc_zones and all(_zones_conflict(desc_zones, dz) for dz in damaged_zones):
            return ConsistencyFinding(
                check="declared_vs_visual_damage",
                outcome="inconsistent",
                message="La zone endommagée sur l'image contredit la zone déclarée dans le sinistre.",
                evidence_ids=ids,
            )
        if est_zones and all(_zones_conflict(est_zones, dz) for dz in damaged_zones):
            return ConsistencyFinding(
                check="declared_vs_visual_damage",
                outcome="inconsistent",
                message="La zone endommagée sur l'image contredit la zone indiquée sur le devis.",
                evidence_ids=ids,
            )
        return ConsistencyFinding(
            check="declared_vs_visual_damage",
            outcome="consistent",
            message="Les éléments visuels confirment un dommage cohérent avec la déclaration.",
            evidence_ids=ids,
        )

    # Aucune image ne montre de dommage visible (toutes à damage_detected=False)
    matching_clear = [
        e for e in clear_imgs if desc_zones & _extract_spatial_zones(str(e.attributes.get("zone", "")))
    ]
    if matching_clear:
        return ConsistencyFinding(
            check="declared_vs_visual_damage",
            outcome="ambiguous",
            message=(
                "L'image de la zone déclarée ne montre pas de dommage visible ; "
                "vérification humaine requise (absence de dommage visible non assimilée à une fraude)."
            ),
            evidence_ids=ids,
        )
    return ConsistencyFinding(
        check="declared_vs_visual_damage",
        outcome="ambiguous",
        message="Aucune des images fournies ne montre de dommage sur la zone déclarée ; revue humaine requise.",
        evidence_ids=ids,
    )


def _check_sufficiency(
    store: EvidenceStore,
    category: IncidentCategory,
    rel_map: dict[str, EvidenceRelevance],
) -> ConsistencyFinding:
    """Distingue insuffisance réelle (ambiguous), exclusion not_applicable (skipped) et suffisance (consistent)."""
    has_any_pdf = any(e.source_type == "pdf" for e in store.evidences)
    has_relevant_pdf = any(
        e.source_type == "pdf" and rel_map[e.evidence_id].status == "relevant"
        for e in store.evidences
    )
    uncertain_ids = [
        e.evidence_id
        for e in store.evidences
        if rel_map[e.evidence_id].status == "uncertain"
    ]
    missing_issues = [
        issue
        for issue in store.consistency.issues
        if "Missing referenced attachment" in issue or "No repair estimate" in issue
    ]

    if not has_any_pdf and category == "collision":
        return ConsistencyFinding(
            check="evidence_sufficiency",
            outcome="ambiguous",
            message=(
                "Absence de devis de réparation pour une collision déclarée : "
                "problème de suffisance des preuves nécessitant une revue humaine, et non une preuve de fraude."
            ),
        )
    if missing_issues:
        return ConsistencyFinding(
            check="evidence_sufficiency",
            outcome="ambiguous",
            message=" ; ".join(missing_issues),
        )
    if has_any_pdf and not has_relevant_pdf:
        excluded = _excluded_pdfs(store, rel_map)
        return ConsistencyFinding(
            check="evidence_sufficiency",
            outcome="skipped",
            message=(
                "Devis présent mais classé non pertinent ou incertain : "
                "aucune contradiction croisée générée sur ce document."
            ),
            excluded_evidence_ids=excluded,
        )
    if uncertain_ids:
        return ConsistencyFinding(
            check="evidence_sufficiency",
            outcome="skipped",
            message="Certaines preuves ont une pertinence incertaine ; aucune contradiction automatique n'est levée.",
            excluded_evidence_ids=uncertain_ids,
        )
    return ConsistencyFinding(
        check="evidence_sufficiency",
        outcome="consistent",
        message="Les preuves attendues pour l'analyse de cohérence sont disponibles.",
    )


def analyze_evidence_consistency(store: EvidenceStore) -> ConsistencyAnalysisResult:
    """Évalue la pertinence des preuves puis contrôle la cohérence des seules preuves pertinentes.

    Toutes les preuves d'origine sont conservées dans l'EvidenceStore avec leur provenance.
    Le champ `fraud` est conservé inchangé (aucun calcul de fraude à ce stade).
    """
    category, relevance_list = classify_evidence_relevance(store)
    rel_map = {item.evidence_id: item for item in relevance_list}

    annotated_evidences = [
        ev.model_copy(
            update={
                "attributes": {
                    **ev.attributes,
                    "relevance_status": rel_map[ev.evidence_id].status,
                    "relevance_reason": rel_map[ev.evidence_id].reason,
                }
            }
        )
        for ev in store.evidences
    ]
    relevant_evidences = [
        ev for ev in annotated_evidences if rel_map[ev.evidence_id].status == "relevant"
    ]

    findings = [
        _check_dates(relevant_evidences, store, rel_map),
        _check_amounts(relevant_evidences, store, rel_map),
        _check_description_vs_estimate(relevant_evidences, store, rel_map),
        _check_visual_consistency(relevant_evidences, store, rel_map),
        _check_sufficiency(store, category, rel_map),
    ]

    status: ConsistencyStatus
    if any(f.outcome == "inconsistent" for f in findings):
        status = "inconsistent"
    elif any(f.outcome == "ambiguous" for f in findings):
        status = "ambiguous"
    else:
        status = "consistent"

    issues: list[str] = []
    for f in findings:
        if f.outcome in ("inconsistent", "ambiguous") and f.message not in issues:
            issues.append(f.message)

    updated_store = EvidenceStore(
        claim_id=store.claim_id,
        domain=store.domain,
        evidences=annotated_evidences,
        fraud=store.fraud,
        consistency=ConsistencyReport(status=status, issues=issues),
    )

    return ConsistencyAnalysisResult(
        claim_id=store.claim_id,
        incident_category=category,
        relevance=relevance_list,
        findings=findings,
        evidence_store=updated_store,
    )
