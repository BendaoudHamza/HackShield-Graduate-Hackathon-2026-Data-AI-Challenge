"""Tests des scénarios métier : les 10 cas exigés par le hackathon.

Cartographie (RESULTS_EXPECTATIONS.md + scénarios du cahier des charges) :
  1. Dossier complet et valide      → CLM-SYN-001  COVERED
  2. Document manquant              → CLM-SYN-002  revue humaine
  3. Document illisible             → CLM-EVAL-007 revue humaine (état observable)
  4. Informations contradictoires   → CLM-EVAL-008 revue fraude
  5. Contrat expiré                 → CLM-EVAL-005 NOT_COVERED
  6. Sinistre couvert               → CLM-SYN-001  COVERED (franchise C-05)
  7. Sinistre non couvert           → CLM-SYN-004  NOT_COVERED (C-02)
  8. Suspicion de fraude            → CLM-SYN-003  revue fraude (C-04)
  9. Faux positif                   → CLM-EVAL-006 COVERED sans accusation
 10. Cas nécessitant validation     → CLM-EVAL-009 revue fraude
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import attachments_of, load_case

EVAL_DIR = Path(__file__).resolve().parents[2] / "data" / "evaluation"
SAMPLE_DIR = Path(__file__).resolve().parents[2] / "data" / "sample-claim"


def _extra_case(claim_id: str) -> dict:
    cases = json.loads((EVAL_DIR / "cases-extra.json").read_text("utf-8"))["cases"]
    return {c["claim_id"]: c for c in cases}[claim_id]


pytestmark = pytest.mark.usefixtures("fraud_model_loaded")


# --------------------------------------------------- cas officiels (4 + démo)
def test_cas_officiel_syn001_couvert_citations(run_pipeline, official_cases):
    case = official_cases["CLM-SYN-001"]
    res = run_pipeline(case, attachments_of(case, case["_base"]))
    d = res["decision"]
    assert d["decision"] == "COVERED"
    assert d["route"] == "automatic"
    assert d["fraud_score"] < 30
    assert "C-01" in d["citations"] and "C-05" in d["citations"]
    assert d["eligible_amount_eur"] == 1850 - 300  # franchise appliquée
    assert not d["needs_human_review"]


def test_cas_officiel_syn002_piece_manquante_revue(run_pipeline, official_cases):
    case = official_cases["CLM-SYN-002"]
    res = run_pipeline(case, attachments_of(case, case["_base"]))
    d = res["decision"]
    assert d["decision"] == "HUMAN_REVIEW"
    assert d["route"] == "human_review"
    assert "C-03" in d["citations"]


def test_cas_officiel_syn003_contradictions_revue_fraude(run_pipeline, official_cases):
    case = official_cases["CLM-SYN-003"]
    res = run_pipeline(case, attachments_of(case, case["_base"]))
    d = res["decision"]
    assert d["decision"] == "HUMAN_REVIEW"
    assert d["route"] == "fraud_review"
    assert d["fraud_score"] >= 45
    assert "C-04" in d["citations"]
    # Le score n'est JAMAIS présenté comme une preuve de fraude
    assert any("preuve de fraude" in s for s in d["fraud_signals"])


def test_cas_officiel_syn004_non_couvert_clause_c02(run_pipeline, official_cases):
    case = official_cases["CLM-SYN-004"]
    res = run_pipeline(case, attachments_of(case, case["_base"]))
    d = res["decision"]
    assert d["decision"] == "NOT_COVERED"
    assert d["route"] == "automatic"
    assert "C-02" in d["citations"]
    assert d["fraud_score"] < 30


def test_cas_officiel_demo001_couvert(run_pipeline):
    case = json.loads((SAMPLE_DIR / "claim.json").read_text("utf-8"))
    case["_base"] = SAMPLE_DIR
    res = run_pipeline(case, attachments_of(case, SAMPLE_DIR))
    d = res["decision"]
    assert d["decision"] == "COVERED"
    assert d["eligible_amount_eur"] == 1550  # conforme RESULTS_EXPECTATIONS.md


# ------------------------------------------------------- cas étendus (5)
def test_contrat_expire_non_couvert_c01(run_pipeline):
    """Scénario 5 : contrat expiré → NOT_COVERED citant C-01."""
    case = _extra_case("CLM-EVAL-005")
    res = run_pipeline(case, attachments_of(case, EVAL_DIR))
    d = res["decision"]
    assert d["decision"] == "NOT_COVERED"
    assert "C-01" in d["citations"]
    assert d["route"] == "automatic"
    assert d["fraud_score"] < 30


def test_faux_positif_couvert_sans_accusation(run_pipeline):
    """Scénario 9 : montant élevé mais cohérent → COVERED, pas de revue fraude."""
    case = _extra_case("CLM-EVAL-006")
    res = run_pipeline(case, attachments_of(case, EVAL_DIR))
    d = res["decision"]
    assert d["decision"] == "COVERED"
    assert d["route"] == "automatic"
    assert d["fraud_score"] < 45  # aucune accusation automatique
    assert "C-01" in d["citations"] and "C-05" in d["citations"]


def test_document_illisible_etat_observable(run_pipeline):
    """Scénario 3 : PDF corrompu → état low_quality observable + revue C-03."""
    case = _extra_case("CLM-EVAL-007")
    res = run_pipeline(case, attachments_of(case, EVAL_DIR))
    d = res["decision"]
    assert d["decision"] == "HUMAN_REVIEW"
    assert "C-03" in d["citations"]
    doc_status = [doc["status"] for doc in res["documents"]]
    assert "unreadable" in doc_status
    assert res["evidence_store"]["consistency"]["issues"]


def test_informations_contradictoires_revue_fraude(run_pipeline):
    """Scénario 4 : devis antérieur au sinistre → contradiction → revue fraude."""
    case = _extra_case("CLM-EVAL-008")
    res = run_pipeline(case, attachments_of(case, EVAL_DIR))
    d = res["decision"]
    assert d["route"] == "fraud_review"
    assert "C-04" in d["citations"]
    assert d["consistency_status"] == "inconsistent"


def test_validation_humaine_requise_fraude_forte(run_pipeline):
    """Scénario 10 : sinistre 2 jours après souscription + montant gonflé."""
    case = _extra_case("CLM-EVAL-009")
    res = run_pipeline(case, attachments_of(case, EVAL_DIR))
    d = res["decision"]
    assert d["decision"] == "HUMAN_REVIEW"
    assert d["route"] == "fraud_review"
    assert d["fraud_score"] >= 45
    assert {"C-04", "C-01"} <= set(d["citations"])
