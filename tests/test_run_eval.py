import asyncio
import json
import sys
from pathlib import Path

import pytest

from eval import report
from eval.fake_pipeline import process_claim as fake_process
from eval.run_eval import ROOT, clause_ids, compute_metrics, main, run_claims


@pytest.fixture(autouse=True)
def isolate_env(monkeypatch):
    # main() sets VERICLAIM_* in os.environ; registering them here makes monkeypatch restore them afterwards.
    monkeypatch.setenv("VERICLAIM_MOCK", "0")
    monkeypatch.setenv("VERICLAIM_VISION", "mock")


def _run(tmp_path: Path, split: str) -> dict:
    out = tmp_path / "metrics.json"
    assert main(["--pipeline", "fake", "--split", split, "--out", str(out)]) == 0
    assert (tmp_path / f"per-claim-{split}.json").is_file()
    return json.loads(out.read_text())


@pytest.mark.parametrize("split", ["synthetic-dataset", "test-split"])
def test_end_to_end(tmp_path, split):
    m = _run(tmp_path, split)
    assert m["metadata"]["split"] == split and m["metadata"]["mode"] in ("mock", "local")
    assert m["n_claims"] == len(json.loads((ROOT / "data" / split / "claims.json").read_text()))
    assert m["operations"]["latency_ms"]["mean"] > 0
    assert report.main([str(tmp_path / "metrics.json")]) == 0
    assert "Fraud confusion matrix" in (tmp_path / "metrics.md").read_text()


def test_injected_mistakes_detected(tmp_path):
    m = _run(tmp_path, "test-split")
    assert m["routing"]["route_accuracy"] < 1
    assert m["traceability"]["invalid_citation_rate"] > 0
    assert m["traceability"]["invalid_citations"] == [{"claim_id": "CLM-TST-009", "invalid": ["ev-invented"]}]
    assert [e["claim_id"] for e in m["fraud"]["false_positives"]] == ["CLM-TST-014"]
    assert m["fraud"]["false_negatives"] == []


def _rec(cid: str, score: float, latency: float) -> dict:
    return {"claim_id": cid, "ok": True, "status": "ok", "latency_ms": latency, "cost_eur": 0.0,
            "evidence_ids": ["ev-a"],
            "decision": {"decision": "covered", "route": "automatic", "fraud_score": score, "fraud_signals": [],
                         "citations": ["ev-a", "C-01"], "eligible_amount_eur": 100}}


def test_metrics_by_hand():
    # labels T,T,F,F,F; scores .9,.2,.7,.6,.1 @0.5 -> tp=1 fn=1 fp=2 tn=1
    labels, scores = [True, True, False, False, False], [0.9, 0.2, 0.7, 0.6, 0.1]
    lat = [10.0, 20.0, 30.0, 40.0, 100.0]
    recs = [_rec(f"c{i}", s, l) for i, (s, l) in enumerate(zip(scores, lat))]
    exp = [{"claim_id": f"c{i}", "coverage_decision": "covered", "route": "automatic", "required_citations": ["C-01"],
            "fraud_label": y, "expected_eligible_amount_eur": 100} for i, y in enumerate(labels)]
    m = compute_metrics(recs, exp, 0.5, {"C-01"})
    f = m["fraud"]
    assert f["confusion"] == {"tp": 1, "fp": 2, "fn": 1, "tn": 1}
    assert (f["precision"], f["recall"], f["f1"]) == (0.3333, 0.5, 0.4)  # F1 = 2*(1/3*1/2)/(1/3+1/2)
    assert m["operations"]["latency_ms"] == {"mean": 40.0, "p50": 30.0, "p95": 100.0}  # nearest rank: ceil(.95*5)=5th
    assert m["traceability"]["invalid_citation_rate"] == 0
    assert m["amounts"]["eligible_amount_exact_match"] == 1


def test_pipeline_exception_does_not_stop_run():
    base = ROOT / "data" / "test-split"
    claims = json.loads((base / "claims.json").read_text())
    policies = {p["policy_id"]: p for p in json.loads((base / "policies.json").read_text())}

    async def flaky(claim, policy, base_dir):
        if claim["claim_id"] == "CLM-TST-002":
            raise RuntimeError("boom")
        return await fake_process(claim, policy, base_dir)

    recs = asyncio.run(run_claims(flaky, claims, policies, base))
    m = compute_metrics(recs, json.loads((base / "expected-results.json").read_text()), 0.5, clause_ids())
    assert m["operations"]["failure_rate"] == round(1 / 16, 4)
    assert m["operations"]["failures"] == [{"claim_id": "CLM-TST-002", "error": "RuntimeError: boom"}]
    assert m["operations"]["status_counts"]["exception"] == 1
    assert sum(r["ok"] for r in recs) == 15


def test_real_pipeline_missing_exits_2(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(sys.modules, "vericlaim.orchestrator", None)  # import now raises ImportError
    assert main(["--pipeline", "real", "--out", str(tmp_path / "m.json")]) == 2
    assert "real pipeline not available" in capsys.readouterr().err
