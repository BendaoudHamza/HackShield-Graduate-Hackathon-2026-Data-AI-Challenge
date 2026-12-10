"""The arbiter must decide from the EvidenceStore alone."""
import builtins
import copy
import shutil

from vericlaim import arbiter, citations
from vericlaim.config import SYNTHETIC_DIR


def test_arbiter_without_raw_files(fast_pipeline, claims, tmp_path, monkeypatch):
    work = tmp_path / "raw"
    shutil.copytree(SYNTHETIC_DIR.parent, work)
    r = fast_pipeline.run(claims["CLM-SYN-001"], work / "synthetic-dataset")
    store, fraud = r["evidence_store"], r["decision"]["fraud_detail"]
    shutil.rmtree(work)  # raw pieces gone

    def no_io(*a, **k):
        raise AssertionError("arbiter tried to open a file")
    monkeypatch.setattr(builtins, "open", no_io)
    d = arbiter.decide(copy.deepcopy(store), fraud)
    assert d["decision"] == "covered"


def test_arbiter_module_has_no_io_imports():
    src = open(arbiter.__file__).read()
    for bad in ("import os", "pathlib", "open(", "requests", "urllib", "fitz", "PIL"):
        assert bad not in src


def test_invented_citation_rejected(fast_pipeline, claims):
    r = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    d = copy.deepcopy(r["decision"])
    d["citations"].append("ev-does-not-exist")
    rep = citations.check(d, r["evidence_store"], fast_pipeline.contract_ids)
    out = citations.enforce(d, rep)
    assert out["status"] == "citation_invalid" and out["route"] == "human_review" and out["rejected_output"]


def test_clause_not_in_contract_rejected(fast_pipeline, claims):
    r = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    d = copy.deepcopy(r["decision"])
    d["citations"].append("C-42")
    assert not citations.check(d, r["evidence_store"], fast_pipeline.contract_ids)["valid"]


def test_support_must_carry_attribute(fast_pipeline, claims):
    r = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    d = copy.deepcopy(r["decision"])
    d["supports"].append({"evidence_id": "ev-form-description", "used_for": "amount_eur"})
    assert not citations.check(d, r["evidence_store"], fast_pipeline.contract_ids)["valid"]
