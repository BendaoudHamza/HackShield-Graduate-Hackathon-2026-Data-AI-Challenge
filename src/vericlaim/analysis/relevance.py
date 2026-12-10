"""Classifieur déterministe de pertinence des preuves à partir d'un EvidenceStore."""

import re
import unicodedata
from typing import Any

from vericlaim.schemas.analysis import (
    EvidenceDomain,
    EvidenceRelevance,
    IncidentCategory,
    RelevanceStatus,
)
from vericlaim.schemas.evidence import Evidence, EvidenceStore

_NEGATED_COLLISION_RE = re.compile(
    r"\b(without\s+a?\s*collision|sans\s+collision|no\s+collision|hors\s+collision)\b"
)
_MECHANICAL_TYPES = {"mechanical_failure", "panne_mecanique", "mechanical"}
_COLLISION_TYPES = {"collision", "impact", "choc", "accrochage"}
_MECHANICAL_KEYWORDS_RE = re.compile(
    r"\b(engine\s+failure|panne\s+moteur|panne\s+mecanique|mechanical\s+failure|"
    r"moteur|engine|transmission|boite\s+de\s+vitesses|embrayage|clutch|"
    r"alternateur|turbo|culasse|courroie|radiateur|injecteur|demarrage|echappement)\b"
)
_COLLISION_KEYWORDS_RE = re.compile(
    r"\b(collision|chocs?|impacts?|accrochages?|stationnement|parking|"
    r"heurte|rayures?|enfoncements?|laterale?|frontal|pare-chocs|portieres?|portes?|"
    r"ailes?|major\s+damage|dommages?|degats?|endommagee?s?|conducteur)\b"
)
_BODYWORK_RE = re.compile(
    r"\b(ailes?|portieres?|portes?|pare-chocs|bumper|fender|door|capot|hood|"
    r"carrosserie|toit|roof|coffre|hayon|lateral|flanc|calandre|phare|"
    r"retroviseur|vitre)\b"
)


def normalize_text(text: str) -> str:
    """Normalise un texte en ASCII minuscule sans accents ni espaces superflus."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.lower().split())


def extract_lexical_signals(text: str) -> dict[str, Any]:
    """Extrait les termes normalisés et signaux lexicaux d'un texte sans interprétation."""
    normalized = normalize_text(text)
    negated = _NEGATED_COLLISION_RE.findall(normalized)
    cleaned = _NEGATED_COLLISION_RE.sub(" ", normalized)
    return {
        "normalized_text": normalized,
        "collision_terms": sorted(set(_COLLISION_KEYWORDS_RE.findall(cleaned))),
        "mechanical_terms": sorted(set(_MECHANICAL_KEYWORDS_RE.findall(normalized))),
        "bodywork_terms": sorted(set(_BODYWORK_RE.findall(normalized))),
        "negated_collision_terms": sorted(set(negated)),
    }


def infer_incident_category(store: EvidenceStore) -> IncidentCategory:
    """Déduit la catégorie d'incident uniquement à partir des preuves de formulaire."""
    form_evidences = [e for e in store.evidences if e.source_type == "form"]
    incident_types: list[str] = []
    descriptions: list[str] = []

    for ev in form_evidences:
        raw_type = ev.attributes.get("incident_type")
        if isinstance(raw_type, str) and raw_type.strip():
            incident_types.append(normalize_text(raw_type))
        raw_desc = ev.attributes.get("description")
        if isinstance(raw_desc, str) and raw_desc.strip():
            descriptions.append(normalize_text(raw_desc))

    for itype in incident_types:
        if itype in _MECHANICAL_TYPES:
            return "mechanical_failure"
        if itype in _COLLISION_TYPES:
            return "collision"
        return "other"

    combined = " ".join(descriptions)
    if not combined:
        return "unknown"

    cleaned = _NEGATED_COLLISION_RE.sub(" ", combined)
    has_collision = bool(_COLLISION_KEYWORDS_RE.search(cleaned))
    has_mechanical = bool(_MECHANICAL_KEYWORDS_RE.search(cleaned))

    if has_mechanical and not has_collision:
        return "mechanical_failure"
    if has_collision and not has_mechanical:
        return "collision"
    if has_collision and has_mechanical:
        return "collision"
    return "unknown"


def _doc_key(source_ref: str) -> str:
    return source_ref.split("#", 1)[0] if source_ref else ""


def _classify_estimate_domain(pdf_evidences: list[Evidence]) -> EvidenceDomain:
    fragments: list[str] = []
    for ev in pdf_evidences:
        zone = ev.attributes.get("damaged_zone")
        if isinstance(zone, str) and zone.strip():
            fragments.append(normalize_text(zone))
        fragments.append(normalize_text(ev.claim))

    text = " ".join(fragments)
    has_bodywork = bool(_BODYWORK_RE.search(text))
    has_mechanical = bool(_MECHANICAL_KEYWORDS_RE.search(text))

    if has_bodywork and not has_mechanical:
        return "bodywork_repair"
    if has_mechanical and not has_bodywork:
        return "mechanical_repair"
    return "unknown"


