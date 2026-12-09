import asyncio
import json
from decimal import Decimal
import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from claimshield.api import app
from claimshield.db import DecisionRecord, ProcessingJob, engine
from claimshield.pipeline import worker
from claimshield.pipeline.adapter import empty
from claimshield.pipeline.audit import packet
from claimshield.pipeline.blind import DecisionStore, arbitrate, audit_decision
from claimshield.pipeline.extract import Limits, extract_assets
from claimshield.policy.api import coverage_report
from claimshield.policy.coverage import Scenario, illustration_support
from claimshield.fraud.api import analyze
from evaluation.pipeline_smoke import run

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def stack():
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("requires PostgreSQL test service")
    url = make_url(os.environ["TEST_DATABASE_URL"])
    name = "phase4_" + uuid4().hex
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql("CREATE DATABASE " + name)
    try:
        with pytest.MonkeyPatch.context() as env:
            env.setenv(
                "DATABASE_URL",
                url.set(database=name).render_as_string(hide_password=False),
            )
            for key in ("GEMINI_API_KEY", "GEMINI_MODEL", "PIPELINE_LIMITS_JSON"):
                env.delenv(key, raising=False)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "alembic",
                    "-c",
                    "backend/alembic.ini",
                    "upgrade",
                    "head",
                ],
                check=True,
            )
            engine.cache_clear()
            try:
                yield TestClient(app,headers={"Authorization":"Bearer local-regression-fixture"}), engine()
            finally:
                engine().dispose()
                engine.cache_clear()
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql("DROP DATABASE " + name)
        admin.dispose()


@pytest.fixture(scope="module")
def official(stack):
    client, bind = stack
    stop = threading.Event()

    def consume():
        while not stop.is_set():
            if not worker.run_one(bind):
                stop.wait(0.05)

    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(consume)
        try:
            return run(client)
        finally:
            stop.set()
            task.result()


def test_end_to_end_and_native_fingerprints(official, stack):
    assert official["correct"] == 4
    assert official["claims"][0]["eligible_eur"] == 1550
    assert official["required_clauses_present"]
    assert official["citation_validity"] == 1
    assert official["agent_status_counts"] == {
        "form/success": 4,
        "image/success": 3,
        "pdf/success": 3,
    }
    client, _ = stack
    base = "/api/v1/claims/CLM-SYN-003"
    graph = client.get(base + "/graph").json()
    assert "Producer-reported fingerprint similarity" in json.dumps(graph)
    assert "duplicate_image_match" in client.get(base + "/evidence").text
    events = client.get(base + "/events", headers={"Last-Event-ID": "3"}).text
    assert events.startswith("id: 4\n") and "event: completed" in events


def test_packet_audits_and_offline_replay(official, stack, tmp_path):
    _, bind = stack
    with Session(bind) as db:
        record = db.get(DecisionRecord, "CLM-SYN-001")
        job = db.get(ProcessingJob, record.job_id)
        store = DecisionStore.model_validate(record.evidence_store)
        original = arbitrate(store)
        assert original.model_dump(mode="json") == record.payload
        for update in (
            {"citations": ["ev-missing"]},
            {"explanation": "unsupported assertion"},
        ):
            with pytest.raises(ValueError):
                audit_decision(store, original.model_copy(update=update))
        coverage = coverage_report(job.claim_id, db, Scenario(), False)
        fraud = analyze(db, job.claim_id).report
        forged = coverage["assessment"].model_copy(deep=True)
        forged.calculation["eligible_amount_eur"] = Decimal(0)
        with pytest.raises(ValueError, match="unsupported_coverage"):
            packet(db, job, {**coverage, "assessment": forged}, fraud)
        altered = coverage["evidence_store"].model_copy(deep=True)
        next(
            e for e in altered.evidences if e.attributes.get("field") == "policy_clause"
        ).attributes["value"]["text"] = "invented"
        from fastapi import HTTPException

        with pytest.raises(HTTPException):
            packet(db, job, {**coverage, "evidence_store": altered}, fraud)
        with pytest.raises(ValueError, match="ownership_invalid"):
            packet(db, job, coverage, {**fraud, "claim_id": "different"})
        hash_obs = next(
            e for e in store.evidences if e.attributes.get("field") == "image_hash"
        )
        hash_obs.attributes["value"]["sha256"] = "0" * 64
        assert not illustration_support(store)
        # Only the admitted JSON and four pure Python modules are distributed to this replay workspace.
        for rel in (
            "models.py",
            "decisions.py",
            "pipeline/blind.py",
            "pipeline/replay.py",
        ):
            target = tmp_path / "claimshield" / rel
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / "backend/claimshield" / rel, target)
        replay = subprocess.run(
            [sys.executable, "-m", "claimshield.pipeline.replay"],
            cwd=tmp_path,
            env={},
            input=json.dumps(record.evidence_store),
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(replay.stdout) == record.payload


def test_concurrent_enqueue_partial_failure_and_corrupt_audio(stack):
    client, bind = stack
    cid = "partial-" + uuid4().hex
    base = "/api/v1/claims/" + cid
    client.post("/api/v1/claims", json={"claim_id": cid}).raise_for_status()
    import io, wave
    wav=io.BytesIO()
    with wave.open(wav,"wb") as audio:
        audio.setparams((1,2,8000,0,"NONE","not compressed"))
        audio.writeframes(bytes(16000))
    files = [
        ("files", ("data.json", b'{"policy_id":"test"}', "application/json")),
        ("files", ("unreadable.txt", b"Unstructured notes without recognized fields", "text/plain")),
        ("files", ("voice.wav", wav.getvalue(), "audio/wav")),
    ]
    client.post(base + "/attachments", files=files).raise_for_status()
    with ThreadPoolExecutor(4) as pool:
        jobs = list(
            pool.map(
                lambda _: client.post(base + "/process").raise_for_status().json(),
                range(4),
            )
        )
    assert len({job["job_id"] for job in jobs}) == 1
    assert client.post(base + "/attachments", files=files).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: worker.run_one(bind), range(2))) == [
            False,
            True,
        ]
    assert client.post(base + "/process").status_code == 200
    decision = client.get(base + "/decision").raise_for_status().json()
    assert decision["route"] == "human_review" and decision["fraud_score"] is None
    evidence = client.get(base + "/evidence").json()["evidences"]
    assert any(e["attributes"]["field"] == "policy_id" for e in evidence)
    receipt = next(
        e for e in evidence if e["attributes"]["field"] == "processing_receipt"
    )
    assert {a["source_type"]: a["status"] for a in receipt["attributes"]["value"]} == {
        "form": "success",
        "audio": "failed",
        "pdf": "failed",
    }


