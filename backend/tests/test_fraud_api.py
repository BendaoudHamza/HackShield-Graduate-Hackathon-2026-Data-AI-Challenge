import hashlib

from sqlalchemy import select, text

from claimshield.db import FraudAssessment
from test_fraud_rules import snapshot
from test_policy_pipeline import CLAIMS, SCHEDULES, index, mock_store, post_store


def test_four_official_cases_and_policy_graph(intake_db, monkeypatch):
    client, conn = intake_db
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    image_hash = "abcd" * 16
    for claim, schedule, expected in zip(CLAIMS, SCHEDULES, ["low","unassessed","high","low"], strict=True):
        index(client,schedule)
        body = mock_store(claim)
        if any(a.endswith(".txt") for a in claim["attachments"]):
            body["evidences"].append({"evidence_id":"ev-estimate-date","source_type":"pdf","source_ref":"estimate#line=6",
                "claim":"Estimate issued on 18 November.","confidence":1,
                "attributes":{"field":"estimate_date","value":"2026-11-18"}})
        if any("left-side" in a for a in claim["attachments"]):
            body["evidences"].append({"evidence_id":"ev-shared-image","source_type":"image","source_ref":"damage-left-side.svg",
                "claim":"Same synthetic reference photo.","confidence":1,"attributes":{"field":"image_hash","value":image_hash}})
        path = post_store(client,body)
        fraud = client.get(path+"/fraud")
        assert fraud.status_code == 200, fraud.text
        assert fraud.json()["band"] == expected
        assert all(s["group"] != "history" for s in fraud.json()["signal_details"])
        graph = client.get(path+"/graph").json()
        assert any(n["data"]["kind"] == "policy_clause" for n in graph["nodes"])
        assert all(e["data"]["basis"] for e in graph["edges"])
        assert client.get(path+"/evidence").json()["fraud"] == body["fraud"]


def test_historical_duplicate_and_graph(intake_db, monkeypatch):
    client, conn = intake_db
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    body = snapshot([("form","vehicle_registration","XX TEST 04"),("form","incident_date","2026-10-03"),
                     ("pdf","repair_amount_eur",1890),("image","image_hash","abcd"*16)]).model_dump(mode="json")
    for cid in ("old","current"):
        body["claim_id"] = cid
        client.post("/api/v1/claims",json={"claim_id":cid}).raise_for_status()
        response = client.post(f"/api/v1/claims/{cid}/attachments",
                               files=[("files",("pdf-2.mock",b"same synthetic estimate","text/plain"))])
        assert response.status_code == 201
        path = post_store(client,body)
    result = client.get(path+"/fraud").json()
    assert result["band"] == "high"
    detail, = result["signal_details"]
    assert detail["type"] == "potential_duplicate"
    assert all(r["claim_id"] == "old" for r in detail["historical_evidence"])
    graph = client.get(path+"/graph").json()
    ids = {n["id"] for n in graph["nodes"]}
    assert len(ids) == len(graph["nodes"])
    assert all({e["source"],e["target"]} <= ids for e in graph["edges"])
    assert "potential_duplicate" in {e["label"] for e in graph["edges"]}
    assert result == client.get(path+"/fraud").json()
    assert conn.scalar(select(FraudAssessment.claim_id).where(FraudAssessment.claim_id=="current")) == "current"
    assert client.get("/api/v1/claims/old/fraud").json()["signals"] == []


def test_legitimate_reuse_and_frequency(intake_db):
    client, _ = intake_db
    for i in range(5):
        rows = [("form","vehicle_registration","TEST-A" if i != 1 else "TEST-B"),
                ("form","incident_date",f"2026-08-0{i+1}"),("image","image_hash","deadbeef"*8)]
        path = post_store(client,snapshot(rows, f"event-{i}").model_dump(mode="json"))
        res = client.get(path+"/fraud").json()
        if i < 4:
            assert res["signals"] == []
        else:
            assert [s["type"] for s in res["signal_details"]] == ["unusual_frequency"]
        if i == 1:
            assert any(e["label"]=="matches" for e in client.get(path+"/graph").json()["edges"])


def test_semantic_failure_preserves_confirmed_comparisons(intake_db,monkeypatch):
    from claimshield import provider
    client,_ = intake_db
    monkeypatch.setenv("GEMINI_API_KEY","test")
    monkeypatch.setenv("GEMINI_MODEL","mock")
    def fail(_):
        raise TimeoutError()
    monkeypatch.setattr(provider,"structured_workflow",fail)
    store = snapshot([("form","incident_description","Rear only"),("image","vehicle_damage","Front only"),
                      ("form","estimated_amount_eur",7200),("pdf","repair_amount_eur",500)])
    path = post_store(client,store.model_dump(mode="json"))
    res = client.get(path+"/fraud").json()
    assert res["assessment_status"] == "partial" and res["score"] == .55
    assert res["semantic_status"] == "provider_error"
    assert res["generation_calls"] == 0
    assert client.get("/api/v1/claims/missing/fraud").status_code == 404
