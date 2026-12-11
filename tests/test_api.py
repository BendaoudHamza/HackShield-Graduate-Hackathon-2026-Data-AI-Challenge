"""Comprehensive offline FastAPI integration tests for Phase 1 Backend API Adapter.

Frontend integration contract verified by this suite:
- Create runs: ``POST /api/runs/fixture/{claim_id}`` and ``POST /api/runs/submit`` -> HTTP 202 (``status='pending'``).
- Poll run status/results: ``GET /api/runs/{run_id}`` -> ``pending -> running -> completed | failed``.
- List runs & dashboard summary: ``GET /api/runs`` and ``GET /api/dashboard/summary``.
- Preview safe attachments: ``GET /api/runs/{run_id}/attachments/{attachment_id}``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.analysis.llm import LLMProviderError, LLMResponse
from vericlaim.api.app import app as default_app, create_app
from vericlaim.api.store import RunStore
from vericlaim.ingestion import load_synthetic_claim
from vericlaim.orchestration import ClaimsPipeline

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"
SAMPLE_SVG_PATH = REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg"
SAMPLE_ESTIMATE_PATH = REPO_ROOT / "data" / "sample-claim" / "repair-estimate.txt"

_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/(?:Users|home|tmp|var|etc)/)")


class _ScriptedBackend:
    def __init__(self, responses: list[LLMResponse | Exception]) -> None:
        self._responses = list(responses)
        self.calls: int = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        self.calls += 1
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _make_test_client(
    tmp_path: Path,
    *,
    env_content: str = "# empty\n",
    max_upload_bytes: int = 5 * 1024 * 1024,
    llm_backend_factory=None,
) -> tuple[TestClient, RunStore]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    env_file = tmp_path / ".env"
    env_file.write_text(env_content, encoding="utf-8")
    store = RunStore(upload_root=tmp_path / "uploads")
    test_app = create_app(
        run_store=store,
        env_path=env_file,
        max_upload_bytes=max_upload_bytes,
        llm_backend_factory=llm_backend_factory,
    )
    return TestClient(test_app), store


def _assert_no_host_paths_or_secrets(payload: Any, *, forbidden_tokens: tuple[str, ...] = ()) -> None:
    dumped = json.dumps(payload, ensure_ascii=False)
    assert not _ABS_PATH_RE.search(dumped), f"Host absolute path leaked in response: {dumped[:400]}"
    assert str(REPO_ROOT).replace("\\", "/") not in dumped
    for tok in forbidden_tokens:
        assert tok not in dumped, f"Secret token leaked in response: {tok!r}"


# ---------------------------------------------------------------------------
# 1–5. Startup, CORS, System Status, Policies & Fixtures
# ---------------------------------------------------------------------------


def test_app_startup_and_cors_allowlist(tmp_path):
    assert default_app.title == "VeriClaim API"

    client, _ = _make_test_client(tmp_path)
    with client:
        # Allowed Vite dev origins
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            resp = client.options(
                "/api/system/status",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert resp.status_code == 200
            assert resp.headers.get("access-control-allow-origin") == origin

        # Disallowed external origin
        blocked = client.options(
            "/api/system/status",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert blocked.headers.get("access-control-allow-origin") is None


def test_system_status_and_secret_redaction(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    # Without credentials
    client_no_key, _ = _make_test_client(tmp_path / "no_key")
    with client_no_key:
        r = client_no_key.get("/api/system/status")
        assert r.status_code == 200
        data = r.json()
        assert data["live_llm_available"] is False
        assert data["configured_model"] is None
        assert data["default_llm_mode"] == "deterministic"
        assert data["default_early_exit_mode"] == "shadow"
        assert data["default_shadow_evidence_agent"] is False
        assert data["persistence_mode"] == "in_memory_ephemeral"
        _assert_no_host_paths_or_secrets(data)

    # With server-side credentials in .env -> reports availability & model, NEVER the API key!
    secret = "sk_super_secret_hackathon_key_987654321"
    client_with_key, _ = _make_test_client(
        tmp_path / "with_key",
        env_content=(
            f"LLM_API_KEY={secret}\n"
            "LLM_MODEL=gpt-4o-mini\n"
            "LLM_BASE_URL=https://api.openai.com/v1\n"
        ),
    )
    with client_with_key:
        r2 = client_with_key.get("/api/system/status")
        assert r2.status_code == 200
        data2 = r2.json()
        assert data2["live_llm_available"] is True
        assert data2["configured_model"] == "gpt-4o-mini"
        assert data2["configured_base_url"] == "https://api.openai.com/v1"
        _assert_no_host_paths_or_secrets(data2, forbidden_tokens=(secret, "987654321"))


def test_policy_catalogue_and_fixture_list_endpoints(tmp_path):
    client, _ = _make_test_client(tmp_path)
    with client:
        pol_resp = client.get("/api/policies")
        assert pol_resp.status_code == 200
        pol_data = pol_resp.json()
        assert pol_data["available_clause_ids"] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
        policy_ids = {p["policy_id"] for p in pol_data["policies"]}
        assert {"POL-SYN-AUTO-001", "POL-SYN-AUTO-002", "POL-SYN-AUTO-003", "POL-SYN-AUTO-004"}.issubset(
            policy_ids
        )
        _assert_no_host_paths_or_secrets(pol_data)

        fix_resp = client.get("/api/fixtures/claims")
        assert fix_resp.status_code == 200
        fix_data = fix_resp.json()
        fixture_ids = {f["claim_id"] for f in fix_data["fixtures"]}
        assert {"CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"}.issubset(fixture_ids)
        assert fix_data["total"] == len(fix_data["fixtures"]) >= 4
        _assert_no_host_paths_or_secrets(fix_data)


# ---------------------------------------------------------------------------
# 6–9. Fixture Run Lifecycle, Polling, Unknown Fixture & Invalid Options
# ---------------------------------------------------------------------------


def test_fixture_run_lifecycle_polling_and_dashboard_summary(tmp_path):
    client, _ = _make_test_client(tmp_path)
    with client:
        # POST creates an asynchronous run and returns HTTP 202 with initial pending status.
        create_resp = client.post("/api/runs/fixture/CLM-SYN-001", json={})
        assert create_resp.status_code == 202
        created = create_resp.json()
        run_id = created["run_id"]
        assert created["status"] == "pending"
        assert created["claim_id"] == "CLM-SYN-001"
        assert created["execution_metadata"]["llm_mode"] == "deterministic"
        assert created["execution_metadata"]["early_exit_mode"] == "shadow"
        assert created["execution_metadata"]["shadow_evidence_agent"] is False
        assert len(created["attachments"]) == 2
        _assert_no_host_paths_or_secrets(created)

        # Poll GET /api/runs/{run_id} -> completed with full ClaimPipelineResult.
        poll_resp = client.get(f"/api/runs/{run_id}")
        assert poll_resp.status_code == 200
        completed = poll_resp.json()
        assert completed["status"] == "completed"
        assert completed["error"] is None
        result = completed["result"]
        assert result is not None
        assert result["claim_id"] == "CLM-SYN-001"
        assert result["early_exit_used"] is False
        assert result["final_decision"]["coverage_decision"] == "covered"
        assert result["final_decision"]["fraud_risk"] == "low"
        assert result["final_decision"]["final_route"] == "automatic"
        assert result["final_decision"]["eligible_amount_eur"] == 1550.0
        assert result["shadow_evidence_diagnostic"] is None
        _assert_no_host_paths_or_secrets(completed)

        # List runs & dashboard summary reflect the completed run.
        list_resp = client.get("/api/runs?limit=10&offset=0")
        assert list_resp.status_code == 200
        list_data = list_resp.json()
        assert list_data["total"] == 1
        assert list_data["runs"][0]["run_id"] == run_id

        dash_resp = client.get("/api/dashboard/summary")
        assert dash_resp.status_code == 200
        dash = dash_resp.json()
        assert dash["total_runs"] == 1
        assert dash["status_counts"]["completed"] == 1
        assert dash["coverage_counts"]["covered"] == 1
        assert dash["fraud_risk_counts"]["low"] == 1
        assert dash["route_counts"]["automatic"] == 1


def test_unknown_fixture_and_invalid_execution_options_rejected(tmp_path):
    client, _ = _make_test_client(tmp_path)
    with client:
        # Unknown fixture -> 404 structured error envelope
        r_404 = client.post("/api/runs/fixture/CLM-DOES-NOT-EXIST", json={})
        assert r_404.status_code == 404
        err_404 = r_404.json()
        assert err_404["error_code"] == "not_found"
        assert "CLM-DOES-NOT-EXIST" in err_404["message"]

        # Invalid llm_mode -> 422
        r_bad_mode = client.post(
            "/api/runs/fixture/CLM-SYN-001",
            json={"llm_mode": "magic"},
        )
        assert r_bad_mode.status_code == 422
        assert r_bad_mode.json()["error_code"] == "invalid_input"

        # Secret/API key in request body forbidden by extra="forbid" -> 422
        r_secret_body = client.post(
            "/api/runs/fixture/CLM-SYN-001",
            json={"llm_mode": "deterministic", "api_key": "sk_never_accept_client_keys"},
        )
        assert r_secret_body.status_code == 422
        assert r_secret_body.json()["error_code"] == "invalid_input"
        _assert_no_host_paths_or_secrets(
            r_secret_body.json(), forbidden_tokens=("sk_never_accept_client_keys",)
        )


# ---------------------------------------------------------------------------
# 10–16. Multipart Claim Submission, Upload Limits, Safe Previews & Path Traversal
# ---------------------------------------------------------------------------


def test_multipart_claim_submission_and_safe_attachment_preview(tmp_path):
    client, store = _make_test_client(tmp_path)
    svg_bytes = SAMPLE_SVG_PATH.read_bytes()
    est_bytes = SAMPLE_ESTIMATE_PATH.read_bytes()

    claim_payload = {
        "claim_id": "CLM-API-SUBMIT-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident_date": "2026-11-17",
        "incident_type": "collision",
        "location": "Paris",
        "description": "Choc latéral côté conducteur (portière avant gauche) en stationnement.",
        "declared_amount_eur": 1850.0,
    }

    with client:
        resp = client.post(
            "/api/runs/submit",
            data={
                "claim": json.dumps(claim_payload),
                "options": json.dumps(
                    {
                        "llm_mode": "deterministic",
                        "early_exit_mode": "shadow",
                        "shadow_evidence_agent": True,
                    }
                ),
            },
            files=[
                ("files", ("../../evil-dir/damage-left-side.svg", svg_bytes, "image/svg+xml")),
                ("files", ("repair-estimate.txt", est_bytes, "text/plain")),
            ],
        )
        assert resp.status_code == 202
        created = resp.json()
        run_id = created["run_id"]
        assert created["status"] == "pending"
        assert created["claim_id"] == "CLM-API-SUBMIT-001"
        assert created["execution_metadata"]["source_kind"] == "submitted"
        assert created["execution_metadata"]["shadow_evidence_agent"] is True
        assert len(created["attachments"]) == 2
        _assert_no_host_paths_or_secrets(created)

        # Verify uploaded files were stored under server-generated names inside the per-run sandbox.
        sandbox = store.upload_root / run_id
        stored_names = {p.name for p in sandbox.iterdir()}
        for att in created["attachments"]:
            assert f"{att['attachment_id']}{att['extension']}" in stored_names
            assert ".." not in att["display_name"]

        # Poll completed result.
        done = client.get(f"/api/runs/{run_id}").json()
        assert done["status"] == "completed"
        assert done["result"]["final_decision"]["coverage_decision"] == "covered"
        assert done["result"]["final_decision"]["final_route"] == "automatic"
        assert done["result"]["shadow_evidence_diagnostic"]["status"] == "succeeded"
        _assert_no_host_paths_or_secrets(done)

        # Preview uploaded SVG -> MUST be text/plain + attachment disposition (never executable inline SVG!).
        svg_att = next(a for a in created["attachments"] if a["extension"] == ".svg")
        svg_prev = client.get(svg_att["preview_url"])
        assert svg_prev.status_code == 200
        assert svg_prev.headers["content-type"].startswith("text/plain")
        assert "attachment;" in svg_prev.headers["content-disposition"]
        assert svg_prev.headers["x-content-type-options"] == "nosniff"
        assert svg_prev.content == svg_bytes

        # Preview uploaded TXT -> text/plain + nosniff.
        txt_att = next(a for a in created["attachments"] if a["extension"] == ".txt")
        txt_prev = client.get(txt_att["preview_url"])
        assert txt_prev.status_code == 200
        assert txt_prev.headers["content-type"].startswith("text/plain")
        assert txt_prev.headers["x-content-type-options"] == "nosniff"
        assert txt_prev.content == est_bytes


def test_upload_validation_missing_disallowed_empty_and_size_limit(tmp_path):
    client, _ = _make_test_client(tmp_path, max_upload_bytes=128)
    valid_claim = json.dumps(
        {
            "policy_id": "POL-SYN-AUTO-001",
            "incident_date": "2026-11-17",
            "incident_type": "collision",
            "description": "Front left fender scratch.",
            "declared_amount_eur": 500.0,
        }
    )

    with client:
        # 1. Missing files -> 400
        r_no_files = client.post("/api/runs/submit", data={"claim": valid_claim})
        assert r_no_files.status_code == 400
        assert r_no_files.json()["error_code"] == "invalid_input"

        # 2. Disallowed extension (.html / .exe) -> 400
        r_html = client.post(
            "/api/runs/submit",
            data={"claim": valid_claim},
            files=[("files", ("payload.html", b"<script>alert(1)</script>", "text/html"))],
        )
        assert r_html.status_code == 400
        assert r_html.json()["error_code"] == "invalid_input"

        # 3. Empty 0-byte upload -> 400
        r_empty = client.post(
            "/api/runs/submit",
            data={"claim": valid_claim},
            files=[("files", ("empty.txt", b"", "text/plain"))],
        )
        assert r_empty.status_code == 400
        assert r_empty.json()["error_code"] == "invalid_input"

        # 4. File exceeding max_upload_bytes (128 bytes) -> 413
        r_big = client.post(
            "/api/runs/submit",
            data={"claim": valid_claim},
            files=[("files", ("big.txt", b"A" * 200, "text/plain"))],
        )
        assert r_big.status_code == 413
        assert r_big.json()["error_code"] == "invalid_input"

        # 5. Malformed JSON in claim field -> 400
        r_bad_json = client.post(
            "/api/runs/submit",
            data={"claim": "{bad json"},
            files=[("files", ("ok.txt", b"Reference: X\n", "text/plain"))],
        )
        assert r_bad_json.status_code == 400
        assert r_bad_json.json()["error_code"] == "invalid_input"


def test_attachment_path_traversal_cross_run_access_and_missing_resources(tmp_path):
    client, _ = _make_test_client(tmp_path)
    with client:
        run_a = client.post("/api/runs/fixture/CLM-SYN-001", json={}).json()
        run_b = client.post("/api/runs/fixture/CLM-SYN-002", json={}).json()
        att_a_id = run_a["attachments"][0]["attachment_id"]

        # 1. Path traversal attempts -> blocked (400 on our route, or 404 when HTTP client collapses ..)
        r_raw_dotdot = client.get(f"/api/runs/{run_a['run_id']}/attachments/../../etc/passwd")
        assert r_raw_dotdot.status_code in (400, 404)
        assert "root:" not in r_raw_dotdot.text

        for bad_id in (
            "%2e%2e%2f%2e%2e%2fetc%2fpasswd",
            "..\\..\\pyproject.toml",
            "att-1234567890ab/%2e%2e/%2e%2e/secret",
            "repair-estimate.txt",
        ):
            r_trav = client.get(f"/api/runs/{run_a['run_id']}/attachments/{bad_id}")
            assert r_trav.status_code == 400
            assert r_trav.json()["error_code"] == "invalid_input"

        # 2. Cross-run attachment access (run_a's attachment_id requested under run_b) -> 404
        r_cross = client.get(f"/api/runs/{run_b['run_id']}/attachments/{att_a_id}")
        assert r_cross.status_code == 404
        assert r_cross.json()["error_code"] == "not_found"

        # 3. Missing run -> 404
        r_no_run = client.get("/api/runs/run-doesnotexist")
        assert r_no_run.status_code == 404
        assert r_no_run.json()["error_code"] == "not_found"

        # 4. Missing valid-format attachment ID -> 404
        r_no_att = client.get(f"/api/runs/{run_a['run_id']}/attachments/att-000000000000")
        assert r_no_att.status_code == 404
        assert r_no_att.json()["error_code"] == "not_found"


# ---------------------------------------------------------------------------
# 17–20. Live Mode Config Errors, Scripted Live Execution & Failed Job Isolation
# ---------------------------------------------------------------------------


def test_live_mode_missing_config_fails_clearly_and_never_falls_back_silently(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    client, _ = _make_test_client(tmp_path)
    with client:
        r = client.post(
            "/api/runs/fixture/CLM-SYN-001",
            json={"llm_mode": "live"},
        )
        assert r.status_code == 400
        body = r.json()
        assert body["error_code"] == "invalid_input"
        assert "LLM_MODEL" in body["message"] or "LLM_API_KEY" in body["message"]
        _assert_no_host_paths_or_secrets(body)


def test_live_mode_with_scripted_backend_and_failed_job_error_sanitization(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    # Derive a valid GeneratorOutput payload matching CLM-SYN-001 adapted IDs.
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    base_res = ClaimsPipeline(early_exit_mode="disabled").run(claim)
    baseline = analyze_evidence_consistency(base_res.evidence_store)
    gen_json = json.dumps(
        {
            "claim_id": "CLM-SYN-001",
            "incident_category": baseline.incident_category,
            "relevance_assessments": [r.model_dump() for r in baseline.relevance],
            "consistency_findings": [f.model_dump() for f in baseline.findings],
            "limitations": list(baseline.limitations),
        },
        ensure_ascii=False,
    )
    ref_json = json.dumps(
        {
            "claim_id": "CLM-SYN-001",
            "decision": "approved",
            "justification": "Analyse validée.",
            "critiques": [],
            "corrections": [],
            "corrected_output": None,
            "rejection_reason": None,
            "confidence": None,
            "requires_human_review": False,
        },
        ensure_ascii=False,
    )

    # Case A: Successful scripted live run through FastAPI background lifecycle.
    ok_backend = _ScriptedBackend(
        [
            LLMResponse(content=gen_json, prompt_tokens=120, completion_tokens=50),
            LLMResponse(content=ref_json, prompt_tokens=180, completion_tokens=40),
        ]
    )
    secret = "sk_live_server_secret_000111"
    client_ok, _ = _make_test_client(
        tmp_path / "live_ok",
        env_content=f"LLM_API_KEY={secret}\nLLM_MODEL=scripted-test-model\n",
        llm_backend_factory=lambda _cfg: ok_backend,
    )
    with client_ok:
        r_create = client_ok.post("/api/runs/fixture/CLM-SYN-001", json={"llm_mode": "live"})
        assert r_create.status_code == 202
        rid = r_create.json()["run_id"]
        assert r_create.json()["execution_metadata"]["llm_mode"] == "live"
        assert r_create.json()["execution_metadata"]["llm_model"] == "scripted-test-model"

        r_done = client_ok.get(f"/api/runs/{rid}").json()
        assert r_done["status"] == "completed"
        assert ok_backend.calls == 2
        assert r_done["result"]["final_analysis"]["total_metrics"]["llm_calls"] == 2
        _assert_no_host_paths_or_secrets(r_done, forbidden_tokens=(secret,))

    # Case B: Failing LLM backend updates RunStore to status='failed' (never stuck in 'running')
    # and redacts both secret tokens and host filesystem paths!
    fail_backend = _ScriptedBackend(
        [
            LLMProviderError(
                "extraction_failed",
                f"Upstream error with {secret} at C:\\Users\\secret\\file.txt",
            )
        ]
    )
    client_fail, _ = _make_test_client(
        tmp_path / "live_fail",
        env_content=f"LLM_API_KEY={secret}\nLLM_MODEL=scripted-test-model\n",
        llm_backend_factory=lambda _cfg: fail_backend,
    )
    with client_fail:
        r_create_f = client_fail.post("/api/runs/fixture/CLM-SYN-001", json={"llm_mode": "live"})
        assert r_create_f.status_code == 202
        rid_f = r_create_f.json()["run_id"]

        r_failed = client_fail.get(f"/api/runs/{rid_f}").json()
        assert r_failed["status"] == "failed"
        assert r_failed["result"] is None
        assert r_failed["error"]["error_code"] == "extraction_failed"
        assert "[REDACTED]" in r_failed["error"]["message"]
        assert "[PATH_REDACTED]" in r_failed["error"]["message"]
        _assert_no_host_paths_or_secrets(r_failed, forbidden_tokens=(secret,))


def test_multipart_multiple_raster_and_pdf_attachments_preview_headers(tmp_path):
    """Verify multi-attachment raster JPG/PNG + digital PDF submission and safe preview headers."""
    import io

    from PIL import Image
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    from vericlaim.agents.image_analysis import ImageAnalysisAgent
    from vericlaim.agents.pdf_analysis import PDFAnalysisAgent

    store = RunStore(upload_root=tmp_path / "uploads")
    env_file = tmp_path / ".env"
    env_file.write_text("# empty\n", encoding="utf-8")
    test_app = create_app(
        run_store=store,
        env_path=env_file,
        image_agent=ImageAnalysisAgent(),
        pdf_agent=PDFAnalysisAgent(),
    )

    jpg_buf = io.BytesIO()
    Image.new("RGB", (120, 90), color=(80, 100, 120)).save(jpg_buf, format="JPEG")
    png_buf = io.BytesIO()
    Image.new("RGB", (120, 90), color=(140, 120, 100)).save(png_buf, format="PNG")

    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 11 Tf 50 780 Td 16 TL "
        b"(Reference: DEV-MULTI-01) Tj T* (Zone: portiere avant gauche) Tj "
        b"T* (Montant total TTC: 1850 EUR) Tj T* (Date du devis: 2026-11-18) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    pdf_buf = io.BytesIO()
    writer.write(pdf_buf)

    claim_payload = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident_date": "2026-11-17",
        "incident_type": "collision",
        "location": "Lyon",
        "description": "Choc lateral sur portiere avant gauche.",
        "declared_amount_eur": 1850.0,
        "reported_by": "policyholder",
    }

    with TestClient(test_app) as client:
        resp = client.post(
            "/api/runs/submit",
            data={
                "claim": json.dumps(claim_payload),
                "options": json.dumps(
                    {
                        "llm_mode": "deterministic",
                        "early_exit_mode": "shadow",
                        "shadow_evidence_agent": False,
                    }
                ),
            },
            files=[
                ("files", ("front_view.jpg", jpg_buf.getvalue(), "image/jpeg")),
                ("files", ("side_view.png", png_buf.getvalue(), "image/png")),
                ("files", ("estimate.pdf", pdf_buf.getvalue(), "application/pdf")),
            ],
        )
        assert resp.status_code == 202
        created = resp.json()
        assert created["claim_id"].startswith("CLM-WEB-")
        assert len(created["attachments"]) == 3
        _assert_no_host_paths_or_secrets(created)

        done = client.get(f"/api/runs/{created['run_id']}").json()
        assert done["status"] == "completed"
        assert len(done["result"]["pdf_outputs"]) == 1
        assert done["result"]["pdf_outputs"][0]["status"] == "extracted"

        jpg_att = next(a for a in created["attachments"] if a["extension"] == ".jpg")
        jpg_resp = client.get(jpg_att["preview_url"])
        assert jpg_resp.status_code == 200
        assert jpg_resp.headers["content-type"] == "image/jpeg"
        assert "content-disposition" not in jpg_resp.headers
        assert jpg_resp.headers["x-content-type-options"] == "nosniff"

        pdf_att = next(a for a in created["attachments"] if a["extension"] == ".pdf")
        pdf_resp = client.get(pdf_att["preview_url"])
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert "attachment;" in pdf_resp.headers["content-disposition"]
        assert pdf_resp.headers["x-content-type-options"] == "nosniff"
