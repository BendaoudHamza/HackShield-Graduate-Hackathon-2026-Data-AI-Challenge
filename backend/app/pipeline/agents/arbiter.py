"""Arbitre aveugle — moteur de décision.

GARANTIE D'ARCHITECTURE (ARCHITECTURE.md) : l'arbitre ne reçoit que
l'EvidenceStore. Sa signature `arbitrate(store, settings)` n'expose
aucune pièce brute ni aucun résultat d'agent intermédiaire : le test
minimal de l'arbitre aveugle consiste à l'exécuter sans les pièces.

Il produit exactement l'une des décisions COVERED / NOT_COVERED /
HUMAN_REVIEW, avec justification, citations vérifiées, confiance,
informations manquantes, anomalies et projet de lettre. Toute citation
invalide est rejetée explicitement (état citation_invalid observable).
"""
from __future__ import annotations

from typing import Any

from app.config import settings
from app.pipeline.errors import ErrorState
from app.schemas.decision import DecisionOutput
from app.schemas.evidence_store import CitationInvalidError, EvidenceStore

LETTER_TEMPLATES = {
    "COVERED": """Objet : Sinistre {claim_id} — prise en charge

Madame, Monsieur,

Nous avons examiné votre déclaration de sinistre (référence {claim_id}).
Après analyse des pièces fournies et du contrat applicable, votre sinistre
relève des garanties souscrites et est pris en charge au titre de la
couverture dommages.

Montant de référence : {amount} EUR.
Franchise appliquée : {deductible} EUR.
Montant éligible : {eligible} EUR.

Fondement contractuel : {citations}.

Cette décision s'appuie sur les pièces versées au dossier ; le détail des
preuves et des clauses citées est disponible dans votre espace client.

Cordialement,
Le service sinistres — {company}""",
    "NOT_COVERED": """Objet : Sinistre {claim_id} — décision de non-prise en charge

Madame, Monsieur,

Nous avons examiné votre déclaration de sinistre (référence {claim_id}).
Après analyse, le sinistre ne relève pas des garanties souscrites ou se
heurte à une exclusion du contrat.

Fondement contractuel : {citations}.
Motif : {reason}.

Vous disposez d'un droit de recours : contactez votre gestionnaire en
joignant toute pièce complémentaire utile.

Cordialement,
Le service sinistres — {company}""",
    "HUMAN_REVIEW": """Objet : Sinistre {claim_id} — dossier en cours d'examen

Madame, Monsieur,

Nous avons reçu votre déclaration de sinistre (référence {claim_id}).
Votre dossier nécessite un examen complémentaire par un gestionnaire
avant toute décision.

Éléments attendus ou en vérification : {missing}.

Nous reviendrons vers vous dès que l'examen sera finalisé.

Cordialement,
Le service sinistres — {company}""",
}


def _first_attr(store: EvidenceStore, evidence_id: str, key: str) -> Any:
    item = store.get(evidence_id)
    return item.attributes.get(key) if item else None


def _confidence(store: EvidenceStore, base: float) -> float:
    """Confiance = base pondérée par la confiance moyenne des preuves citées."""
    if not store.evidences:
        return 0.2
    mean_conf = sum(e.confidence for e in store.evidences) / len(store.evidences)
    return round(min(0.99, 0.55 * base + 0.45 * mean_conf), 3)


def _missing_info(store: EvidenceStore, missing_list: list[str]) -> list[str]:
    missing = list(missing_list)
    if not any(e.evidence_id == "ev-form-incident-date" for e in store.evidences):
        missing.append("date du sinistre dans la déclaration")
    return missing


def _letter(kind: str, decision: DecisionOutput, store: EvidenceStore) -> str:
    company = "VeriClaim Mutual (prototype)"
    tpl = LETTER_TEMPLATES[kind]
    return tpl.format(
        claim_id=decision.claim_id,
        amount=decision.eligible_amount_eur or "",
        deductible=_first_attr(store, "ev-contract-deductible", "deductible_eur") or 0,
        eligible=decision.eligible_amount_eur or 0,
        citations=", ".join(decision.citations),
        reason=decision.justification[:200],
        missing="; ".join(decision.missing_info) or "aucun élément bloquant",
        company=company,
    )


