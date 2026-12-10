"""Tests of the orchestrator: reference cases end to end, failure isolation and the summary.

Everything runs offline: BM25 retrieval, LLM disabled (or a scripted fake provider), and
injected fake image agents.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

import vericlaim.orchestrator.pipeline as pipeline_module
from vericlaim.agents.arbiter import MAX_REGENERATIONS
from vericlaim.config import REPO_ROOT, Settings
from vericlaim.llm import LLMClient
from vericlaim.orchestrator import Pipeline, merge_outputs, summarize
from vericlaim.rag import ContractRetriever, build_retriever
from vericlaim.schemas import (
    AgentOutput,
    ClaimResult,
    ClassifiedFile,
    Evidence,
    ExpectedResult,
    assert_conforms,
)

SYNTH = REPO_ROOT / "data" / "synthetic-dataset"
SAMPLE = REPO_ROOT / "data" / "sample-claim"
EXPECTED = {
    r["claim_id"]: ExpectedResult.model_validate(r)
    for r in json.loads((SYNTH / "expected-results.json").read_text(encoding="utf-8"))
}
STAGES = [
    "agent.intake",
    "agent.classifier",
    "agent.form",
    "agent.document",
    "agent.image",
    "agent.consistency",
    "agent.fraud",
    "agent.contract",
    "evidence_store",
    "agent.arbiter",
    "guardrails",
    "agent.writer",
]


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {"_env_file": None, "llm_enabled": False, "rag_use_dense": False}
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(scope="module")
def retriever() -> ContractRetriever:
    """BM25 contract retriever shared by the tests (built once)."""
    return build_retriever(_settings())


def _pipeline(retriever: ContractRetriever, **kwargs: Any) -> Pipeline:
    kwargs.setdefault("image_agent", None)
    return Pipeline(_settings(), retriever=retriever, **kwargs)


def _record(claim_id: str) -> dict[str, Any]:
    records = json.loads((SYNTH / "claims.json").read_text(encoding="utf-8"))
    return next(r for r in records if r["claim_id"] == claim_id)


def _policies() -> list[dict[str, Any]]:
    return json.loads((SYNTH / "policies.json").read_text(encoding="utf-8"))


# --- reference cases ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", list(EXPECTED))
async def test_reference_cases_end_to_end(retriever: ContractRetriever, case: str) -> None:
    """The full pipeline reproduces ``expected-results.json`` with no error."""
    result = await _pipeline(retriever).run_synthetic(case, SYNTH)
    expected = EXPECTED[case]
    decision = result.decision
    assert decision is not None
    assert decision.coverage_decision == expected.coverage_decision
    assert decision.route == expected.route
    assert decision.fraud_risk == expected.fraud_risk
    assert set(expected.required_citations) <= set(decision.clause_ids)
    # expected-results.json gives no amount; the brief fixes 1850 - 300 = 1550 EUR for case 001.
    assert decision.eligible_amount_eur == (1550 if case == "CLM-SYN-001" else None)
    assert result.errors == []
    assert result.letter is not None and result.letter_method == "template"
    assert result.arbiter_method == "rules"
    assert result.evidence_store is not None
    assert_conforms(result.evidence_store.to_contract_dict())


async def test_sample_claim_end_to_end(retriever: ContractRetriever) -> None:
    """The sample claim (embedded policy) is covered with 1850 - 300 = 1550 EUR."""
    result = await _pipeline(retriever).run_sample(SAMPLE)
    assert result.decision is not None
    assert result.decision.coverage_decision == "covered"
    assert result.decision.eligible_amount_eur == 1550


async def test_trace_records_every_stage(retriever: ContractRetriever) -> None:
    """Each stage is one trace step; the missing image agent is a visible skip."""
    result = await _pipeline(retriever).run_synthetic("CLM-SYN-001", SYNTH)
    steps = {s.name: s for s in result.trace.steps}
    assert sorted(steps) == sorted(STAGES)
    assert steps["agent.image"].status == "skipped"
    assert all(s.status == "ok" for n, s in steps.items() if n != "agent.image")
    assert result.trace.finished_at is not None and result.trace.duration_ms is not None


async def test_case_003_keeps_structured_signals(retriever: ContractRetriever) -> None:
    """Contradictions and fraud signals are returned with their cited evidences."""
    result = await _pipeline(retriever).run_synthetic("CLM-SYN-003", SYNTH)
    assert {c.code for c in result.contradictions} >= {"amount_mismatch"}
    assert result.fraud_signals and all(s.evidence_ids for s in result.fraud_signals)
    summary = summarize(result)
    assert summary.route == "fraud_review" and summary.needs_human_review
    assert summary.fraud_score is not None and summary.fraud_score >= 0.6


# --- failure isolation -------------------------------------------------------------------------


async def test_crashing_agent_is_isolated(
    retriever: ContractRetriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A crashing document agent fails its step only; no automatic payment follows."""

    async def boom(*_: Any, **__: Any) -> AgentOutput:
        raise RuntimeError("corrupted parser state")

    monkeypatch.setattr(pipeline_module, "run_document_agent", boom)
    result = await _pipeline(retriever).run_synthetic("CLM-SYN-001", SYNTH)
    step = next(s for s in result.trace.steps if s.name == "agent.document")
    assert step.status == "failed" and step.error_state == "extraction_failed"
    assert any(e.source == "agent.document" for e in result.errors)
    assert result.decision is not None
    assert result.decision.route != "automatic"
    assert result.decision.eligible_amount_eur is None
    # The other agents still ran.
    assert result.evidence_store is not None
    assert result.evidence_store.get("ev-form-incident-date") is not None


