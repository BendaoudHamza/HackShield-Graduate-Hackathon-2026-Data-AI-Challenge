"""Failure points of the API, the ingest layer, the orchestrator and the CLI.

Each test pins a behaviour that must hold: malformed input becomes a human-review decision or a clear error, a failing
stage never stops the decision, and attachments are only read from the claim's folder or the kit data folder.
"""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import vericlaim.api as api  # noqa: E402
from vericlaim import cli, orchestrator  # noqa: E402
from vericlaim.ingest.adapters import ClaimLoadError, load_claims, load_policies, parse_entry  # noqa: E402
from vericlaim.orchestrator import RunConfig, run_batch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "data" / "synthetic-dataset"
SVG = (ROOT / "data" / "sample-claim" / "damage-left-side.svg").read_bytes()


def _kit_entry(claim_id: str = "CLM-SYN-001") -> dict:
    return next(c for c in json.loads((SYN / "claims.json").read_text(encoding="utf-8"))
                if c["claim_id"] == claim_id)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.chdir(ROOT)  # contract and policy paths are relative to the repository
    return TestClient(api.app, raise_server_exceptions=False)


def _post(client, claim_id: str, form: bytes, files: list[tuple[str, tuple]] | None = None, name="claim.json"):
    parts = [("claim_form", (name, io.BytesIO(form), "application/json"))] + (files or [])
    return client.post("/claims", data={"claim_id": claim_id}, files=parts)


def _kit_form(claim_id: str = "P-1", **changes) -> bytes:
    return json.dumps([dict(_kit_entry(), claim_id=claim_id, **changes)]).encode()


# --- API: request handling ------------------------------------------------------------------------

def test_missing_claim_form_is_rejected(client):
    r = client.post("/claims", data={"claim_id": "P-1"})
    assert r.status_code == 422


def test_empty_claim_id_is_rejected(client):
    r = _post(client, "", _kit_form())
    assert r.status_code == 422


def test_empty_claim_form_is_reported_as_human_review_not_a_crash(client):
    r = _post(client, "P-1", b"")
    assert r.status_code == 201
    body = r.json()["decision"]
    assert body["route"] == "human_review"
    assert "invalid_input" in body["error_states"]


def test_unknown_policy_goes_to_human_review(client):
    r = _post(client, "P-1", _kit_form(policy_id="POL-SYN-AUTO-999"))
    assert r.status_code == 201
    assert r.json()["decision"]["route"] == "human_review"


def test_upload_filename_cannot_escape_the_claim_folder(client, tmp_path):
    evil = ("../../evil.svg", io.BytesIO(SVG), "image/svg+xml")
    r = _post(client, "P-1", _kit_form(), files=[("images", evil)])
    assert r.status_code == 201
    stored = [p for p in (tmp_path / "uploads").rglob("*") if p.is_file()]
    assert stored, "the upload should be stored"
    assert all((tmp_path / "uploads" / "P-1") in p.parents for p in stored)
    assert not (tmp_path / "evil.svg").exists()


def test_resubmission_replaces_the_previous_files(client, tmp_path):
    _post(client, "P-1", _kit_form(), files=[("images", ("a.svg", io.BytesIO(SVG), "image/svg+xml"))])
    assert (tmp_path / "uploads" / "P-1" / "images" / "01-a.svg").is_file()
    r = _post(client, "P-1", _kit_form())
    assert r.status_code == 201
    assert not (tmp_path / "uploads" / "P-1" / "images" / "01-a.svg").exists()


def test_json_with_a_byte_order_mark_is_accepted(client):
    r = _post(client, "P-1", b"\xef\xbb\xbf" + _kit_form())
    assert r.status_code == 201


def test_negative_claimed_amount_is_invalid_input(client):
    r = _post(client, "P-1", _kit_form(estimated_amount_eur=-500))
    assert "invalid_input" in r.json()["decision"]["error_states"]


def test_nan_claimed_amount_is_invalid_input(client):
    r = _post(client, "P-1", _kit_form(estimated_amount_eur=float("nan")))  # json.dumps writes the NaN token
    assert "invalid_input" in r.json()["decision"]["error_states"]


# --- ingest: field validation ---------------------------------------------------------------------

@pytest.mark.parametrize("changes", [
    {"incident": {**_kit_entry()["incident"], "date": "2026-13-45"}},
    {"incident": {**_kit_entry()["incident"], "date": ""}},
    {"declared_at": "yesterday"},
    {"estimated_amount_eur": "abc"},
    {"estimated_amount_eur": -1},
    {"estimated_amount_eur": float("nan")},
    {"estimated_amount_eur": float("inf")},
])
def test_invalid_field_values_become_load_errors(changes):
    entry = {**_kit_entry(), **changes}
    assert isinstance(parse_entry(entry, 0), ClaimLoadError)


