"""The four official cases end to end (fake classifier, SVG images)."""
from vericlaim.config import SYNTHETIC_DIR

EXPECT = {"CLM-SYN-001": ("covered", "automatic", {"C-01", "C-05"}, "low"),
          "CLM-SYN-002": ("undetermined", "human_review", {"C-03"}, "unknown"),
          "CLM-SYN-003": ("undetermined", "fraud_review", {"C-01", "C-04"}, "high"),
          "CLM-SYN-004": ("not_covered", "automatic", {"C-02"}, "low")}


def test_official_cases(fast_pipeline, claims):
    for cid, (dec, route, clauses, risk) in EXPECT.items():
        r = fast_pipeline.run(claims[cid], SYNTHETIC_DIR)
        d = r["decision"]
        assert (d["decision"], d["route"], d["fraud_risk"]) == (dec, route, risk), cid
        assert clauses <= set(d["citations"]), cid
        assert r["citation_check"]["valid"], cid
        ids = {e["evidence_id"] for e in r["evidence_store"]["evidences"]}
        assert all(c in ids or c.startswith("C-") for c in d["citations"])


def test_deductible_applied(fast_pipeline, claims):
    d = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)["decision"]
    assert d["eligible_amount_eur"] == 1850 - 300


def test_fraud_review_never_accuses(fast_pipeline, claims):
    d = fast_pipeline.run(claims["CLM-SYN-003"], SYNTHETIC_DIR)["decision"]
    assert "n'est pas une preuve" in d["explanation"] and d["decision"] == "undetermined"


def test_invalid_input(fast_pipeline):
    r = fast_pipeline.run({"claim_id": "X", "policy_id": "P", "incident": {"date": "17/11/2026"},
                           "estimated_amount_eur": -1}, SYNTHETIC_DIR)
    assert r["status"] == "invalid_input" and r["decision"]["route"] == "human_review"


def test_models_unavailable_route_to_human(claims, tmp_path):
    import numpy as np
    from PIL import Image

    from vericlaim.doc_classifier import DocumentClassifierService, LocalDocModel
    from vericlaim.pipeline import Pipeline
    from vericlaim.vision import DamageAnalyzer
    photo = tmp_path / "p.jpg"
    Image.fromarray((np.random.default_rng(0).random((480, 640, 3)) * 255).astype("uint8")).save(photo)
    est = SYNTHETIC_DIR.parent / "sample-claim" / "repair-estimate.txt"
    c = {**claims["CLM-SYN-001"], "attachments": [{"path": str(photo), "type": "image", "view": "left"},
                                                  {"path": str(est), "type": "document"}]}
    p = Pipeline(classifier=DocumentClassifierService(LocalDocModel(tmp_path / "none")),
                 analyzer=DamageAnalyzer(tmp_path / "x.pt", tmp_path / "y.pt"))
    assert p.run(c, tmp_path)["decision"]["route"] == "human_review"


def test_decision_schema(fast_pipeline, claims):
    from vericlaim.pipeline import compact_decision, validate_decision
    for cid in claims:
        assert validate_decision(compact_decision(fast_pipeline.run(claims[cid], SYNTHETIC_DIR))) == []
    assert validate_decision({"claim_id": "x", "decision": "covered", "route": "automatic"})  # incomplete -> errors
