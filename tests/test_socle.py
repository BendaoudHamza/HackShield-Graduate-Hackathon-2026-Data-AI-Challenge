"""Tests du socle : schemas, chargement des donnees du starter, citations."""
import json

import pytest
from pydantic import ValidationError

from vericlaim.evidence_store import (
    CitationInvalid,
    check_citations,
    load_store,
    save_store,
    validate_citations,
)
from vericlaim.loader import (
    REPO_ROOT,
    load_claims,
    load_clauses,
    load_expected,
    load_policies,
    resolve_attachments,
)
from vericlaim.schemas import Evidence, EvidenceStore

SAMPLE_STORE = REPO_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"
JSON_SCHEMA = REPO_ROOT / "contracts" / "evidence-store.schema.json"


# ---------------------------------------------------------------- schemas ---
def test_sample_store_valide_pour_pydantic():
    store = load_store(SAMPLE_STORE)
    assert store.claim_id == "CLM-DEMO-001"
    assert len(store.evidences) == 6
    assert "ev-form-incident-date" in store.ids()


def test_sample_store_valide_pour_le_schema_json_du_starter():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(JSON_SCHEMA.read_text(encoding="utf-8"))
    data = json.loads(SAMPLE_STORE.read_text(encoding="utf-8"))
    jsonschema.validate(instance=data, schema=schema)


def test_store_ecrit_par_pydantic_reste_conforme_au_schema_json(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(JSON_SCHEMA.read_text(encoding="utf-8"))
    store = load_store(SAMPLE_STORE)
    out = tmp_path / "store.json"
    save_store(store, out)
    jsonschema.validate(instance=json.loads(out.read_text(encoding="utf-8")), schema=schema)


def test_evidence_id_invalide_refuse():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="EV_1", source_type="form", claim="x", confidence=0.5)


def test_confiance_hors_bornes_refusee():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev-x", source_type="form", claim="x", confidence=1.5)


def test_source_type_inconnu_refuse():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev-x", source_type="video", claim="x", confidence=0.5)


def test_champ_inconnu_refuse():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev-x", source_type="form", claim="x", confidence=0.5, bidon=1)


def test_identifiant_de_preuve_en_double_refuse():
    store = EvidenceStore(claim_id="CLM-T")
    e = Evidence(evidence_id="ev-a", source_type="form", claim="x", confidence=1)
    store.add(e)
    with pytest.raises(ValueError):
        store.add(e)


# ----------------------------------------------------------------- donnees ---
def test_quatre_cas_charges_avec_leur_police():
    claims = load_claims()
    policies = load_policies()
    assert [c.claim_id for c in claims] == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    for c in claims:
        assert c.policy_id in policies


def test_resultats_attendus_alignes_sur_les_cas():
    claims = {c.claim_id for c in load_claims()}
    assert set(load_expected()) == claims


def test_clauses_du_contrat_decoupees():
    clauses = load_clauses()
    assert [c.clause_id for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert "Collision damage" in clauses[0].title
    assert clauses[4].text  # la clause C-05 a bien un texte


def test_citations_attendues_existent_dans_le_contrat():
    clause_ids = {c.clause_id for c in load_clauses()}
    for exp in load_expected().values():
        assert set(exp.required_citations) <= clause_ids


def test_pieces_jointes_resolues():
    claims = {c.claim_id: c for c in load_claims()}
    refs = resolve_attachments(claims["CLM-SYN-001"])
    assert {r.suffix for r in refs} == {".svg", ".txt"}
    assert all(r.exists for r in refs)
    # CLM-SYN-002 : pas de devis, une seule piece jointe (image)
    refs2 = resolve_attachments(claims["CLM-SYN-002"])
    assert [r.suffix for r in refs2] == [".svg"]


def test_piece_manquante_signalee_sans_exception():
    claim = load_claims()[0].model_copy(update={"attachments": ["../sample-claim/n-existe-pas.pdf"]})
    refs = resolve_attachments(claim)
    assert len(refs) == 1 and refs[0].exists is False


# ---------------------------------------------------------------- citations ---
def test_citations_valides_acceptees():
    store = load_store(SAMPLE_STORE)
    clauses = load_clauses()
    report = check_citations(["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"], store, clauses)
    assert report.ok and report.missing == []
    validate_citations(["ev-form-incident-date", "C-01"], store, clauses)  # ne leve pas


def test_citation_de_preuve_inventee_rejetee():
    store = load_store(SAMPLE_STORE)
    with pytest.raises(CitationInvalid) as exc:
        validate_citations(["ev-form-incident-date", "ev-preuve-inventee"], store, load_clauses())
    assert exc.value.missing == ["ev-preuve-inventee"]


def test_citation_de_clause_inventee_rejetee():
    store = load_store(SAMPLE_STORE)
    report = check_citations(["C-99", "C-01"], store, load_clauses())
    assert report.missing == ["C-99"] and report.valid == ["C-01"]


def test_identifiant_mal_forme_rejete():
    store = load_store(SAMPLE_STORE)
    report = check_citations(["n'importe quoi", ""], store, load_clauses())
    assert len(report.missing) == 2
