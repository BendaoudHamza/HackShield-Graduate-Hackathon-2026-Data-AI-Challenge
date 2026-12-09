import hashlib
import json
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from claimshield.api import app
from claimshield import reliability, telemetry
from claimshield.db import ModelInvocation
from claimshield.uploads import validate_file
from test_pipeline import stack as stack, official as official


def test_default_closed_expiry_and_redacted_logging(monkeypatch, caplog):
    client = TestClient(app)
    monkeypatch.delenv("INVESTIGATOR_GRANTS_JSON")
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/claims").status_code == 503
    token = "fixture-unlogged-marker"
    monkeypatch.setenv(
        "INVESTIGATOR_GRANTS_JSON",
        json.dumps(
            {
                "expired": {
                    "claims": ["*"],
                    "reviewer": True,
                    "sha256": hashlib.sha256(token.encode()).hexdigest(),
                    "expires_at": "2020-01-01T00:00:00Z",
                }
            }
        ),
    )
    caplog.set_level("INFO", logger="uvicorn.error")
    res = client.get("/api/v1/analytics", headers={"Authorization": "Bearer " + token})
    assert res.status_code == 401 and len(res.headers["x-trace-id"]) == 32
    assert token not in res.text and token not in caplog.text


@pytest.mark.parametrize(
    "name,media,data",
    [
        ("photo.png", "image/png", b"text"),
        ("contract.pdf", "application/pdf", b"invalid"),
        ("drawing.svg", "image/svg+xml", b'<svg><image href="other"/></svg>'),
        ("drawing.svg", "image/svg+xml", b'<svg><rect onclick="ignored"/></svg>'),
        ("../file.txt", "text/plain", b"text"),
        ("file.txt", "text/plain", b"binary\x00"),
        ("file.jpg", "text/plain", b"text"),
        ("form.json", "application/json", b"{}{}"),
    ],
)
def test_pre_storage_rejection(name, media, data):
    with pytest.raises(HTTPException):
        validate_file(name, media, data)


def test_retry_breaker_and_schema_errors(monkeypatch):
    monkeypatch.setattr(reliability, "_breakers", {})
    delays = []
    monkeypatch.setattr(reliability.time, "sleep", delays.append)

    def limited():
        response = httpx.Response(
            429, request=httpx.Request("POST", "https://example.invalid")
        )
        response.raise_for_status()

    for _ in range(2):
        with pytest.raises(httpx.HTTPStatusError):
            reliability.invoke("test", "generation", limited)
    assert len(delays) == 4 and all(0 < d <= 0.5 for d in delays)
    with pytest.raises(reliability.CircuitOpen):
        reliability.invoke("test", "generation", limited)
    monkeypatch.setattr(reliability.time, "monotonic", lambda: 10**12)
    assert (
        reliability.invoke("test", "generation", lambda: ("recovered", 1, 2))
        == "recovered"
    )

    def invalid():
        raise ValueError("schema")

    with pytest.raises(ValueError):
        reliability.invoke("test", "generation", invalid)
    assert len(delays) == 4