def test_zero_claimed_amount_is_allowed():
    assert not isinstance(parse_entry({**_kit_entry(), "estimated_amount_eur": 0}, 0), ClaimLoadError)


def test_missing_policy_id_is_a_load_error():
    entry = {k: v for k, v in _kit_entry().items() if k != "policy_id"}
    result = parse_entry(entry, 0)
    assert isinstance(result, ClaimLoadError)
    assert "policy_id" in result.message


def test_a_non_object_entry_is_a_load_error():
    assert isinstance(parse_entry("not a claim", 0), ClaimLoadError)


def test_attachments_must_be_a_list():
    entry = {**_kit_entry(), "attachments": "files/x.svg"}
    assert isinstance(parse_entry(entry, 0), ClaimLoadError)


def test_attachment_outside_the_claim_folder_is_not_read(tmp_path):
    claims = tmp_path / "claims.json"
    claims.write_text(json.dumps([{**_kit_entry(), "attachments": ["/etc/hosts"]}]), encoding="utf-8")
    att = load_claims(claims)[0].claim.attachments[0]
    assert att.exists is False


def test_parent_directory_attachment_is_not_read(tmp_path):
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.txt").write_text("not for the claim", encoding="utf-8")
    folder = tmp_path / "claim"
    folder.mkdir()
    claims = folder / "claims.json"
    claims.write_text(json.dumps([{**_kit_entry(), "attachments": ["../outside/secret.txt"]}]), encoding="utf-8")
    att = load_claims(claims)[0].claim.attachments[0]
    assert att.exists is False


def test_an_invalid_policy_record_is_skipped(tmp_path):
    good = json.loads((SYN / "policies.json").read_text(encoding="utf-8"))
    path = tmp_path / "policies.json"
    path.write_text(json.dumps(good + [{"policy_id": "BROKEN"}]), encoding="utf-8")
    policies = load_policies(path)
    assert "BROKEN" not in policies
    assert set(policies) == {p["policy_id"] for p in good}


# --- orchestrator: a stage must never stop the decision -------------------------------------------

def test_a_crashing_specialist_is_recorded_and_the_decision_is_still_made(monkeypatch):
    def boom(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(orchestrator, "run_document", boom)
    results = run_batch(SYN / "claims.json", SYN / "policies.json", None, RunConfig(use_detector=False))
    assert len(results) == len(json.loads((SYN / "claims.json").read_text(encoding="utf-8")))
    failed = [s for res in results for s in res.store.stage_results if s.stage == "document_agent"]
    assert failed, "the document stage should have run for the kit claims"
    assert all(s.status == "failed" and s.error_state == "extraction_failed" and "RuntimeError" in s.message
               for s in failed)
    for res in results:
        assert res.decision.decision in {"covered", "not_covered", "undetermined"}


def test_a_slow_specialist_times_out_without_blocking_the_decision(monkeypatch):
    real = orchestrator.run_document

    def slow(*args, **kwargs):
        time.sleep(0.5)
        return real(*args, **kwargs)

    monkeypatch.setattr(orchestrator, "run_document", slow)
    results = run_batch(SYN / "claims.json", SYN / "policies.json", None,
                        RunConfig(use_detector=False, specialist_timeout_s=0.05))
    first = results[0]
    assert any(s.stage == "document_agent" and "timeout" in (s.message or "") for s in first.store.stage_results)
    assert first.decision.decision in {"covered", "not_covered", "undetermined"}


# --- CLI ------------------------------------------------------------------------------------------

def test_cli_run_writes_a_decision_per_kit_claim(tmp_path):
    out = tmp_path / "out"
    code = cli.main(["run", "--claims", str(SYN / "claims.json"), "--policies", str(SYN / "policies.json"),
                     "--out", str(out), "--no-vision"])
    assert code == 0
    for claim in json.loads((SYN / "claims.json").read_text(encoding="utf-8")):
        assert (out / claim["claim_id"] / "decision.json").is_file()


def test_cli_run_with_a_missing_claims_file_fails_clearly(tmp_path):
    args = ["run", "--claims", str(tmp_path / "missing.json"), "--out", str(tmp_path / "out"), "--no-vision"]
    code = cli.main(args)
    assert code != 0
    assert not (tmp_path / "out").exists()
