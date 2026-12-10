"""Tests de la brique 2 : agents d'extraction, validation, regles, orchestrateur."""
from pathlib import Path

import pytest

from vericlaim.agents.document_agent import extract_document, parse_amount, parse_estimate_text
from vericlaim.agents.image_agent import image_agent, parse_svg
from vericlaim.interfaces import ClaimContext, ExtractionError
from vericlaim.loader import REPO_ROOT, AttachmentRef, load_claims, load_policies
from vericlaim.orchestrator import build_store, build_store_for, make_context
from vericlaim.rules import apply_rules
from vericlaim.schemas import EvidenceStore
from vericlaim.validation import validate_claim

SAMPLE = REPO_ROOT / "data" / "sample-claim"


def _ref(path: Path, declared: str | None = None, exists: bool = True) -> AttachmentRef:
    return AttachmentRef(declared=declared or path.name, path=path, exists=exists, suffix=path.suffix.lower())


# ------------------------------------------------------------ CLM-SYN-001 ---
def test_syn001_store_contient_les_preuves_des_quatre_agents():
    res = build_store_for("CLM-SYN-001")
    assert res.validation.ok and res.errors == []
    ids = res.store.ids()
    assert {
        "ev-form-incident-date",
        "ev-form-amount-declared",
        "ev-policy-deductible",
        "ev-pdf-estimate-amount",
        "ev-image-damage-left-side",
    } <= ids


def test_syn001_montant_eligible_1550():
    rules = apply_rules(build_store_for("CLM-SYN-001").store)
    assert rules.policy_active and rules.coverage_applies
    assert rules.exclusion_clause is None
    assert rules.missing_evidence == []
    assert rules.deductible_eur == 300
    assert rules.eligible_amount_eur == 1550  # devis 1850 - franchise 300


def test_syn001_valeurs_extraites():
    store = build_store_for("CLM-SYN-001").store
    assert store.get("ev-pdf-estimate-amount").attributes["amount_eur"] == 1850
    assert store.get("ev-pdf-estimate-date").attributes["estimate_date"] == "2026-11-18"
    assert store.get("ev-form-incident-date").attributes["incident_date"] == "2026-11-17"
    img = store.get("ev-image-damage-left-side")
    assert img.attributes["damage_visible"] is True and img.attributes["zone"] == "portiere avant gauche"


# ------------------------------------------------------------ autres cas ---
def test_syn002_devis_manquant_signale():
    res = build_store_for("CLM-SYN-002")
    rules = apply_rules(res.store)
    assert "repair_estimate" in rules.missing_evidence
    assert rules.eligible_amount_eur is None
    assert rules.deductible_eur == 500


def test_syn003_police_active_et_montant_potentiel_calcule():
    rules = apply_rules(build_store_for("CLM-SYN-003").store)
    assert rules.policy_active and rules.coverage_applies
    # Montant potentiel d'apres le devis (1850 - 750). Le renvoi en revue fraude viendra
    # des signaux (ecart 9800 declares / 1850 au devis, devis anterieur au sinistre), pas d'ici.
    assert rules.eligible_amount_eur == 1100


def test_syn004_panne_mecanique_exclue_par_c02():
    rules = apply_rules(build_store_for("CLM-SYN-004").store)
    assert rules.exclusion_clause == "C-02"
    assert rules.coverage_applies is False
    assert rules.eligible_amount_eur is None

