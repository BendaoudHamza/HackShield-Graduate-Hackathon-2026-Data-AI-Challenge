"""Tests for v0.2 upgrades: saved run history, /api/runs, per-stage timings, audio cache/retry."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from vericlaim.agents.document_agent import _regex_extract_fields, parse_amount
from vericlaim.api.app import app
from vericlaim.api.run_store import RunStore, summarize
from vericlaim.config import get_settings
from vericlaim.llm import groq_client as gc
from vericlaim.llm.groq_client import GroqClient, GroqCloudError
from vericlaim.orchestrator import VeriClaimOrchestrator


def _rec(run_id: str, ts: str, review: bool = True) -> dict:
    return {
        "run_id": run_id,
        "timestamp": ts,
        "source_claim_id": "CLM-X",
        "perturbation": "none",
        "decision": {"claim_id": "CLM-X", "decision": "undetermined", "route": "human_review",
                     "fraud_score": 0.2, "eligible_amount_eur": 0.0, "needs_human_review": review},
    }


# ---------- RunStore ----------


def test_run_store_survives_restart(tmp_path: Path) -> None:
    store = RunStore(tmp_path, max_runs=10)
    store.add(_rec("aaaaaa0001", "2026-12-01T10:00:00"))
    store.add(_rec("aaaaaa0002", "2026-12-01T11:00:00"))
    store.update_review("aaaaaa0001", {"action": "approve", "reviewer": "R", "notes": "", "decided_at": "x"})

    reloaded = RunStore(tmp_path, max_runs=10)
    assert [r["run_id"] for r in reloaded.newest_first()] == ["aaaaaa0002", "aaaaaa0001"]
    assert reloaded.get("aaaaaa0001")["decision"]["human_review_disposition"]["action"] == "approve"


def test_run_store_evicts_oldest_and_deletes_its_file(tmp_path: Path) -> None:
    store = RunStore(tmp_path, max_runs=2)
    for i in range(3):
        store.add(_rec(f"bbbbbb000{i}", f"2026-12-01T1{i}:00:00"))
    assert len(store) == 2 and "bbbbbb0000" not in store
    assert sorted(p.stem for p in tmp_path.glob("*.json")) == ["bbbbbb0001", "bbbbbb0002"]


def test_run_store_skips_corrupt_and_foreign_files(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "evil.json").write_text(json.dumps({"run_id": "../../etc/passwd"}), encoding="utf-8")
    (tmp_path / "cccccc0001.json").write_text(json.dumps(_rec("cccccc0001", "2026-12-01")), encoding="utf-8")
    store = RunStore(tmp_path)
    assert [r["run_id"] for r in store.newest_first()] == ["cccccc0001"]


def test_run_store_memory_only_mode() -> None:
    store = RunStore(None)
    store.add(_rec("dddddd0001", "2026-12-01"))
    assert store.get("dddddd0001") is not None


def test_summarize_is_small() -> None:
    s = summarize(_rec("eeeeee0001", "2026-12-01"))
    assert s["claim_id"] == "CLM-X" and s["reviewed"] is False
    assert "evidence_store" not in s


# ---------- API ----------


def test_runs_endpoints_list_and_reopen() -> None:
    client = TestClient(app)
    rec = client.post("/api/run/CLM-SYN-001", json={"perturbation": "none"}).json()

    listing = client.get("/api/runs?limit=5").json()
    assert listing["total"] >= 1
    first = listing["items"][0]
    assert first["run_id"] == rec["run_id"]
    assert first["decision"] == "covered" and first["eligible_amount_eur"] == 1550.0

    full = client.get(f"/api/runs/{rec['run_id']}").json()
    assert full["evidence_store"]["claim_id"] == "CLM-SYN-001"
    assert client.get("/api/runs/ffffffffff").status_code == 404


def test_runs_are_written_to_the_configured_folder() -> None:
    client = TestClient(app)
    rec = client.post("/api/run/CLM-SYN-002", json={"perturbation": "none"}).json()
    runs_dir = get_settings().runs_dir
    assert runs_dir is not None and (runs_dir / f"{rec['run_id']}.json").exists()
    client.post(f"/api/review-queue/{rec['run_id']}", json={"action": "decline", "reviewer": "  Ana  "})
    saved = json.loads((runs_dir / f"{rec['run_id']}.json").read_text(encoding="utf-8"))
    assert saved["decision"]["human_review_disposition"]["reviewer"] == "Ana"


def test_health_reports_version_and_persistence() -> None:
    h = TestClient(app).get("/api/health").json()
    assert h["version"] == "0.2.0"
    assert h["runs_persisted"] is True


# ---------- Stage timings ----------


def test_stage_timings_cover_every_stage_in_order() -> None:
    claim = get_settings().project_root / "data" / "sample-claim" / "claim.json"
    _, decision = VeriClaimOrchestrator().process_claim_file(claim)
    timings = decision.telemetry.stage_timings_ms
    assert list(timings) == ["intake", "specialists", "fraud", "rag", "schema_gate", "arbiter", "guards_and_letter"]
    assert all(v >= 0 for v in timings.values())
    assert sum(timings.values()) <= decision.telemetry.total_latency_ms + 5


# ---------- Audio: cache + retry ----------


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gc.time, "sleep", lambda *_: None)


def _audio_client(tmp_path: Path, handler) -> GroqClient:
    settings = replace(get_settings(), api_key="gsk_test", cache_dir=tmp_path / "cache")
    client = GroqClient(settings)
    client._http = httpx.Client(base_url=settings.groq_base_url, transport=httpx.MockTransport(handler))
    return client


def test_audio_is_retried_then_cached(tmp_path: Path, no_sleep) -> None:
    audio = tmp_path / "statement.wav"
    audio.write_bytes(b"RIFF....fake-audio")
    hits = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        hits["n"] += 1
        if hits["n"] == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"text": " Rear bumper was hit. "})

    client = _audio_client(tmp_path, handler)
    text, tel = client.transcribe_audio(audio)
    assert text == "Rear bumper was hit." and tel.cached is False and hits["n"] == 2

    text2, tel2 = client.transcribe_audio(audio)
    assert text2 == text and tel2.cached is True and hits["n"] == 2  # served from cache


def test_audio_auth_error_fails_fast(tmp_path: Path, no_sleep) -> None:
    audio = tmp_path / "s.wav"
    audio.write_bytes(b"x")
    hits = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        hits["n"] += 1
        return httpx.Response(401, text="bad key")

    with pytest.raises(GroqCloudError, match="HTTP 401"):
        _audio_client(tmp_path, handler).transcribe_audio(audio)
    assert hits["n"] == 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1850", 1850.0),
        ("1850.00", 1850.0),
        ("1850,00", 1850.0),
        ("1,850.00", 1850.0),
        ("1.850,00", 1850.0),
        ("1 850,00", 1850.0),
        ("1\u202f850", 1850.0),
        ("12 345,67", 12345.67),
        ("12,5", 12.5),
    ],
)
def test_parse_amount_handles_french_and_english_styles(raw: str, expected: float) -> None:
    assert parse_amount(raw) == expected


def test_estimate_amount_with_thousands_separator_is_not_misread() -> None:
    # Before v0.2.0 this was read as 1.85 EUR and raised a false "amount deflated" signal
    fields = _regex_extract_fields("Reference: DEV-9\nTotal TTC: 1,850.00 EUR\nDate: 2026-11-18")
    assert fields["amount_eur"] == 1850.0 and fields["estimate_date"] == "2026-11-18"


@pytest.mark.parametrize(("route", "marker"), [("/guide", "Team Guide"), ("/learn", "Zero to Hero")])
def test_doc_pages_are_served(route: str, marker: str) -> None:
    res = TestClient(app).get(route)
    assert res.status_code == 200 and marker in res.text
    assert "<script src=\"http" not in res.text  # self-contained, works offline


def test_zero_to_hero_tabs_all_resolve() -> None:
    import re

    html = (get_settings().project_root / "docs" / "VeriClaim_Zero_to_Hero.html").read_text(encoding="utf-8")
    section_ids = set(re.findall(r'<section id="([a-z0-9-]+)"', html))
    nav_targets = set(re.findall(r'<a href="#([a-z0-9-]+)"><span class="n">', html))
    assert len(section_ids) >= 15 and nav_targets == section_ids