def _pdf_relevance(
    category: IncidentCategory, domain: EvidenceDomain
) -> tuple[RelevanceStatus, str]:
    if category == "collision" and domain == "bodywork_repair":
        return "relevant", "Le devis de réparation de carrosserie est pertinent pour une collision déclarée."
    if category == "mechanical_failure" and domain == "mechanical_repair":
        return "relevant", "Le devis de réparation mécanique est pertinent pour une panne mécanique déclarée."
    if category == "mechanical_failure" and domain == "bodywork_repair":
        return (
            "not_applicable",
            "Un devis de réparation de carrosserie n'est pas applicable à une panne mécanique déclarée.",
        )
    if category == "collision" and domain == "mechanical_repair":
        return (
            "uncertain",
            "Un devis mécanique peut être lié ou non à une collision ; pertinence incertaine sans expertise complémentaire.",
        )
    return (
        "uncertain",
        "Les informations disponibles ne permettent pas d'établir avec certitude la pertinence de ce document.",
    )


def _image_relevance(
    ev: Evidence, category: IncidentCategory
) -> tuple[RelevanceStatus, str]:
    if category == "mechanical_failure":
        return (
            "not_applicable",
            "Une vue extérieure de carrosserie ne permet pas d'évaluer une panne mécanique interne.",
        )
    if category == "collision":
        zone = normalize_text(str(ev.attributes.get("zone", "")))
        damage_detected = ev.attributes.get("damage_detected")
        if zone == "zone non identifiee" and damage_detected is None:
            return (
                "uncertain",
                "L'image ne fournit ni zone identifiable ni constat visuel exploitable.",
            )
        return "relevant", "L'analyse visuelle de carrosserie est pertinente pour une collision déclarée."
    return (
        "uncertain",
        "La nature du sinistre ne permet pas de déterminer avec certitude la pertinence de l'image.",
    )


def classify_evidence_relevance(
    store: EvidenceStore,
) -> tuple[IncidentCategory, list[EvidenceRelevance]]:
    """Classe la pertinence de chaque preuve sans modifier ni filtrer l'EvidenceStore."""
    category = infer_incident_category(store)

    pdf_groups: dict[str, list[Evidence]] = {}
    for ev in store.evidences:
        if ev.source_type == "pdf":
            pdf_groups.setdefault(_doc_key(ev.source_ref), []).append(ev)

    pdf_decisions: dict[str, tuple[EvidenceDomain, RelevanceStatus, str]] = {}
    for key, group in pdf_groups.items():
        domain = _classify_estimate_domain(group)
        status, reason = _pdf_relevance(category, domain)
        pdf_decisions[key] = (domain, status, reason)

    results: list[EvidenceRelevance] = []
    for ev in store.evidences:
        if ev.source_type == "form":
            results.append(
                EvidenceRelevance(
                    evidence_id=ev.evidence_id,
                    status="relevant",
                    reason="Élément déclaratif du sinistre pertinent pour l'analyse.",
                    evidence_domain="claim_declaration",
                )
            )
        elif ev.source_type == "contract":
            results.append(
                EvidenceRelevance(
                    evidence_id=ev.evidence_id,
                    status="relevant",
                    reason="Données contractuelles de la police pertinentes pour le dossier.",
                    evidence_domain="policy",
                )
            )
        elif ev.source_type == "pdf":
            domain, status, reason = pdf_decisions[_doc_key(ev.source_ref)]
            results.append(
                EvidenceRelevance(
                    evidence_id=ev.evidence_id,
                    status=status,
                    reason=reason,
                    evidence_domain=domain,
                )
            )
        elif ev.source_type == "image":
            status, reason = _image_relevance(ev, category)
            results.append(
                EvidenceRelevance(
                    evidence_id=ev.evidence_id,
                    status=status,
                    reason=reason,
                    evidence_domain="bodywork_visual",
                )
            )
        elif ev.source_type == "audio":
            if category == "unknown":
                results.append(
                    EvidenceRelevance(
                        evidence_id=ev.evidence_id,
                        status="uncertain",
                        reason="Catégorie d'incident indéterminée pour relier la déclaration audio.",
                        evidence_domain="audio_statement",
                    )
                )
            else:
                results.append(
                    EvidenceRelevance(
                        evidence_id=ev.evidence_id,
                        status="relevant",
                        reason="Déclaration audio pertinente pour le recoupement du sinistre.",
                        evidence_domain="audio_statement",
                    )
                )

    return category, results
