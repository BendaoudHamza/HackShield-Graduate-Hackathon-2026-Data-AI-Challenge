import asyncio
import json
from pathlib import Path

import pytest

from vericlaim import arbiter, rag
from vericlaim.models import EvidenceStore
from vericlaim.orchestrator import process_claim

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic-dataset"


def run_claim(number, monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")
    claim = json.loads((DATA / "claims.json").read_text())[number - 1]
    policies = json.loads((DATA / "policies.json").read_text())
    policy = next(p for p in policies if p["policy_id"] == claim["policy_id"])
    return asyncio.run(process_claim(claim, policy, DATA))


def test_search_uses_body_and_ignores_unrelated_queries():
    text = rag.CONTRACT.read_text(encoding="utf-8")
    assert rag.search(text, "ELIGIBLE repair amount!")[0][0].clause_id == "C-05"
    assert not rag.search(text, "pineapple")
    assert not rag.search(text, "")


@pytest.mark.parametrize("number,expected", [
    (1, {"C-01", "C-05"}), (2, {"C-03"}), (3, {"C-01", "C-04"}), (4, {"C-02"}),
])
def test_clauses_back_the_decision(number, expected, monkeypatch):
    result = run_claim(number, monkeypatch)
    store = EvidenceStore.model_validate(result.evidence_store)
    excerpts = [e for e in store.evidences if "clause_id" in e.attributes]
    assert expected <= set(result.decision.citations)
    assert expected <= {e.attributes["clause_id"] for e in excerpts}
    assert len({e.evidence_id for e in excerpts}) == len(excerpts)
    for evidence in excerpts:
        assert evidence.source_ref.endswith("#" + evidence.attributes["clause_id"])
        assert evidence.attributes["bm25_score"] > 0
        assert evidence.claim in rag.CONTRACT.read_text(encoding="utf-8")


def test_replay_uses_only_saved_evidence(monkeypatch):
    result = run_claim(1, monkeypatch)
    store = EvidenceStore.model_validate(result.evidence_store)

    def no_file_reads(*args, **kwargs):
        pytest.fail("The arbiter tried to reopen a file")

    monkeypatch.setattr(Path, "read_text", no_file_reads)
    assert arbiter.arbitrate(store) == result.decision
    with_extra = result.decision.model_copy(update={"citations": [*result.decision.citations, "C-02"]})
    assert arbiter.invalid_citations(with_extra, store) == ["C-02"]


def test_missing_deductible_clause_blocks_payment(tmp_path, monkeypatch):
    text = rag.CONTRACT.read_text(encoding="utf-8")
    contract = tmp_path / "partial.md"
    contract.write_text(text.split("## Clause C-05")[0], encoding="utf-8")
    monkeypatch.setattr(rag, "CONTRACT", contract)
    result = run_claim(1, monkeypatch)
    assert result.status == "citation_invalid"
    assert result.decision.route == "human_review"
    assert result.decision.eligible_amount_eur is None
    assert result.decision.confidence == 0
    assert "C-05" not in result.decision.citations
    assert "1550" not in result.decision.explanation


def test_unavailable_contract_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(rag, "CONTRACT", tmp_path / "missing.md")
    result = run_claim(1, monkeypatch)
    assert result.status == "extraction_failed"
    assert result.decision.route == "human_review"
    assert result.decision.eligible_amount_eur is None
    assert any("contract retrieval" in error for error in result.errors)
