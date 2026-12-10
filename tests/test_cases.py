"""The 4 synthetic cases must match data/synthetic-dataset/expected-results.json."""

import json
import re
from pathlib import Path

import pytest

from vericlaim.config import SAMPLE_CLAIM, SYNTHETIC_CLAIMS, SYNTHETIC_EXPECTED
from vericlaim.contract import load_contract
from vericlaim.orchestrator import PipelineResult, run_claim
from vericlaim.validator import check_citations

from conftest import SYN_IDS

EXPECTED = {e["claim_id"]: e for e in json.loads(SYNTHETIC_EXPECTED.read_text(encoding="utf-8"))}
FORBIDDEN = re.compile(r"fraudulent|proven|is fraud", re.IGNORECASE)


@pytest.fixture(scope="module")
def results(tmp_path_factory: pytest.TempPathFactory) -> dict[str, PipelineResult]:
    out = tmp_path_factory.mktemp("results")
    return {cid: run_claim(SYNTHETIC_CLAIMS, claim_id=cid, out_root=out) for cid in SYN_IDS}


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_decision_route_and_fraud_risk(results: dict[str, PipelineResult], claim_id: str) -> None:
    d, exp = results[claim_id].decision, EXPECTED[claim_id]
    assert d.decision == exp["coverage_decision"]
    assert d.coverage_decision == exp["coverage_decision"]
    assert d.route == exp["route"]
    assert d.fraud_risk == exp["fraud_risk"]
    assert d.needs_human_review == (exp["route"] != "automatic")


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_required_citations_are_cited(results: dict[str, PipelineResult], claim_id: str) -> None:
    assert set(EXPECTED[claim_id]["required_citations"]) <= set(results[claim_id].decision.citations)


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_zero_invalid_citations(results: dict[str, PipelineResult], claim_id: str) -> None:
    res = results[claim_id]
    report = check_citations(res.decision, res.store, set(load_contract().all_clause_ids()))
    assert report.valid, report
    assert res.trace["validation"]["regenerations"] == 0


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_wording_never_accuses(results: dict[str, PipelineResult], claim_id: str) -> None:
    res = results[claim_id]
    texts = [res.decision.explanation, *(s.description for s in res.decision.fraud_signals)]
    texts += res.store.fraud.signals + res.store.consistency.issues
    assert res.out_dir is not None
    texts.append((res.out_dir / "letter.md").read_text(encoding="utf-8"))
    for text in texts:
        assert not FORBIDDEN.search(text), text


def test_syn_001_eligible_amount(results: dict[str, PipelineResult]) -> None:
    d = results["CLM-SYN-001"].decision
    assert d.eligible_amount_eur == 1550
    assert {"ev-pdf-estimate-amount", "ev-policy-deductible"} <= set(d.citations)


def test_syn_003_lists_the_three_signals(results: dict[str, PipelineResult]) -> None:
    d = results["CLM-SYN-003"].decision
    assert {s.name for s in d.fraud_signals} == {
        "estimate_before_incident",
        "amount_gap",
        "severity_mismatch",
    }
    assert d.fraud_score == pytest.approx(0.85)
    assert results["CLM-SYN-003"].store.consistency.status == "inconsistent"


def test_syn_004_estimate_not_applicable(results: dict[str, PipelineResult]) -> None:
    store = results["CLM-SYN-004"].store
    assert store.consistency.status == "consistent"
    assert any("estimate_not_applicable" in i for i in store.consistency.issues)
    assert store.fraud.score == 0.0


@pytest.mark.parametrize("claim_id", SYN_IDS)
def test_outputs_written(results: dict[str, PipelineResult], claim_id: str) -> None:
    res = results[claim_id]
    assert res.out_dir is not None
    names = {p.name for p in res.out_dir.iterdir()}
    assert names == {"decision.json", "evidence-store.json", "trace.json", "letter.md"}
    trace = json.loads((res.out_dir / "trace.json").read_text(encoding="utf-8"))
    assert [s["name"] for s in trace["steps"]][:2] == ["intake", "agent:form"]
    assert trace["steps"][-1]["name"] == "outputs"
    assert {a["agent"] for a in trace["agents"]} == {"form", "document", "image", "audio", "policy"}
    assert "fallback_used" in trace["vision"]
    for name in names:  # no absolute user paths in any output
        assert str(Path.home()) not in (res.out_dir / name).read_text(encoding="utf-8").replace("\\\\", "\\")


def test_sample_claim_unknown_policy_period_goes_to_human_review(tmp_path: Path) -> None:
    d = run_claim(SAMPLE_CLAIM, out_root=tmp_path).decision
    assert (d.decision, d.route, d.rule_fired) == ("undetermined", "human_review", "R3_period_unknown")
    assert "C-01" in d.citations
