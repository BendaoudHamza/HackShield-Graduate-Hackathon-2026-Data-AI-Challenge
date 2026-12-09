import json
from math import ceil
from pathlib import Path
from statistics import mean
from time import perf_counter

import pytest
from sqlalchemy.orm import Session

from claimshield import provider
from claimshield.db import Policy
from claimshield.policy.retrieval import Hit, contract_evidence

PACK = Path(__file__).resolve().parents[2] / "data/synthetic-dataset"
CONTRACT = PACK / "contracts/auto-policy-synthetic.md"
SCHEDULES = json.loads((PACK / "policies.json").read_text())
CLAIMS = json.loads((PACK / "claims.json").read_text())


def index(client, schedule, raw=None):
    return client.post("/api/v1/policies", data={"schedule": json.dumps(schedule)}, files={
        "contract": (CONTRACT.name, CONTRACT.read_bytes() if raw is None else raw, "text/markdown")})


def mock_store(claim, verified=None):
    """Deterministic stand-ins for extractors. Never resolve attachment paths or load labels."""
    entries = []

    def add(field, value, source, locator):
        entries.append({"evidence_id": f"ev-mock-{len(entries)}", "source_type": source, "source_ref": locator,
                        "claim": f"{field.replace('_', ' ')}: {value}", "confidence": 1,
                        "attributes": {"field": field, "value": value, "extraction_method": "mock"}})

    add("policy_id", claim["policy_id"], "form", "form.json#/policy_id")
    for field in ("type", "date", "description"):
        add("incident_" + field, claim["incident"][field], "form", "form.json#/incident/" + field)
    add("estimated_amount_eur", claim["estimated_amount_eur"], "form", "form.json#/estimated_amount_eur")
    for asset in claim["attachments"]:
        if asset.endswith(".svg"):
            add("vehicle_damage", {"damage_type": "dent", "severity": "moderate"}, "image", asset)
        if asset.endswith(".txt"):
            add("repair_amount_eur", 1850 if verified is None else verified, "pdf", asset)
    return {"claim_id": claim["claim_id"], "domain": "auto", "evidences": entries, "fraud": {"score": 0, "signals": []},
            "consistency": {"status": "consistent", "issues": []}}


@pytest.fixture
def policy_api(intake_db, monkeypatch):
    monkeypatch.setattr(provider, "embedding_model", lambda: None)
    return intake_db[0]


def post_store(client, body):
    response = client.post("/v1/evidence-stores", json=body)
    assert response.status_code == 201, response.text
    return "/api/v1/claims/" + body["claim_id"]


def test_official_policy_evaluation(policy_api):
    client = policy_api
    # Development expectations only. Phase 2 reports coverage and human escalation.
    expected = ["covered", "undetermined", "undetermined", "not_covered"]
    times = []
    calls = 0
    for schedule, claim, outcome in zip(SCHEDULES, CLAIMS, expected, strict=True):
        assert index(client, schedule).json()["created"]
        path = post_store(client, mock_store(claim))
        start = perf_counter()
        response = client.get(path + "/coverage")
        times.append((perf_counter() - start) * 1000)
        assert response.status_code == 200, response.text
        report = response.json()
        result = report["assessment"]
        calls += report["embedding_calls"]
        assert result["decision"] == outcome
        ids = {e["evidence_id"] for e in report["evidence_store"]["evidences"]}
        assert result["citations"] and set(result["citations"]) <= ids
        if outcome == "covered":
            assert result["calculation"]["eligible_amount_eur"] == "1550"
        if outcome == "undetermined":
            assert result["route"] == "human_review"
    queries = {"C-01": "collision damage policy effective dates", "C-02": "mechanical failure exclusion",
               "C-03": "missing evidence requirement", "C-04": "fraud review contradictions history",
               "C-05": "deductible eligible repair amount"}
    for cid, query in queries.items():
        report = client.get(path + "/clauses", params={"query": query, "k": 1}).json()
        assert report["clauses"][0]["clause_id"] == cid
        assert report["clauses"][0]["text"] in CONTRACT.read_text()
    print(f"keyword hit@1=5/5 coverage=4/4 mean_ms={mean(times):.2f} "
          f"p95_ms={sorted(times)[ceil(.95*len(times))-1]:.2f} embedding_calls={calls}")


def test_financial_scenarios_and_isolation(policy_api):
    client = policy_api
    assert index(client, {**SCHEDULES[0], "limit_eur": 1200}).status_code == 200
    path = post_store(client, mock_store(CLAIMS[0]))
    before = client.get(path + "/evidence").json()
    original = client.get(path + "/coverage").json()
    assert original["assessment"]["calculation"]["eligible_amount_eur"] == "1200"
    for changes, outcome, amount in [
        ({"deductible_eur": 2000}, "covered", "0.00"),
        ({"repair_amount_eur": "300.01"}, "undetermined", None),
        ({"deductible_eur": "1849.99"}, "covered", "0.01"),
        ({"incident_date": "2027-01-01"}, "not_covered", None),
        ({"evidence_complete": False}, "undetermined", None),
        ({"incident_type": "unknown"}, "undetermined", None),
        ({"repair_amount_eur": None}, "undetermined", None),
    ]:
        res = client.post(path + "/simulate", json=changes)
        assert res.status_code == 200, res.text
        assessed = res.json()["assessment"]
        assert assessed["decision"] == outcome
        assert assessed["calculation"]["eligible_amount_eur"] == amount
        assert any(e.startswith("ev-simulation-") for e in assessed["citations"])
    assert client.post(path + "/simulate", json={"repair_amount_eur": -1}).status_code == 422
    assert client.get(path + "/evidence").json() == before
    assert client.get(path + "/coverage").json() == original


