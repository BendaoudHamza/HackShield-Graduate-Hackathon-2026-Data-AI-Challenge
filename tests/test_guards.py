"""Tests des garde-fous : citations, erreurs observables et arbitre aveugle."""

import copy
import inspect
import json

from vericlaim import arbiter
from vericlaim.models import EvidenceStore
from vericlaim.pipeline import ROOT, build_evidence_store, process_claim

SAMPLE_DIR = ROOT / "data" / "sample-claim"


def test_citation_inventee_detectee(claims, policies, syn_dir):
    decision, store = process_claim(claims["CLM-SYN-001"], syn_dir, policies)
    fausse = decision.model_copy(update={"citations": decision.citations + ["ev-does-not-exist", "C-99"]})
    invalides = arbiter.validate_citations(fausse, store)
    assert "ev-does-not-exist" in invalides
    assert "C-99" in invalides


def test_arbitre_qui_invente_une_citation(monkeypatch, claims, policies, syn_dir):
    decide_original = arbiter.decide

    def decide_menteur(store):
        decision = decide_original(store)
        return decision.model_copy(update={"citations": decision.citations + ["ev-does-not-exist"]})

    monkeypatch.setattr(arbiter, "decide", decide_menteur)
    decision, _ = process_claim(claims["CLM-SYN-001"], syn_dir, policies)
    assert decision.route == "human_review"
    assert any(e.startswith("citation_invalid") for e in decision.errors)


def test_piece_jointe_introuvable(claims, policies, syn_dir):
    claim = copy.deepcopy(claims["CLM-SYN-001"])
    claim["attachments"] = ["../sample-claim/damage-left-side.svg", "../sample-claim/inexistant.txt"]
    decision, _ = process_claim(claim, syn_dir, policies)
    assert decision.route == "human_review"


def test_devis_sans_montant(tmp_path, claims, policies):
    (tmp_path / "devis.txt").write_text("DEVIS\nZone: portiere avant gauche\n", encoding="utf-8")
    claim = copy.deepcopy(claims["CLM-SYN-001"])
    claim["attachments"] = [str(SAMPLE_DIR / "damage-left-side.svg"), "devis.txt"]
    decision, store = process_claim(claim, tmp_path, policies)
    assert any(a.status == "extraction_failed" for a in store.agents)
    assert decision.route == "human_review"


def test_date_invalide(claims, policies, syn_dir):
    claim = copy.deepcopy(claims["CLM-SYN-001"])
    claim["incident"]["date"] = "2026-13-45"
    decision, _ = process_claim(claim, syn_dir, policies)
    assert decision.route == "human_review"
    assert any(e.startswith("invalid_input") for e in decision.errors)


def test_arbitre_aveugle(claims, policies, syn_dir):
    # La seule entree de l'arbitre est l'EvidenceStore
    assert list(inspect.signature(arbiter.decide).parameters) == ["store"]

    # Le module ne lit aucun fichier
    source = inspect.getsource(arbiter)
    for interdit in ("open(", "read_text", "pathlib"):
        assert interdit not in source

    # Meme decision apres serialisation et rechargement du store
    store = build_evidence_store(claims["CLM-SYN-001"], syn_dir, policies)
    recharge = EvidenceStore.model_validate(json.loads(store.model_dump_json()))
    avant, apres = arbiter.decide(store), arbiter.decide(recharge)
    assert (avant.decision, avant.route, avant.citations, avant.eligible_amount_eur) == \
        (apres.decision, apres.route, apres.citations, apres.eligible_amount_eur)


def test_format_sample_claim():
    claim = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    decision, store = process_claim(claim, SAMPLE_DIR)
    assert decision.claim_id == "CLM-DEMO-001"
    assert len(store.by_source("image")) == 3


def test_confiance_plafonnee_piece_manquante(claims, policies, syn_dir):
    claim = copy.deepcopy(claims["CLM-SYN-001"])
    claim["attachments"] = [a for a in claim["attachments"] if not a.endswith(".svg")]
    decision, _ = process_claim(claim, syn_dir, policies)
    assert decision.route == "human_review"
    assert decision.confidence <= arbiter.MISSING_EVIDENCE_MAX_CONFIDENCE


def test_confiance_plafonnee_dossier_invalide(claims, policies, syn_dir):
    claim = copy.deepcopy(claims["CLM-SYN-001"])
    claim["incident"]["date"] = "2026-13-45"
    decision, _ = process_claim(claim, syn_dir, policies)
    assert decision.route == "human_review"
    assert decision.confidence <= arbiter.INVALID_INPUT_CONFIDENCE