def arbitrate(store: EvidenceStore) -> DecisionOutput:
    """Décision finale — reçoit UNIQUEMENT l'EvidenceStore.

    Ordre d'évaluation (documenté, déterministe) :
      1. citation invalide      → HUMAN_REVIEW (état citation_invalid) ;
      2. police hors validité   → NOT_COVERED (C-01) ;
      3. garantie non souscrite → NOT_COVERED (C-02) ;
      4. risque de fraude ≥ seuil → HUMAN_REVIEW/fraud_review (C-04) ;
      5. cohérence inconsistent → HUMAN_REVIEW (C-04) ;
      6. pièces manquantes      → HUMAN_REVIEW/human_review (C-03) ;
      7. confiance insuffisante → HUMAN_REVIEW (needs_human_review) ;
      8. sinon                  → COVERED (C-01, C-05) avec franchise.
    """
    claim_id = store.claim_id
    fraud_score_100 = round(store.fraud.score * 100, 1)
    signals = list(store.fraud.signals)
    issues = list(store.consistency.issues)

    # 1. Garde anti-hallucination ---------------------------------------
    invalid_citations: list[str] = []
    # (validation faite après calcul des citations ; placeholder here)

    # Données utiles
    policy_valid = _first_attr(store, "ev-contract-policy-validity", "policy_valid")
    coverage_covered = _first_attr(store, "ev-contract-coverage", "covered")
    estimate_amount = _first_attr(store, "ev-doc-estimate-amount", "amount_eur")
    deductible = _first_attr(store, "ev-contract-deductible", "deductible_eur") or 0.0
    has_image = any(e.source_type == "image" for e in store.evidences)
    image_evidence = next(
        (e for e in store.evidences if e.source_type == "image"
         and e.attributes.get("detected")), None)
    reliable_analysis = any(
        e.attributes.get("analysis_path") in ("synthetic-marker", "trained-classifier")
        for e in store.evidences if e.source_type == "image"
    )
    fallback_only = has_image and not reliable_analysis

    decision = "COVERED"
    route = "automatic"
    citations: list[str] = []
    missing: list[str] = []
    justification = ""
    confidence_base = 0.85
    needs_review = False
    error_state: str | None = None

    if policy_valid is False:
        decision = "NOT_COVERED"
        citations = ["C-01", "ev-contract-policy-validity"]
        justification = (
            "Sinistre hors période de validité de la police : la clause C-01 "
            "subordonne la couverture à la survenance entre les dates "
            "d'effet. "
            + str(_first_attr(store, "ev-contract-policy-validity", "") or "")
        )
        confidence_base = 0.9
    elif coverage_covered is False:
        decision = "NOT_COVERED"
        citations = ["C-02", "ev-contract-coverage"]
        justification = (
            "Le type de sinistre déclaré ne relève d'aucune garantie souscrite : "
            "exclusion en vertu de la clause C-02 (panne mécanique sans collision "
            "assurée exclue de la couverture dommages collision)."
        )
        confidence_base = 0.9
    elif fraud_score_100 >= settings.fraud_review_threshold:
        decision = "HUMAN_REVIEW"
        route = "fraud_review"
        citations = ["C-04", "C-01"]
        justification = (
            f"Score de risque de fraude {fraud_score_100}/100 ≥ seuil de revue "
            f"({settings.fraud_review_threshold}) et contradictions matérielles "
            "détectées : transmission en revue fraude conformément à la clause "
            "C-04. Un signal de fraude n'est pas une preuve de fraude."
        )
        confidence_base = 0.7
    elif store.consistency.status == "inconsistent":
        decision = "HUMAN_REVIEW"
        route = "fraud_review"
        citations = ["C-04"]
        justification = (
            "Contradictions matérielles entre pièces ("
            + "; ".join(issues[:3]) + ") : transmission en revue fraude (C-04)."
        )
        confidence_base = 0.72
    elif not estimate_amount or not has_image or fallback_only:
        decision = "HUMAN_REVIEW"
        route = "human_review"
        citations = ["C-03"]
        if not estimate_amount:
            missing.append("devis de réparation (montant)")
        if not has_image:
            missing.append("image du dommage")
        if fallback_only:
            missing.append("analyse d'image exploitable")
        justification = (
            "Preuve raisonnable du dommage incomplète (clause C-03) : "
            "l'absence de pièce ne prouve pas une fraude ; transmission en "
            "revue humaine."
        )
        confidence_base = 0.68
    elif store.consistency.status == "ambiguous":
        decision = "HUMAN_REVIEW"
        route = "human_review"
        citations = ["C-03"]
        justification = (
            "Ambigüité résiduelle du dossier (" + "; ".join(issues[:3]) +
            ") : transmission en revue humaine par prudence."
        )
        confidence_base = 0.62
    else:
        # Sinistre couvert : citations C-01 (couverture) + C-05 (franchise)
        citations = ["C-01", "C-05", "ev-form-incident-date",
                     "ev-doc-estimate-amount", "ev-contract-coverage"]
        if image_evidence:
            citations.append(image_evidence.evidence_id)
        amount = float(estimate_amount or 0)
        eligible = max(0.0, amount - float(deductible))
        justification = (
            f"Collision survenant pendant la période de validité et garantie "
            f"dommages collision souscrite (clause C-01) ; dommage cohérent "
            f"avec l'événement déclaré. Montant éligible = devis "
            f"({amount:.0f} EUR) − franchise ({float(deductible):.0f} EUR) = "
            f"{eligible:.0f} EUR (clause C-05)."
        )
        confidence_base = 0.88 if image_evidence else 0.7
        decision_out_amount = eligible

    eligible_amount: float | None = None
    if decision == "COVERED":
        eligible_amount = max(
            0.0, float(estimate_amount or 0) - float(deductible)
        )

    confidence = _confidence(store, confidence_base)
    if confidence < settings.min_confidence_auto and decision in ("COVERED", "NOT_COVERED"):
        decision = "HUMAN_REVIEW"
        route = "human_review"
        missing.append("confiance insuffisante pour une décision automatique")
        justification += (
            f" Confiance calculée ({confidence:.2f}) sous le seuil automatique "
            f"({settings.min_confidence_auto:.2f}) : revue humaine."
        )
        citations.append("C-03")
        eligible_amount = None

    # --- validation stricte des citations -------------------------------
    invalid_citations = store.validate_citations(citations)
    if invalid_citations:
        # Toute citation inventée est rejetée : sortie régénérée en revue.
        error_state = ErrorState.CITATION_INVALID.value
        decision = "HUMAN_REVIEW"
        route = "human_review"
        eligible_amount = None
        justification = (
            "Sortie arbitre rejetée : citations inexistantes détectées ("
            + ", ".join(invalid_citations) + "). Décision réémise en revue "
            "humaine — état citation_invalid observable dans l'audit."
        )
        citations = [c for c in citations if c not in invalid_citations]
        confidence = min(confidence, 0.4)

    explanation_map = {
        "COVERED": (
            f"Collision couverte. Le montant éligible est "
            f"{(eligible_amount or 0.0):.0f} EUR (devis moins franchise)."
        ),
        "NOT_COVERED": "Sinistre non couvert au titre du contrat applicable.",
        "HUMAN_REVIEW": "Dossier transmis à un gestionnaire humain pour examen.",
    }

    out = DecisionOutput(
        claim_id=claim_id,
        decision=decision,
        route=route,
        fraud_score=fraud_score_100,
        fraud_signals=signals,
        eligible_amount_eur=eligible_amount,
        citations=citations,
        confidence=confidence,
        needs_human_review=(decision == "HUMAN_REVIEW"),
        explanation=explanation_map[decision],
        justification=justification.strip(),
        missing_info=missing or _missing_info(store, []),
        anomalies=issues,
        consistency_status=store.consistency.status,
        engine="arbiter",
        error_state=error_state,
    )
    out.letter = _letter(decision, out, store)
    return out