def test_metrics_from_events_and_attempts(stack, official, monkeypatch):
    client, bind = stack
    assert client.get("/ready").status_code == 200
    cid = "CLM-SYN-001"
    trace = uuid4().hex
    monkeypatch.setenv(
        "MODEL_PRICING_JSON",
        json.dumps({"fixture": {"input_per_million": "2", "output_per_million": "8"}}),
    )
    with Session(bind) as db:
        from claimshield.db import DecisionRecord

        job = db.get(DecisionRecord, cid).job_id
    with telemetry.span(
        claim_id=cid, job_id=job, agent="fixture-agent", trace_id=trace
    ):
        assert (
            reliability.invoke("fixture", "generation", lambda: ("a", 100, 25)) == "a"
        )
    scoped = (
        client.get("/api/v1/analytics", params={"claim_id": cid})
        .raise_for_status()
        .json()
    )
    assert scoped["processed_claims"] == 1 and scoped["route_rates"]["automatic"] == 1
    assert scoped["agent_stats"]["form"]["success_rate"] == 1
    assert Decimal(scoped["estimated_processing_usd"]) == Decimal("0.0004")
    with telemetry.span(
        claim_id=cid, job_id=job, agent="fixture-agent", trace_id=trace
    ):
        reliability.invoke("unpriced", "embedding", lambda: ([], None, 0))
    scoped = client.get("/api/v1/analytics", params={"claim_id": cid}).json()
    assert (
        scoped["estimated_processing_usd"] is None
        and scoped["processing_unpriced_calls"] == 1
    )
    with Session(bind) as db:
        assert (
            db.scalar(
                select(ModelInvocation).where(ModelInvocation.trace_id == trace)
            ).status
            == "success"
        )
    token = "one-synthetic"
    monkeypatch.setenv(
        "INVESTIGATOR_GRANTS_JSON",
        json.dumps(
            {
                "one": {
                    "claims": [cid],
                    "sha256": hashlib.sha256(token.encode()).hexdigest(),
                }
            }
        ),
    )
    headers = {"Authorization": "Bearer " + token}
    assert (
        client.get("/api/v1/analytics", headers=headers).json()["processed_claims"] == 1
    )
    assert (
        client.get(
            "/api/v1/analytics?claim_id=CLM-SYN-002", headers=headers
        ).status_code
        == 404
    )


def test_transaction_rollback_and_retry(stack):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from claimshield.db import DecisionRecord, DecisionVersion, InvestigationEvent
    from claimshield.pipeline import worker

    client, bind = stack
    cid = "rollback-" + uuid4().hex
    base = "/api/v1/claims/" + cid
    client.post("/api/v1/claims", json={"claim_id": cid}).raise_for_status()
    job = client.post(base + "/process").raise_for_status().json()["job_id"]

    def fail_publish(conn, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT INTO decisions "):
            raise OperationalError("publication", {}, ConnectionError())

    event.listen(bind, "before_cursor_execute", fail_publish)
    try:
        assert worker.run_one(bind)
    finally:
        event.remove(bind, "before_cursor_execute", fail_publish)
    with Session(bind) as db:
        assert db.get(DecisionRecord, cid) is None
        assert db.get(DecisionVersion, (cid, 1)) is None
    assert client.post(base + "/process?retry=true").json()["job_id"] == job
    assert worker.run_one(bind)
    with Session(bind) as db:
        assert (
            db.get(DecisionVersion, (cid, 1))
            and db.get(DecisionVersion, (cid, 2)) is None
        )
        assert db.scalar(
            select(InvestigationEvent).where(
                InvestigationEvent.claim_id == cid, InvestigationEvent.kind == "error"
            )
        )


def test_malformed_generation_records_reported_usage(monkeypatch):
    from types import SimpleNamespace
    from pydantic import BaseModel
    from claimshield import provider

    class Answer(BaseModel):
        choice: int

    class Model:
        def with_structured_output(self, *args, **kwargs):
            return self

        def invoke(self, messages):
            return {
                "raw": SimpleNamespace(
                    usage_metadata={"input_tokens": 17, "output_tokens": 9}
                ),
                "parsed": None,
                "parsing_error": ValueError(),
            }

    attempts = []
    monkeypatch.setattr(provider, "verified_model", lambda: "fixture")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setattr(provider, "ChatGoogleGenerativeAI", lambda **kwargs: Model())
    monkeypatch.setattr(telemetry, "finish", lambda *args: attempts.append(args))
    with pytest.raises(reliability.InvalidModelOutput):
        provider.structured_workflow(Answer).invoke([])
    assert len(attempts) == 1 and attempts[0][2] == "invalid_or_permanent"
    assert attempts[0][-2:] == (17, 9)