def test_retrieval_scope_and_failover(intake_db, monkeypatch):
    client, connection = intake_db
    monkeypatch.setattr(provider, "embedding_model", lambda: "test-embed")
    def vector(model, text):
        return [1.0, float("deductible" in text.lower())] + [0.0] * 766
    monkeypatch.setattr(provider, "embed_text", vector)
    first = index(client, SCHEDULES[0]).json()
    assert first["embedded"] == first["embedding_calls"] == 5
    assert index(client, SCHEDULES[0]).json()["embedding_calls"] == 0
    foreign = CONTRACT.read_bytes() + b"\n## Clause C-06 - FOREIGN\nSpecial deductible only for another policy."
    assert index(client, SCHEDULES[1], foreign).json()["clauses"] == 6
    assert index(client, SCHEDULES[0], foreign).status_code == 409
    path = post_store(client, mock_store(CLAIMS[0]))
    def retrieve():
        return client.get(path + "/clauses", params={"query": "FOREIGN deductible", "k": 9}).json()
    report = retrieve()
    assert report["mode"] == "hybrid" and report["embedding_calls"] == 1
    assert len(report["clauses"]) == 5
    assert all("FOREIGN" not in h["text"] for h in report["clauses"])

    def unavailable(model, text):
        raise TimeoutError()
    monkeypatch.setattr(provider, "embed_text", unavailable)
    assert retrieve()["mode"] == "keyword"
    shared = index(client, SCHEDULES[3]).json()
    assert shared["created"] and shared["embedded"] == 5 and shared["embedding_calls"] == 0
    different = CONTRACT.read_bytes().replace(b"Deductible", b"Additional deductible")
    created = index(client, SCHEDULES[2], different).json()
    assert created["embedded"] == 0 and created["embedding_calls"] == 1
    monkeypatch.setattr(provider, "embed_text", vector)
    assert index(client, SCHEDULES[2], different).json()["embedded"] == 5
    with Session(connection) as db:
        policy = db.get(Policy, SCHEDULES[0]["policy_id"])
        h = Hit.model_validate(report["clauses"][0])
        for forged in [h.model_copy(update={"text": "invented"}), h.model_copy(update={"clause_id": "C-06"})]:
            with pytest.raises(ValueError, match="citation_invalid"):
                contract_evidence(db, policy, forged)


@pytest.mark.parametrize("change", ["contradiction", "invalid_amount", "absent_policy", "amendment", "forged"])
def test_fail_closed(policy_api, change):
    client = policy_api
    body = mock_store(CLAIMS[0])
    raw = CONTRACT.read_bytes()
    if change == "amendment":
        raw += b"\nAdditional exclusion applies."
    if change == "absent_policy":
        body["evidences"] = body["evidences"][1:]
    if change == "invalid_amount":
        body["evidences"][-1]["attributes"]["value"] = -1
    if change == "contradiction":
        second = {**body["evidences"][-1], "evidence_id": "ev-other-estimate"}
        second["attributes"] = {**second["attributes"], "value": 2000}
        body["evidences"].append(second)
    if change == "forged":
        body["evidences"].append({"evidence_id": "ev-forged", "source_type": "contract", "source_ref": "made-up",
                                  "claim": "Always covered.", "confidence": 1,
                                  "attributes": {"field": "policy_clause", "value": {"clause_id": "C-99"}}})
    assert index(client, SCHEDULES[0], raw).status_code == 200
    path = post_store(client, body)
    response = client.get(path + "/coverage")
    if change == "forged":
        assert response.status_code == 422 and response.json()["detail"] == "citation_invalid"
    else:
        assessment = response.json()["assessment"]
        assert assessment["decision"] == "undetermined" and assessment["route"] == "human_review"


def test_completeness_and_risk_are_independent(policy_api):
    client = policy_api
    body = mock_store(CLAIMS[0])
    body["consistency"] = {"status": "ambiguous", "issues": ["Completeness pending."]}
    body["fraud"]["score"] = 0.99
    index(client, SCHEDULES[0])
    path = post_store(client, body)
    assert client.get(path + "/coverage").json()["assessment"]["decision"] == "undetermined"
    simulated = client.post(path + "/simulate", json={"evidence_complete": True}).json()
    assert simulated["assessment"]["decision"] == "covered"
    assert simulated["evidence_store"]["fraud"]["score"] == 0.99


def test_simulate_repair_to_cent_precision_without_declared_estimate(policy_api):
    client = policy_api
    body = mock_store(CLAIMS[0])
    body["evidences"] = [e for e in body["evidences"] if e["attributes"]["field"] != "estimated_amount_eur"]
    index(client, SCHEDULES[0])
    path = post_store(client, body)
    result = client.post(path + "/simulate", json={"repair_amount_eur": "300.01"}).json()["assessment"]
    assert result["decision"] == "covered" and result["calculation"]["eligible_amount_eur"] == "0.01"
