"""Tests for evaluation runner, live perturbations, SQLite review, and FastAPI endpoints."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vericlaim.api import app
from vericlaim.config import get_settings
from vericlaim.eval import EvaluationRunner
from vericlaim.storage import SQLiteClaimStore


@pytest.mark.asyncio
async def test_full_evaluation_suite_passes_all_held_out_and_perturbations(tmp_path: Path) -> None:
    settings = get_settings().model_copy(
        update={
            "offline_mode": True,
            "results_dir": tmp_path / "results",
        }
    )
    runner = EvaluationRunner(settings=settings)
    report = await runner.run(export_artifacts=True)

    summary = report["summary"]
    assert summary["decision_accuracy"] == 1.0
    assert summary["core_route_accuracy"] == 1.0
    assert summary["route_accuracy"] >= 0.90
    assert summary["held_out_route_accuracy"] == 1.0
    assert summary["invalid_citation_rate"] == 0.0
    assert 0.75 <= summary["fraud_f1"] < 1.0
    assert summary["ocr_scanned_pdf_pass_rate"] == 1.0
    assert (tmp_path / "results" / "eval_report.json").exists()
    assert (tmp_path / "results" / "eval_report.md").exists()
    assert (tmp_path / "results" / "eval_report.pdf").exists()


def test_sqlite_human_review_workflow(tmp_path: Path) -> None:
    import asyncio

    from vericlaim.ingestion import load_synthetic_dataset
    from vericlaim.orchestrator import VeriClaimOrchestrator

    db_path = tmp_path / "test.sqlite3"
    settings = get_settings().model_copy(
        update={
            "offline_mode": True,
            "sqlite_path": db_path,
            "telemetry_path": tmp_path / "telemetry.jsonl",
        }
    )
    syn002 = next(
        b for b in load_synthetic_dataset(settings.synthetic_dir) if b.claim_id == "CLM-SYN-002"
    )
    orchestrator = VeriClaimOrchestrator(settings=settings, persist=True)
    asyncio.run(orchestrator.process_bundle(syn002))

    store = SQLiteClaimStore(db_path)
    queue = store.list_records(only_review_queue=True)
    assert len(queue) == 1
    assert queue[0].claim_id == "CLM-SYN-002"
    assert queue[0].status == "pending"

    ok = store.submit_human_review(
        "CLM-SYN-002",
        reviewer_decision="request_repair_quote",
        reviewer_notes="Devis manquant demande au client.",
    )
    assert ok is True
    updated = store.list_records(only_review_queue=True)
    assert updated[0].status == "reviewed"
    assert updated[0].reviewer_decision == "request_repair_quote"


def test_fastapi_health_and_fixture_endpoints(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("VERICLAIM_OFFLINE_MODE", "true")
    settings = get_settings()
    settings.sqlite_path = tmp_path / "api_test.sqlite3"
    settings.telemetry_path = tmp_path / "api_telemetry.jsonl"

    client = TestClient(app)
    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["schema_exists"] is True
    assert ready.json()["contract_exists"] is True

    run_res = client.post("/claims/run-fixture/CLM-SYN-001")
    assert run_res.status_code == 200
    body = run_res.json()
    assert body["claim_id"] == "CLM-SYN-001"
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550.0

    # Live perturbation endpoint (drop_estimate -> human_review + C-03)
    pert_res = client.post("/claims/run-fixture/CLM-SYN-001?perturbation=drop_estimate")
    assert pert_res.status_code == 200
    assert pert_res.json()["decision"]["route"] == "human_review"

    # Multipart upload endpoint
    import json as _json

    claim_payload = {
        "claim_id": "CLM-UPLOAD-TEST",
        "domain": "auto",
        "estimated_amount_eur": 1850,
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact"},
        "policy": {
            "policy_id": "POL-UP-1",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "coverage": ["collision_damage"],
            "deductible_eur": 300,
        },
    }
    svg_bytes = (settings.sample_claim_path.parent / "damage-left-side.svg").read_bytes()
    txt_bytes = (settings.sample_claim_path.parent / "repair-estimate.txt").read_bytes()
    up_res = client.post(
        "/claims/upload",
        data={"claim_json": _json.dumps(claim_payload)},
        files=[
            ("files", ("damage-left-side.svg", svg_bytes, "image/svg+xml")),
            ("files", ("repair-estimate.txt", txt_bytes, "text/plain")),
        ],
    )
    assert up_res.status_code == 200
    assert up_res.json()["decision"]["decision"] == "covered"
    assert up_res.json()["decision"]["eligible_amount_eur"] == 1550.0

    # Fixture preview endpoints
    att_res = client.get("/fixtures/CLM-DEMO-001/attachments")
    assert att_res.status_code == 200
    assert any(a["filename"] == "damage-left-side.svg" for a in att_res.json())

    svg_res = client.get("/fixtures/files/damage-left-side.svg")
    assert svg_res.status_code == 200
    assert "<svg" in svg_res.text

    # VehiDE & LLM probe endpoints
    probe_res = client.get("/llm/probe")
    assert probe_res.status_code == 200
    assert "reachable" in probe_res.json()

    vehide_res = client.post("/eval/vehide?limit=5")
    assert vehide_res.status_code == 200
    assert vehide_res.json()["status"] in {"not_downloaded", "completed"}

    latest_res = client.get("/eval/latest")
    assert latest_res.status_code == 200
    if latest_res.json() is not None:
        assert "summary" in latest_res.json()

    # Built Next.js static frontend served at '/'
    if (settings.project_root / "frontend" / "out" / "index.html").exists():
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "VeriClaim" in root_res.text

    get_settings.cache_clear()
