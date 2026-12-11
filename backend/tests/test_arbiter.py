"""Tests de l'arbitre aveugle et de la frontière EvidenceStore.

Le test minimal exigé par ARCHITECTURE.md : « exécuter l'arbitre avec les
pièces brutes indisponibles » — la signature arbitrate(store) ne reçoit
structurellement AUCUNE pièce brute.
"""
from __future__ import annotations

import inspect

import pytest

from app.pipeline.agents.arbiter import arbitrate
from app.pipeline.evidence import build_store
from app.schemas.evidence_store import EvidenceItem


def _store(claim_id: str = "CLM-ARB-001") -> EvidenceStore:
    return build_store(claim_id)


def _add(store: EvidenceStore, eid: str, source: str, claim: str,
         confidence: float = 0.9, **attrs):
    store.add_evidence(EvidenceItem(
        evidence_id=eid, source_type=source, source_ref="test",
        claim=claim, confidence=confidence, attributes=attrs,
    ))


def test_signature_aveugle():
    """L'arbitre ne reçoit que l'EvidenceStore : aucune pièce brute."""
    sig = inspect.signature(arbitrate)
    params = list(sig.parameters.values())
    assert len(params) == 1
    assert params[0].name == "store"
    assert params[0].annotation is not None


def test_police_hors_validite_not_covered():
    store = _store()
    _add(store, "ev-form-incident-date", "form", "Sinistre le 2027-03-10.",
         incident_date="2027-03-10")
    _add(store, "ev-contract-policy-validity", "contract",
         "Sinistre HORS période de validité.", policy_valid=False,
         clause_ids=["C-01"])
    d = arbitrate(store)
    assert d.decision == "NOT_COVERED"
    assert "C-01" in d.citations


def test_garantie_non_souscrite_not_covered_c02():
    store = _store()
    _add(store, "ev-contract-coverage", "contract",
         "Garantie non souscrite.", covered=False, clause_ids=["C-02"])
    d = arbitrate(store)
    assert d.decision == "NOT_COVERED"
    assert "C-02" in d.citations


def test_score_fraude_eleve_revue_fraude_jamais_accusation():
    store = _store()
    _add(store, "ev-form-incident-date", "form", "Sinistre le 2026-11-25.",
         incident_date="2026-11-25")
    _add(store, "ev-contract-coverage", "contract", "Garantie souscrite.",
         covered=True, clause_ids=["C-01"])
    _add(store, "ev-doc-estimate-amount", "pdf", "Devis 1850 EUR.",
         amount_eur=1850)
    _add(store, "ev-contract-clause-c-04", "contract",
         "Clause C-04 : contradictions matérielles → revue fraude.",
         clause_id="C-04")
    store.fraud.score = 0.62  # 62/100 ≥ seuil 45
    d = arbitrate(store)
    assert d.decision == "HUMAN_REVIEW"
    assert d.route == "fraud_review"
    assert "C-04" in d.citations
    assert d.needs_human_review


def test_pieces_manquantes_revue_humaine_c03():
    """Pas de devis ni d'image → revue humaine (l'absence ne prouve rien)."""
    store = _store()
    _add(store, "ev-form-incident-date", "form", "Sinistre le 2026-11-17.",
         incident_date="2026-11-17")
    _add(store, "ev-contract-coverage", "contract", "Garantie souscrite.",
         covered=True, clause_ids=["C-01"])
    _add(store, "ev-contract-clause-c-03", "contract",
         "Clause C-03 : preuve raisonnable requise ; absence → revue humaine.",
         clause_id="C-03")
    d = arbitrate(store)
    assert d.decision == "HUMAN_REVIEW"
    assert d.route == "human_review"
    assert "C-03" in d.citations


def test_dossier_complet_couvert_avec_franchise_c05():
    store = _store()
    _add(store, "ev-form-incident-date", "form", "Sinistre le 2026-11-17.",
         incident_date="2026-11-17")
    _add(store, "ev-contract-coverage", "contract", "Garantie souscrite.",
         covered=True, clause_ids=["C-01"])
    _add(store, "ev-doc-estimate-amount", "pdf", "Devis 1850 EUR.",
         amount_eur=1850)
    _add(store, "ev-contract-deductible", "contract", "Franchise 300 EUR.",
         deductible_eur=300, clause_ids=["C-05"])
    _add(store, "ev-image-00-damage", "image", "Dommage latéral détecté.",
         detected=True, zone="flanc gauche", analysis_path="synthetic-marker")
    d = arbitrate(store)
    assert d.decision == "COVERED"
    assert d.eligible_amount_eur == 1550.0
    assert "C-01" in d.citations and "C-05" in d.citations
    assert d.letter  # projet de lettre produit


def test_citation_inventee_rejetee_etat_observable():
    """Toute citation inventée rejette la sortie : état citation_invalid."""
    store = _store()
    _add(store, "ev-form-incident-date", "form", "Sinistre le 2026-11-17.",
         incident_date="2026-11-17")
    _add(store, "ev-contract-coverage", "contract", "Garantie souscrite.",
         covered=True, clause_ids=["C-01"])
    _add(store, "ev-doc-estimate-amount", "pdf", "Devis 1850 EUR.",
         amount_eur=1850)
    _add(store, "ev-contract-deductible", "contract", "Franchise 300 EUR.",
         deductible_eur=300, clause_ids=["C-05"])
    _add(store, "ev-image-00-damage", "image", "Dommage détecté.",
         detected=True, analysis_path="synthetic-marker")
    # Sabotage : on retire les attributs clause de la preuve franchise
    for e in store.evidences:
        if e.evidence_id == "ev-contract-deductible":
            e.attributes.pop("clause_ids", None)
            e.attributes.pop("clause_id", None)
    d = arbitrate(store)
    # La citation C-05 devient invalide → sortie rejetée en revue humaine
    assert d.error_state == "citation_invalid"
    assert d.decision == "HUMAN_REVIEW"


def test_confiance_trop_faible_revue():
    store = _store()
    _add(store, "ev-form-incident-date", "form", "Sinistre.", confidence=0.2,
         incident_date="2026-11-17")
    _add(store, "ev-contract-coverage", "contract", "Garantie souscrite.",
         confidence=0.2, covered=True, clause_ids=["C-01"])
    _add(store, "ev-doc-estimate-amount", "pdf", "Devis 1850 EUR.",
         confidence=0.2, amount_eur=1850)
    _add(store, "ev-contract-deductible", "contract", "Franchise 300.",
         confidence=0.2, deductible_eur=300, clause_ids=["C-05"])
    _add(store, "ev-image-00-damage", "image", "Dommage.", confidence=0.2,
         detected=True, analysis_path="synthetic-marker")
    d = arbitrate(store)
    assert d.decision == "HUMAN_REVIEW"
    assert d.route == "human_review"
