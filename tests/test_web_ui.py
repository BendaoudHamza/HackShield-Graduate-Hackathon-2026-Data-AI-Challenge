"""Tests for the web portal (src/vericlaim/api/static/index.html) and the API calls it makes.

These check that the page is wired to the API correctly: every element the script looks up
exists, every endpoint it calls exists, every value the API can return has a plain-language
label in the page, and the full check -> review -> upload flow works end to end.
"""

from __future__ import annotations

import re
import typing

from fastapi.testclient import TestClient
import pytest

from vericlaim.api.app import MAX_UPLOAD_FILES, STATIC_DIR, RunClaimRequest, app
from vericlaim.models.schemas import ClaimDecision, ErrorCode, EvidenceItem

PAGE = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
SCRIPT = re.search(r"<script>(.*)</script>", PAGE, re.S).group(1)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def _literal_values(annotation) -> set[str]:
    return set(typing.get_args(annotation))


# ---------- Static checks on the page ----------


def test_dashboard_is_served(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Check a car insurance claim" in r.text


def test_page_has_no_external_dependencies() -> None:
    """The page must work offline (e.g. at a demo with bad Wi-Fi): no CDN scripts or styles."""
    assert not re.search(r'<script[^>]+src=["\']https?://', PAGE)
    assert not re.search(r'<link[^>]+href=["\']https?://', PAGE)


def test_every_element_the_script_uses_exists() -> None:
    ids_in_html = set(re.findall(r'\bid="([^"$]+)"', PAGE))
    used = set(re.findall(r"\$\('([a-zA-Z0-9_-]+)'\)", SCRIPT))
    missing = used - ids_in_html
    assert not missing, f"Script looks up element ids that are not in the HTML: {missing}"


def test_every_api_path_the_page_calls_exists() -> None:
    routes = {getattr(r, "path", "") for r in app.routes}
    called = set(re.findall(r"api\(`?'?(/api/[a-z-]+)", SCRIPT))
    assert called, "expected the page to call the API"
    for path in called:
        assert any(route == path or route.startswith(path + "/") for route in routes), path


def test_test_scenarios_match_the_api() -> None:
    block = re.search(r"const SCENARIOS = \[(.*?)\n    \];", SCRIPT, re.S)
    assert block, "SCENARIOS list not found in page script"
    page_values = set(re.findall(r"^\s+\['([a-z_]+)',", block.group(1), re.M))
    api_values = _literal_values(RunClaimRequest.model_fields["perturbation"].annotation)
    assert page_values == api_values


@pytest.mark.parametrize(
    ("dictionary", "values"),
    [
        ("DECISION", _literal_values(ClaimDecision.model_fields["decision"].annotation)),
        ("ROUTE", _literal_values(ClaimDecision.model_fields["route"].annotation)),
        ("ERRORS", {e.value for e in ErrorCode}),
        ("SOURCE", _literal_values(EvidenceItem.model_fields["source_type"].annotation)),
    ],
)
def test_every_api_value_has_a_plain_language_label(dictionary: str, values: set[str]) -> None:
    block = re.search(rf"const {dictionary} = \{{(.*?)\n    \}};", SCRIPT, re.S)
    assert block, f"{dictionary} dictionary not found in page script"
    labelled = set(re.findall(r"^\s+([a-z_]+):", block.group(1), re.M))
    assert values <= labelled, f"{dictionary} is missing labels for {values - labelled}"


def test_page_escapes_dynamic_text() -> None:
    """Claim text comes from users (uploads), so the page must escape it before inserting HTML."""
    assert "const esc = " in SCRIPT
    assert "${esc(d.explanation)}" in SCRIPT
    assert "${esc(e.claim)}" in SCRIPT


# ---------- End-to-end flows the page relies on ----------


def test_catalog_has_what_the_sample_cards_show(client: TestClient) -> None:
    data = client.get("/api/catalog").json()
    assert data["claims"]
    for c in data["claims"]:
        for key in ("claim_id", "category", "description", "estimated_amount_eur", "incident_type"):
            assert key in c
    assert {"C-01", "C-05"} <= set(data["contract_clauses"])
    assert {"title", "body"} <= set(data["contract_clauses"]["C-01"])


def test_run_record_has_every_field_the_result_view_reads(client: TestClient) -> None:
    rec = client.post("/api/run/CLM-SYN-001", json={"perturbation": "none"}).json()
    for key in ("run_id", "timestamp", "perturbation", "raw_claim", "attachments", "evidence_store", "decision", "expected"):
        assert key in rec
    d = rec["decision"]
    for key in (
        "claim_id", "decision", "route", "fraud_score", "fraud_signals", "eligible_amount_eur",
        "citations", "clause_citations", "confidence", "error_states", "explanation",
        "draft_letter", "blind_arbiter_verified", "telemetry",
    ):
        assert key in d
    assert {"total_latency_ms", "calls"} <= set(d["telemetry"])
    store = rec["evidence_store"]
    assert store["evidences"] and {"status", "issues"} <= set(store["consistency"])
    assert {"decision", "route"} <= set(rec["expected"])
    # Attachment previews must be loadable by the browser
    for att in rec["attachments"]:
        assert client.get(att["url"]).status_code == 200


def test_reference_chips_point_to_real_evidence(client: TestClient) -> None:
    """Explanation tags (ev-... / C-..) become clickable chips; each must resolve to an item."""
    rec = client.post("/api/run/CLM-SYN-001", json={"perturbation": "none"}).json()
    ev_ids = {e["evidence_id"] for e in rec["evidence_store"]["evidences"]}
    clause_ids = set(rec["decision"]["clause_citations"])
    for cite in rec["decision"]["citations"]:
        if cite.startswith("C-"):
            assert cite in clause_ids or f"ev-contract-{cite.lower()}" in ev_ids
        else:
            assert cite in ev_ids


def test_review_flow_records_reviewer_and_notes(client: TestClient) -> None:
    rec = client.post("/api/run/CLM-SYN-003", json={"perturbation": "none"}).json()
    assert rec["decision"]["needs_human_review"] is True

    queue = client.get("/api/review-queue").json()["items"]
    assert rec["run_id"] in {i["run_id"] for i in queue}

    r = client.post(
        f"/api/review-queue/{rec['run_id']}",
        json={"action": "request_info", "reviewer": "Test Adjuster", "notes": "Need dated invoice"},
    )
    assert r.status_code == 200
    disp = r.json()["decision"]["human_review_disposition"]
    assert disp["action"] == "request_info"
    assert disp["reviewer"] == "Test Adjuster"
    assert disp["notes"] == "Need dated invoice"
    assert disp["decided_at"]


def test_review_unknown_run_is_404(client: TestClient) -> None:
    r = client.post("/api/review-queue/does-not-exist", json={"action": "approve"})
    assert r.status_code == 404
    assert "detail" in r.json()  # the page shows this text to the user


def test_upload_flow(client: TestClient, tmp_path) -> None:
    est = tmp_path / "repair-estimate.txt"
    est.write_text("Repair estimate DEV-T1\nZone: left side\nTotal: 1850 EUR\nDate: 2026-11-21\n", encoding="utf-8")
    with est.open("rb") as fh:
        r = client.post(
            "/api/upload",
            data={
                "incident_date": "2026-11-21",
                "incident_type": "collision",
                "description": "<b>Lateral</b> impact on left door while parking.",
                "estimated_amount_eur": "1850",
                "policy_id": "POL-SYN-AUTO-001",
            },
            files=[("files", ("repair-estimate.txt", fh, "text/plain"))],
        )
    assert r.status_code == 200
    rec = r.json()
    assert rec["perturbation"] == "custom_upload"
    assert rec["raw_claim"]["claim_id"].startswith("CLM-CUSTOM-")
    assert rec["decision"]["decision"] in {"covered", "not_covered", "undetermined"}


def test_upload_rejects_too_many_files(client: TestClient) -> None:
    files = [("files", (f"f{i}.txt", b"x", "text/plain")) for i in range(MAX_UPLOAD_FILES + 1)]
    r = client.post("/api/upload", files=files)
    assert r.status_code == 413
    assert "At most" in r.json()["detail"]


def test_evaluation_endpoint_shape(client: TestClient) -> None:
    data = client.get("/api/evaluation").json()
    if not data["available"]:
        pytest.skip("No evaluation summary generated")
    s = data["summary"]
    m = s["combined_metrics"]
    for key in ("decision_accuracy", "route_accuracy", "valid_citation_rate", "human_review_rate", "fraud_metrics", "latency_ms", "cost_usd"):
        assert key in m
    assert s["official_cases"]


# ---------- Claim workspace features ----------


def test_status_filter_covers_every_decision() -> None:
    select = re.search(r'<select[^>]*id="status-filter"[^>]*>(.*?)</select>', PAGE, re.S)
    assert select, "status filter not found"
    options = set(re.findall(r'<option value="([a-z_]+)"', select.group(1)))
    decisions = _literal_values(ClaimDecision.model_fields["decision"].annotation)
    assert decisions | {"all", "unchecked"} == options


def test_check_all_and_deep_links_are_wired() -> None:
    assert "function runAll()" in SCRIPT and "/api/run/${encodeURIComponent(c.claim_id)}" in SCRIPT
    # A copied link (#/claims/<claim>/<run>) must reopen that exact run
    assert "#/claims/${encodeURIComponent(current)}/${encodeURIComponent(record.run_id)}" in SCRIPT
    assert "split('/')[3]" in SCRIPT


def test_deep_linked_run_is_fetchable(client: TestClient) -> None:
    rec = client.post("/api/run/CLM-SYN-001", json={"perturbation": "none"}).json()
    again = client.get(f"/api/runs/{rec['run_id']}").json()
    assert again["decision"]["eligible_amount_eur"] == rec["decision"]["eligible_amount_eur"]
    summary = client.get("/api/runs?limit=5").json()["items"][0]
    # The claim list groups runs by source claim and shows the fraud score
    assert {"source_claim_id", "perturbation", "decision", "fraud_score"} <= set(summary)


def test_payout_breakdown_reads_the_estimate_and_deductible(client: TestClient) -> None:
    rec = client.post("/api/run/CLM-SYN-001", json={"perturbation": "none"}).json()
    evs = {e["evidence_id"]: e for e in rec["evidence_store"]["evidences"]}
    estimate = next(e["attributes"]["amount_eur"] for e in evs.values() if e["source_type"] == "pdf" and e["attributes"].get("amount_eur") is not None)
    deductible = evs["ev-form-policy-coverage"]["attributes"]["deductible_eur"]
    assert rec["decision"]["eligible_amount_eur"] == estimate - deductible  # what the page shows as "Payable"
