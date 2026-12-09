"""Blind arbiter, invented citations, and perturbations (missing file, bad date, unreadable file)."""
import builtins
import copy
import pathlib

from vericlaim.arbiter import decide
from vericlaim.pipeline import process_claim
from vericlaim.schemas import Decision


def run(raw, env):
    return process_claim(raw, env["policies"], env["clauses"], env["ds"])


def test_arbiter_is_blind_to_raw_files(env, monkeypatch):
    _, store = run(env["claims"]["CLM-SYN-001"], env)

    def boom(*a, **k):
        raise AssertionError("arbiter touched the filesystem")

    monkeypatch.setattr(builtins, "open", boom)
    monkeypatch.setattr(pathlib.Path, "read_text", boom)
    monkeypatch.setattr(pathlib.Path, "read_bytes", boom)
    d = decide(store, env["clauses"])
    assert d.decision == "covered"


def test_invented_citation_is_rejected(env):
    def lying_arbiter(store, clauses):
        d = decide(store, clauses)
        d.citations.append("ev-does-not-exist")
        return d

    d, _ = process_claim(env["claims"]["CLM-SYN-001"], env["policies"], env["clauses"], env["ds"], arbiter=lying_arbiter)
    assert d.status == "citation_invalid" and d.route == "human_review" and d.needs_human_review
    assert "ev-does-not-exist" in d.errors[0]


def test_perturbation_missing_file_goes_to_review(env):
    raw = copy.deepcopy(env["claims"]["CLM-SYN-001"])
    raw["attachments"] = ["../sample-claim/does-not-exist.txt"]
    d, _ = run(raw, env)
    assert d.route == "human_review" and d.decision == "undetermined"
    assert "C-03" in d.citations


def test_perturbation_unreadable_estimate(env, tmp_path):
    (tmp_path / "bad.txt").write_text("contenu sans montant", encoding="utf-8")
    raw = copy.deepcopy(env["claims"]["CLM-SYN-001"])
    raw["attachments"] = [str(tmp_path / "bad.txt")]
    d, store = run(raw, env)
    assert d.route == "human_review" and "extraction_failed" in d.errors
    assert any(e.evidence_id.startswith("ev-extraction-failed") for e in store.evidences)


def test_perturbation_date_after_policy_end(env):
    raw = copy.deepcopy(env["claims"]["CLM-SYN-001"])
    raw["incident"]["date"] = "2027-02-01"
    d, _ = run(raw, env)
    assert d.decision in {"not_covered", "undetermined"} and "C-01" in d.citations


def test_invalid_input_and_unknown_policy(env):
    d, store = run({"claim_id": "X1", "policy_id": "POL-SYN-AUTO-001"}, env)
    assert d.status == "invalid_input" and d.route == "human_review" and store is None
    raw = copy.deepcopy(env["claims"]["CLM-SYN-001"])
    raw["policy_id"] = "NOPE"
    d, _ = run(raw, env)
    assert d.status == "invalid_input"


def test_decision_schema_roundtrip(env):
    d, _ = run(env["claims"]["CLM-SYN-001"], env)
    assert Decision.model_validate_json(d.model_dump_json()) == d