def test_timeout_retries_and_bounded_concurrency():
    active = peak = 0

    async def runner(req, content):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.3 if content == b"slow" else 0.005)
            return empty("audio", "skipped", "model_unavailable")
        finally:
            active -= 1

    assets = [
        dict(
            asset_id=str(i),
            source_type="audio",
            filename="voice.wav",
            content=b"slow" if i == 0 else b"ok",
        )
        for i in range(4)
    ]
    rows = asyncio.run(
        extract_assets(
            "example", assets, Limits(concurrency=2, timeout=0.035, retries=1), runner
        )
    )
    assert peak == 2 and active == 0
    assert rows[0]["errors"] == ["timeout"] and rows[0]["attempts"] == 2
    assert all(r["attempts"] == 1 for r in rows[1:])


def test_audit_failure_is_durable_and_retriable(stack, monkeypatch):
    client, bind = stack
    cid = "retry-" + uuid4().hex
    base = "/api/v1/claims/" + cid
    client.post("/api/v1/claims", json={"claim_id": cid}).raise_for_status()
    jid = client.post(base + "/process").json()["job_id"]
    with monkeypatch.context() as m:

        def reject(*args):
            raise ValueError("citation_invalid")

        m.setattr(worker, "audit_decision", reject)
        assert worker.run_one(bind)
    assert client.get(base + "/decision").status_code == 409
    assert '"error": "validation_failed"' in client.get(base + "/events").text
    with Session(bind) as db:
        assert db.get(DecisionRecord, cid) is None
        assert db.get(ProcessingJob, jid).extraction is not None
    assert client.post(base + "/process?retry=true").json()["job_id"] == jid
    assert worker.run_one(bind)
    assert client.get(base + "/decision").json()["route"] == "human_review"


def test_live_claim_list_matches_frontend_type(intake_db):
    client, _ = intake_db
    for cid in ("ui-table-a", "ui-table-b"):
        client.post("/api/v1/claims", json={"claim_id": cid}).raise_for_status()
    items = client.get(
        "/api/v1/claims", params={"after": "ui-table-a", "limit": 1}
    ).json()
    assert items == [
        {"claim_id": "ui-table-b", "label": "ui-table-b", "origin": "live"}
    ]
    assert client.get("/api/v1/claims/ui-table-b").json() == {
        "claim_id": "ui-table-b",
        "domain": "auto",
    }


def test_merged_vision_adapter_keeps_numbered_detections(stack, monkeypatch):
    from claimshield.pipeline import adapter
    from extractors.damage import DetectionOutput
    from extractors.tests.test_damage import DENT, SCRATCH, FakeDetector
    from extractors.tests.test_vision import encode, request, scene
    from extractors.vision import InMemoryFingerprintIndex

    detector = FakeDetector(DetectionOutput(True, [DENT, SCRATCH], model="fixture", method="gemini"))
    monkeypatch.setattr(adapter, "GeminiDamageDetector", lambda: detector)
    monkeypatch.setattr(adapter, "Fingerprints", lambda db: InMemoryFingerprintIndex())
    result = asyncio.run(adapter.extract(request(), encode(scene())))
    assert result.status == "success"
    assert [e.evidence_id for e in result.evidences if e.attributes.field == "vehicle_damage"] == [
        "ev-image-photo-01-vehicle-damage-1", "ev-image-photo-01-vehicle-damage-2"
    ]


def test_pipeline_reads_scanned_estimate_with_page_citation(monkeypatch):
    from claimshield.pipeline import adapter
    from extractors.tests.test_ocr import ESTIMATE_PAGES, FakeReader, request, scanned_pdf, transcript

    reader = FakeReader(transcript(*ESTIMATE_PAGES))
    monkeypatch.setattr(adapter, "GeminiPageReader", lambda: reader)
    result = asyncio.run(adapter.extract(request(), scanned_pdf()))
    amount = next(e for e in result.evidences if e.attributes.field == "repair_amount_eur")
    assert amount.attributes.value == 1850
    assert amount.attributes.extraction_method == "gemini_ocr"
    assert amount.source_ref == "repair-estimate-scan.pdf#page=2"
