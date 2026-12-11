"""Tests de bout en bout : 4 cas synthetiques, perturbations, arbitre aveugle, citations."""
import json
import shutil
from pathlib import Path

import pytest

from evaluation.perturbations import build_perturbations, check
from evaluation.run_synthetic import compare, load_synthetic
from vericlaim.agents import arbiter as arbiter_mod
from vericlaim.agents.contract_agent import clause_ids
from vericlaim.agents.letter_writer import write_letter
from vericlaim.config import SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim
from vericlaim.schemas import ErrorState, EvidenceStore
from vericlaim.validators.citations import decide_with_validation, validate_citations
from vericlaim.validators.schema import validate_evidence_store_json


@pytest.fixture(scope="module")
def data():
    return load_synthetic()


@pytest.fixture(scope="module")
def results(data):
    claims, policies, _ = data
    return {c["claim_id"]: process_claim(c, policies, SYNTHETIC_DIR, use_dense=False) for c in claims}


# --- Les 4 cas de l'organisateur ------------------------------------------------
@pytest.mark.parametrize("cid", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_synthetic_case_matches_expected(results, data, cid):
    rep = compare(results[cid].decision.model_dump(mode="json"), data[2][cid])
    assert rep["pass"], rep


def test_case_001_amount_and_deductible(results):
    d = results["CLM-SYN-001"].decision
    assert d.eligible_amount_eur == 1550
    assert not d.needs_human_review and d.confidence >= 0.7


def test_case_003_no_automatic_accusation(results):
    r = results["CLM-SYN-003"]
    assert r.decision.decision == "undetermined"
    assert "pas une preuve de fraude" in r.decision.explanation
    assert "fraude" not in r.letter.lower().replace("revue fraude", "")   # la lettre n'accuse pas
    codes = {s.split(":")[0] for s in r.decision.fraud_signals}
    assert {"estimate_before_incident", "amount_gap", "severity_mismatch"} <= codes


def test_every_signal_points_to_existing_evidence(results):
    for r in results.values():
        for s in r.decision.fraud_signals:
            ids = s.split("[")[-1].rstrip("]").split(", ")
            assert all(i in r.store.ids() for i in ids if i), s


def test_stores_respect_organizer_schema(results):
    for r in results.values():
        validate_evidence_store_json(r.store.model_dump(mode="json"))


def test_all_citations_valid(results):
    cids = clause_ids()
    for r in results.values():
        assert validate_citations(r.decision, r.store, cids) == []


def test_parallel_and_sequential_give_same_decision(data):
    claims, policies, _ = data
    a = process_claim(claims[2], policies, SYNTHETIC_DIR, use_dense=False, parallel=True)
    b = process_claim(claims[2], policies, SYNTHETIC_DIR, use_dense=False, parallel=False)
    assert a.decision == b.decision


# --- Arbitre aveugle --------------------------------------------------------------
def test_blind_arbiter_works_without_raw_files(data, tmp_path):
    """On construit l'EvidenceStore, on SUPPRIME les pieces brutes, puis on rejoue l'arbitre
    a partir du seul JSON du store : la decision doit etre identique."""
    claims, policies, _ = data
    case_dir = tmp_path / "claim"
    case_dir.mkdir()
    claim = json.loads(json.dumps(claims[0]))
    claim["attachments"] = []
    for ref in claims[0]["attachments"]:
        src = (SYNTHETIC_DIR / ref).resolve()
        shutil.copy(src, case_dir / src.name)
        claim["attachments"].append(src.name)
    first = process_claim(claim, policies, case_dir, use_dense=False)
    store_file = tmp_path / "store.json"
    store_file.write_text(json.dumps(first.store.model_dump(mode="json")), encoding="utf-8")

    shutil.rmtree(case_dir)                                   # pieces brutes indisponibles
    assert not case_dir.exists()
    store = EvidenceStore.model_validate_json(store_file.read_text(encoding="utf-8"))
    again, journal = decide_with_validation(store, clause_ids(), arbiter_mod.decide)
    assert again == first.decision
    assert journal[-1]["status"] == "valid"


def test_arbiter_signature_takes_only_the_store():
    import inspect
    params = list(inspect.signature(arbiter_mod.decide).parameters)
    assert params == ["store", "rejected"]


# --- Validateur de citations --------------------------------------------------------
def test_invented_citation_is_rejected_then_regenerated(results):
    store = results["CLM-SYN-001"].store
    calls = []

    def faulty(store, rejected=None):
        d = arbiter_mod.decide(store, rejected=rejected)
        calls.append(set(rejected or ()))
        if not rejected:     # premiere tentative : citation inventee
            d = d.model_copy(update={"citations": d.citations + ["ev-invented-proof", "C-09"]})
        return d

    decision, journal = decide_with_validation(store, clause_ids(), faulty)
    assert journal[0]["status"] == ErrorState.CITATION_INVALID.value
    assert set(journal[0]["rejected"]) == {"ev-invented-proof", "C-09"}
    assert journal[1]["status"] == "valid"
    assert "ev-invented-proof" not in decision.citations
    assert decision.decision == "covered"


def test_persistent_invalid_citations_go_to_human_review(results):
    store = results["CLM-SYN-001"].store

    def always_wrong(store, rejected=None):
        d = arbiter_mod.decide(store)
        return d.model_copy(update={"citations": ["ev-ghost"]})

    decision, journal = decide_with_validation(store, clause_ids(), always_wrong)
    assert decision.route == "human_review" and decision.decision == "undetermined"
    assert ErrorState.CITATION_INVALID in decision.errors
    assert "ev-ghost" not in decision.citations


def test_clause_not_retrieved_is_invalid(results):
    store = results["CLM-SYN-004"].store
    d = results["CLM-SYN-004"].decision.model_copy(update={"citations": ["C-02", "C-77"]})
    assert validate_citations(d, store, clause_ids()) == ["C-77"]


# --- Perturbations -------------------------------------------------------------------
def test_perturbations(data, tmp_path):
    claims, policies, _ = data
    failures = []
    for p in build_perturbations(claims, SYNTHETIC_DIR, tmp_path):
        r = process_claim(p.claim, policies, p.base_dir, use_dense=False, image_detector=p.detector)
        if not check(r.decision.model_dump(mode="json"), p.expect, p.degraded):
            failures.append((p.name, r.decision.decision, r.decision.route))
        assert validate_citations(r.decision, r.store, clause_ids()) == [], p.name
    assert not failures


def test_letter_for_each_decision(results):
    for r in results.values():
        letter = write_letter(r.decision)
        assert r.claim_id in letter and "PROJET" in letter


# --- Vraie photo + vrai detecteur YOLO dans la chaine ----------------------------------
def test_real_photo_through_chain_with_yolo(data, tmp_path):
    from vericlaim.agents.image_agent import DEFAULT_MODEL
    if not DEFAULT_MODEL.exists():
        pytest.skip("modele YOLO absent")
    pytest.importorskip("ultralytics")
    from evaluation.perturbations import _photo
    claims, policies, _ = data
    photo = tmp_path / "photo.jpg"
    _photo(photo, sharp=True)
    claim = json.loads(json.dumps(claims[0]))
    claim["attachments"] = [str(photo), "../sample-claim/repair-estimate.txt"]
    r = process_claim(claim, policies, SYNTHETIC_DIR, use_dense=False)
    image_steps = [s for s in r.steps if s.name.startswith("image:")]
    assert image_steps and image_steps[0].status == "ok"
    assert any(e.evidence_id.startswith("ev-image-photo-") for e in r.store.evidences)
    assert validate_citations(r.decision, r.store, clause_ids()) == []


# --- Vision dans la decision : une vraie photo sans dommage visible -----------------------
class _FixedDetector:
    def __init__(self, detections):
        self.detections, self.conf = detections, 0.25

    def detect(self, path):
        return self.detections


def _photo_claim(data, tmp_path):
    import numpy as np
    from PIL import Image
    claims, policies, _ = data
    rng = np.random.default_rng(0)
    photo = tmp_path / "photo.jpg"
    Image.fromarray((rng.random((480, 640, 3)) * 255).astype("uint8")).save(photo, quality=90)
    claim = json.loads(json.dumps(claims[0]))
    claim["attachments"] = [str(photo)] + [a for a in claim["attachments"] if not a.endswith(".svg")]
    return claim, policies


def test_real_photo_without_visible_damage_is_never_paid_automatically(data, tmp_path):
    """Si le detecteur ne voit aucun dommage sur la photo, le sinistre n'est pas confirme : revue."""
    from evaluation.perturbations import NoDamageDetector
    claim, policies = _photo_claim(data, tmp_path)
    r = process_claim(claim, policies, SYNTHETIC_DIR, use_dense=False, image_detector=NoDamageDetector())
    assert r.decision.route != "automatic"
    assert r.decision.needs_human_review
    assert any("declared_damage_not_visible" in s for s in r.store.consistency.issues)


def test_real_photo_with_confident_damage_can_be_automatic(data, tmp_path):
    """Avec un dommage detecte de facon sure, la photo confirme le sinistre : paiement automatique."""
    from vericlaim.agents.image_agent import Detection
    claim, policies = _photo_claim(data, tmp_path)
    det = _FixedDetector([Detection(label="bosse", confidence=0.9, rel_area=0.05, center=(0.3, 0.5))])
    r = process_claim(claim, policies, SYNTHETIC_DIR, use_dense=False, image_detector=det)
    assert (r.decision.decision, r.decision.route) == ("covered", "automatic")
    assert r.decision.eligible_amount_eur == 1550