async def test_agent_timeout(retriever: ContractRetriever, monkeypatch: pytest.MonkeyPatch) -> None:
    """An agent exceeding its budget is recorded as ``timeout``; the claim goes to review."""

    async def slow(*_: Any, **__: Any) -> AgentOutput:
        await asyncio.sleep(5)
        return AgentOutput(agent="agent.form")

    monkeypatch.setattr(pipeline_module, "run_form_agent", slow)
    result = await _pipeline(retriever, agent_timeout_s=0.05).run_synthetic("CLM-SYN-001", SYNTH)
    step = next(s for s in result.trace.steps if s.name == "agent.form")
    assert step.status == "timeout"
    assert any(e.state == "extraction_failed" and "timed out" in e.message for e in result.errors)
    assert result.decision is not None and result.decision.route != "automatic"


async def test_guardrail_blocks_payment_after_pipeline_error(
    retriever: ContractRetriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed optional agent (image) still prevents an automatic payment."""

    async def broken_image(files: Any) -> AgentOutput:
        raise OSError("model weights unreadable")

    result = await _pipeline(retriever, image_agent=broken_image).run_synthetic(
        "CLM-SYN-001", SYNTH
    )
    assert result.decision is not None
    assert result.decision.route == "human_review"
    assert "human_review_pipeline_error" in result.guardrails_applied
    assert any(e.state == "needs_human_review" for e in result.errors)


async def test_image_agent_evidences_are_merged(retriever: ContractRetriever) -> None:
    """An injected image agent receives the classified files; its evidences reach the store."""
    seen: list[str] = []

    async def fake_image(files: list[ClassifiedFile]) -> AgentOutput:
        seen.extend(f.name for f in files)
        return AgentOutput(
            agent="agent.image",
            evidences=[
                Evidence(
                    evidence_id="ev-image-damage-left-side-dent-1",
                    source_type="image",
                    source_ref="damage-left-side.svg",
                    claim="A dent is visible on the left side.",
                    confidence=0.8,
                    attributes={"damage_class": "dent"},
                )
            ],
        )

    result = await _pipeline(retriever, image_agent=fake_image).run_synthetic("CLM-SYN-001", SYNTH)
    assert seen, "the image agent must receive the attachments"
    assert result.evidence_store is not None
    assert result.evidence_store.get("ev-image-damage-left-side-dent-1") is not None
    assert result.decision is not None and result.decision.route == "automatic"


def test_merge_outputs_drops_duplicates() -> None:
    """A duplicate evidence id is kept once and reported."""
    ev = Evidence(evidence_id="ev-form-x", source_type="form", claim="x", confidence=1.0)
    evidences, errors = merge_outputs(
        [AgentOutput(agent="agent.a", evidences=[ev]), AgentOutput(agent="agent.b", evidences=[ev])]
    )
    assert [e.evidence_id for e in evidences] == ["ev-form-x"]
    assert len(errors) == 1 and "agent.b" in errors[0].message


# --- input problems ----------------------------------------------------------------------------


async def test_invalid_claim_is_rejected(retriever: ContractRetriever) -> None:
    """An unparsable claim stops at intake with ``invalid_input`` and no decision."""
    raw = {"claim_id": "CLM-BAD-001", "policy_id": "POL-SYN-AUTO-001"}  # no incident
    result = await _pipeline(retriever).run(raw, fmt="synthetic", policies=_policies())
    assert result.decision is None and result.evidence_store is None
    assert [e.state for e in result.errors] == ["invalid_input"]
    assert [s.name for s in result.trace.steps] == ["agent.intake"]
    assert result.final_route == "human_review"
    summary = summarize(result)
    assert summary.needs_human_review and summary.error_states == ["invalid_input"]


async def test_missing_attachment_goes_to_review(retriever: ContractRetriever) -> None:
    """A listed file missing on disk is reported and the claim is not paid automatically."""
    raw = _record("CLM-SYN-001") | {"attachments": ["../sample-claim/damage-left-side.svg",
                                                    "does-not-exist.txt"]}  # fmt: skip
    result = await _pipeline(retriever).run(
        raw, fmt="synthetic", source_dir=SYNTH, policies=_policies()
    )
    assert any(e.state == "invalid_input" for e in result.errors)
    assert result.decision is not None and result.decision.route == "human_review"


async def test_unknown_policy_goes_to_review(retriever: ContractRetriever) -> None:
    """An unknown policy cannot be checked automatically."""
    raw = _record("CLM-SYN-001") | {"policy_id": "POL-UNKNOWN"}
    result = await _pipeline(retriever).run(
        raw, fmt="synthetic", source_dir=SYNTH, policies=_policies()
    )
    assert any(e.state == "needs_human_review" for e in result.errors)
    assert result.decision is not None and result.decision.route == "human_review"


async def test_zero_deductible_still_cites_the_amount_clause(retriever: ContractRetriever) -> None:
    """Regression found by the hidden split: a 0 EUR deductible must still cite C-05."""
    policies = [
        p | {"deductible_eur": 0} if p["policy_id"] == "POL-SYN-AUTO-001" else p
        for p in _policies()
    ]
    result = await _pipeline(retriever).run(
        _record("CLM-SYN-001"), fmt="synthetic", source_dir=SYNTH, policies=policies
    )
    assert result.decision is not None
    assert result.decision.coverage_decision == "covered"
    assert result.decision.eligible_amount_eur == 1850
    assert {"C-01", "C-05"} <= set(result.decision.clause_ids)


async def test_unknown_case_raises_key_error(retriever: ContractRetriever) -> None:
    with pytest.raises(KeyError):
        await _pipeline(retriever).run_synthetic("CLM-NOPE", SYNTH)


async def test_pipeline_crash_is_reported(
    retriever: ContractRetriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bug outside the agents is caught: explicit error, no decision, trace kept."""

    def broken_classifier(claim: Any) -> Any:
        raise ValueError("bug")

    monkeypatch.setattr(pipeline_module, "classify_attachments", broken_classifier)
    result = await _pipeline(retriever).run_synthetic("CLM-SYN-001", SYNTH)
    assert isinstance(result, ClaimResult) and result.decision is None
    assert result.errors[-1].source == "orchestrator"
    assert any(s.name == "agent.classifier" and s.status == "failed" for s in result.trace.steps)


# --- LLM arbiter through the pipeline ----------------------------------------------------------

_BAD_DECISION = json.dumps(
    {
        "claim_id": "x",
        "coverage_decision": "covered",
        "route": "automatic",
        "fraud_risk": "low",
        "statements": [{"text": "Invented.", "evidence_ids": ["ev-invented"]}],
        "clause_ids": ["C-01"],
        "eligible_amount_eur": 1550,
        "confidence": 0.9,
    }
)


async def test_citation_invalid_end_to_end(retriever: ContractRetriever) -> None:
    """An LLM arbiter citing invented evidence is regenerated, then the claim goes to review."""
    arbiter_calls = 0

    async def provider(**kwargs: Any) -> Any:
        nonlocal arbiter_calls
        text = " ".join(str(m.get("content", "")) for m in kwargs["messages"])
        if "arbiter of an auto insurance claim" not in text:
            raise ValueError("only the arbiter is scripted in this test")
        arbiter_calls += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=_BAD_DECISION))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50),
        )

    settings = _settings(llm_enabled=True, llm_api_key="sk-or-test-key-123456", llm_max_retries=0)
    llm = LLMClient(settings, completion_fn=provider, cost_fn=lambda _: 0.0)
    pipeline = Pipeline(settings, llm=llm, retriever=retriever, image_agent=None)
    result = await pipeline.run_synthetic("CLM-SYN-001", SYNTH)

    assert arbiter_calls == 1 + MAX_REGENERATIONS
    assert any(e.state == "citation_invalid" for e in result.errors)
    assert result.decision is not None and result.decision.route == "human_review"
    assert "ev-invented" not in result.decision.cited_evidence_ids
    step = next(s for s in result.trace.steps if s.name == "agent.arbiter")
    assert step.attempts == 1 + MAX_REGENERATIONS
    assert step.usage is not None and step.usage.prompt_tokens > 0


def test_example_decision_file_matches_results_expectations() -> None:
    """``results/example-decision.json`` has the organizers' mandatory fields."""
    path = REPO_ROOT / "results" / "example-decision.json"
    example = json.loads(path.read_text(encoding="utf-8"))
    for field in ("claim_id", "decision", "route", "fraud_score", "citations", "confidence"):
        assert field in example
    assert example["claim_id"] == "CLM-SYN-001"
    assert example["decision"] == "covered" and example["eligible_amount_eur"] == 1550
    assert {"C-01", "C-05"} <= set(example["citations"])
