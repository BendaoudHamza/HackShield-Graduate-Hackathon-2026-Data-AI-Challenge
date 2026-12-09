"""Blind Arbiter (Gemini API + deterministic fallback) and strict Citation Validator.

ARCHITECTURAL RULE:
The arbiter ONLY receives the validated EvidenceStore. It NEVER reads raw claim files,
images, or PDFs.
"""

from __future__ import annotations

import json
from typing import Literal

from .config import Settings
from .schemas import ArbiterDecision, EvidenceStore


ARBITER_SYSTEM_PROMPT = """Tu es l'arbitre aveugle de VeriClaim (assurance automobile).
Regles absolues :
1. Tu ne te bases QUE sur les preuves presentes dans l'EvidenceStore JSON fourni.
2. Toute affirmation doit citer les identifiants existants dans `evidences[].evidence_id` ET, pour les clauses contractuelles pertinentes presentes dans l'EvidenceStore, leur code court `attributes.clause_id` (ex: "C-01", "C-02", "C-03", "C-04", "C-05"). N'invente JAMAIS de citation.
3. Si `consistency.status == "ambiguous"` (ex: piece manquante, Clause C-03) -> `decision="undetermined"`, `route="human_review"`, `needs_human_review=true`, cite "C-03".
4. Si `fraud.risk_level == "high"` ou `consistency.status == "inconsistent"` (Clause C-04) -> `decision="undetermined"`, `route="fraud_review"`, `needs_human_review=true`, cite "C-04" (et "C-01" si presente dans l'EvidenceStore). Ne porte JAMAIS d'accusation de fraude ; indique simplement que le dossier necessite une verification complementaire.
5. Si la Clause C-02 (panne mecanique / exclusion) s'applique -> `decision="not_covered"`, `route="automatic"`, `needs_human_review=false`, `eligible_amount_eur=0`, cite "C-02".
6. Si le dossier est coherent et couvert (C-01 + C-05) -> `decision="covered"`, `route="automatic"`, `needs_human_review=false`, `eligible_amount_eur = montant_devis - franchise` (minimum 0), cite "C-01" et "C-05".
7. Redige `explanation` et `letter_draft` en francais clair, professionnel et courtois.
"""


def validate_citations(citations: list[str], evidence_store: EvidenceStore) -> tuple[bool, list[str]]:
    """Verify every cited ID exists in the EvidenceStore. Returns (is_valid, invalid_ids)."""
    if not citations:
        return False, ["<aucune citation fournie>"]
    valid_ids = evidence_store.valid_citation_ids()
    invalid = [c for c in citations if c not in valid_ids]
    return (len(invalid) == 0), invalid


