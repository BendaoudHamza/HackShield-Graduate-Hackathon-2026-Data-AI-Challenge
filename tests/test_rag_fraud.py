from vericlaim import fraud
from vericlaim.contract_rag import ClauseRetriever


def test_clauses_parsed():
    assert [c.clause_id for c in ClauseRetriever().clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]


def test_retrieval_topics():
    r = ClauseRetriever()
    assert r.search("deductible subtracted eligible repair amount")[0][0].clause_id == "C-05"
    assert r.search("mechanical failure without insured collision excluded")[0][0].clause_id == "C-02"
    assert r.search("material contradictions repair estimate fraud review")[0][0].clause_id == "C-04"
    assert r.search("missing evidence human review")[0][0].clause_id == "C-03"


def test_missing_evidence_is_not_a_fraud_signal():
    f = [{"kind": "missing", "code": "missing_repair_estimate", "severity": "high", "message": "m", "evidence_ids": []}]
    assert fraud.score(f)["score"] == 0


def test_noisy_or_and_threshold():
    f = [{"kind": "contradiction", "code": "amount_mismatch", "severity": "high", "message": "", "evidence_ids": ["a"]},
         {"kind": "contradiction", "code": "estimate_before_incident", "severity": "high", "message": "", "evidence_ids": ["b"]}]
    s = fraud.score(f, use_ml=False)
    assert abs(s["score"] - (1 - 0.55 * 0.55)) < 1e-6 and s["level"] == "high"
    assert all(sig["evidence_ids"] for sig in s["signals"])


def test_ml_second_opinion_only_adds_a_cited_signal():
    f = [{"kind": "contradiction", "code": "amount_mismatch", "severity": "high", "message": "", "evidence_ids": ["a"]},
         {"kind": "contradiction", "code": "estimate_before_incident", "severity": "high", "message": "", "evidence_ids": ["b"]}]
    rules_only = fraud.score(f, use_ml=False)["score"]
    s = fraud.score(f)
    assert s["ml"] and s["ml"]["probability"] >= 0.5
    assert s["score"] >= rules_only
    ml = [x for x in s["signals"] if x["code"] == "ml_fraud_probability"][0]
    assert ml["evidence_ids"] and ml["weight"] <= fraud.ML_MAX_WEIGHT
    clean = fraud.score([])
    assert clean["score"] == 0 and clean["ml"]["probability"] < 0.5  # no contradiction -> nothing added
