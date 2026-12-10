import pytest

from vericlaim import perturb
from vericlaim.config import SYNTHETIC_DIR

CASES = {"missing_doc": "human_review", "date_after_estimate": "fraud_review", "date_outside_policy": "automatic",
         "unreadable_pdf": "human_review", "unrelated_doc": "human_review"}


@pytest.mark.parametrize("kind,route", CASES.items())
def test_perturbation(fast_pipeline, claims, tmp_path, kind, route):
    c, base = perturb.apply(claims["CLM-SYN-001"], SYNTHETIC_DIR, kind, tmp_path / kind)
    r = fast_pipeline.run(c, base)
    assert r["decision"]["route"] == route and r["decision"]["explanation"]
    saved = fast_pipeline.cases.get(c["claim_id"])  # state kept, previous info not lost
    assert saved and saved["events"] and saved["result"]["evidence_store"]["evidences"]


def test_missing_doc_message(fast_pipeline, claims, tmp_path):
    c, base = perturb.apply(claims["CLM-SYN-001"], SYNTHETIC_DIR, "missing_doc", tmp_path / "m")
    d = fast_pipeline.run(c, base)["decision"]
    assert "Impossible de prendre une decision complete" in d["explanation"] and "C-03" in d["citations"]