def _deterministic_arbiter(evidence_store: EvidenceStore) -> ArbiterDecision:
    """Deterministic blind arbiter used when GEMINI_API_KEY is not set (or as safe fallback)."""
    valid_ids = evidence_store.valid_citation_ids()
    policy_ev = next((e for e in evidence_store.evidences if e.evidence_id == "ev-policy-summary"), None)
    pdf_amt_ev = next((e for e in evidence_store.evidences if e.evidence_id == "ev-pdf-estimate-amount"), None)

    deductible = float(policy_ev.attributes.get("deductible_eur", 0)) if policy_ev else 0.0
    estimate_amt = float(pdf_amt_ev.attributes.get("amount_eur", 0)) if pdf_amt_ev else None

    # 1. Exclusion (C-02)
    if "C-02" in valid_ids:
        citations = [c for c in ["ev-form-incident-description", "ev-policy-summary", "C-02"] if c in valid_ids]
        return ArbiterDecision(
            decision="not_covered",
            route="automatic",
            eligible_amount_eur=0.0,
            citations=citations,
            confidence=0.95,
            needs_human_review=False,
            explanation=(
                "Sinistre non couvert : panne mecanique hors collision ou absence de garantie collision "
                "(Clause C-02)."
            ),
            letter_draft=(
                f"Objet : Decision relative a votre dossier {evidence_store.claim_id}\n\n"
                "Bonjour,\nApres examen de votre declaration et des conditions de votre contrat (Clause C-02), "
                "les pannes mecaniques sans collision ne sont pas couvertes par votre garantie. "
                "Votre demande ne peut donc pas faire l'objet d'une prise en charge.\nCordialement,\nService Sinistres."
            ),
        )

    # 2. High fraud risk / inconsistencies -> fraud_review (C-04)
    if evidence_store.fraud.risk_level == "high" or evidence_store.consistency.status == "inconsistent":
        citations = [
            c
            for c in [
                "ev-form-incident-date",
                "ev-pdf-estimate-date",
                "ev-form-estimated-amount",
                "ev-pdf-estimate-amount",
                "C-01",
                "C-04",
            ]
            if c in valid_ids
        ]
        return ArbiterDecision(
            decision="undetermined",
            route="fraud_review",
            eligible_amount_eur=None,
            citations=citations,
            confidence=0.82,
            needs_human_review=True,
            explanation=(
                "Dossier oriente vers une revue fraude (sans accusation automatique) en raison d'incoherences "
                f"detectees : {' '.join(evidence_store.fraud.signals)} (Clauses C-01, C-04)."
            ),
            letter_draft=(
                f"Objet : Verification complementaire pour votre dossier {evidence_store.claim_id}\n\n"
                "Bonjour,\nVotre dossier necessite une verification complementaire par un gestionnaire avant "
                "toute decision definitive. Nous reviendrons vers vous dans les plus brefs delais.\n"
                "Cordialement,\nService Sinistres."
            ),
        )

    # 3. Missing evidence / ambiguous -> human_review (C-03)
    if evidence_store.consistency.status == "ambiguous" or "C-03" in valid_ids:
        citations = [c for c in ["ev-form-incident-description", "ev-policy-summary", "C-03"] if c in valid_ids]
        return ArbiterDecision(
            decision="undetermined",
            route="human_review",
            eligible_amount_eur=None,
            citations=citations,
            confidence=0.75,
            needs_human_review=True,
            explanation=(
                "Dossier oriente vers une revue humaine : piece justificative manquante ou dossier incomplet "
                "(Clause C-03). L'absence de piece ne constitue pas un indice de fraude."
            ),
            letter_draft=(
                f"Objet : Pieces complementaires requises - dossier {evidence_store.claim_id}\n\n"
                "Bonjour,\nAfin de finaliser l'etude de votre sinistre (Clause C-03), un gestionnaire va "
                "prendre contact avec vous pour completer les justificatifs manquants (notamment le devis de reparation).\n"
                "Cordialement,\nService Sinistres."
            ),
        )

    # 4. Clean covered collision -> automatic approval (C-01 + C-05)
    eligible = max(0.0, (estimate_amt or 0.0) - deductible) if estimate_amt is not None else None
    citations = [
        c
        for c in [
            "ev-form-incident-date",
            "ev-pdf-estimate-amount",
            "ev-policy-summary",
            "C-01",
            "C-05",
        ]
        if c in valid_ids
    ]
    return ArbiterDecision(
        decision="covered",
        route="automatic",
        eligible_amount_eur=eligible,
        citations=citations,
        confidence=0.92,
        needs_human_review=False,
        explanation=(
            f"Collision couverte (C-01). Le montant eligible est le devis de {estimate_amt:g} EUR "
            f"moins la franchise de {deductible:g} EUR (C-05), soit {eligible:g} EUR."
            if eligible is not None and estimate_amt is not None
            else "Collision couverte (C-01, C-05)."
        ),
        letter_draft=(
            f"Objet : Prise en charge de votre sinistre {evidence_store.claim_id}\n\n"
            f"Bonjour,\nNous avons le plaisir de vous confirmer la prise en charge de votre sinistre "
            f"(Clauses C-01 et C-05). Apres deduction de votre franchise de {deductible:g} EUR, "
            f"le montant indemnisable s'eleve a {eligible:g} EUR.\nCordialement,\nService Sinistres."
            if eligible is not None
            else f"Objet : Prise en charge de votre sinistre {evidence_store.claim_id}"
        ),
    )


def _gemini_arbiter(evidence_store: EvidenceStore, settings: Settings) -> ArbiterDecision:
    """Call Google Gemini API with ONLY the serialized EvidenceStore (blind to raw files)."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    payload = evidence_store.model_dump_json(indent=2)
    prompt = (
        f"{ARBITER_SYSTEM_PROMPT}\n\n"
        f"Voici l'EvidenceStore (seule source autorisee) :\n```json\n{payload}\n```"
    )
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ArbiterDecision,
            temperature=0.1,
        ),
    )
    return ArbiterDecision.model_validate_json(response.text or "{}")


def run_blind_arbiter(
    evidence_store: EvidenceStore,
    settings: Settings,
) -> tuple[ArbiterDecision, Literal["gemini", "fallback_deterministic"]]:
    """Run Gemini blind arbiter when GEMINI_API_KEY is configured, otherwise deterministic fallback."""
    if settings.has_gemini_key:
        try:
            decision = _gemini_arbiter(evidence_store, settings)
            return decision, "gemini"
        except Exception:
            # Explicit graceful fallback if API quota/network fails
            return _deterministic_arbiter(evidence_store), "fallback_deterministic"

    return _deterministic_arbiter(evidence_store), "fallback_deterministic"
