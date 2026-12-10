"""Tests unitaires et de contrats pour GeneratorAgent (propriété Yassir)."""

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.agents.generator import GeneratorAgent, GeneratorConfig
from vericlaim.agents.generator.prompts import serialize_generator_context
from vericlaim.analysis import AgentOutputValidationError, LLMResponse, ToolCallRequest
from vericlaim.ingestion import build_evidence_store, load_synthetic_claim
from vericlaim.schemas import AgentExecutionContext, GeneratorInput, GeneratorOutput

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"


class ScriptedBackend:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[list[dict], list[dict]]] = []

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.calls.append((messages, list(tools)))
        return self._responses.pop(0)


def _make_context(claim_id: str = "CLM-SYN-001") -> AgentExecutionContext:
    claim = load_synthetic_claim(claim_id, CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    return AgentExecutionContext(
        claim_id=claim.claim_id,
        claim=claim,
        evidence_store=store,
        tool_results={"compare_dates": {"status": "consistent"}},
        tool_calls_used=["compare_dates"],
    )


def test_generator_input_output_contracts_and_forbid_extra():
    ctx = _make_context("CLM-SYN-001")
    with pytest.raises(ValidationError):
        AgentExecutionContext(
            claim_id="CLM-OTHER",
            claim=ctx.claim,
            evidence_store=ctx.evidence_store,
        )

    out = GeneratorAgent().run(GeneratorInput(context=ctx))
    assert isinstance(out, GeneratorOutput)
    assert out.claim_id == "CLM-SYN-001"
    assert out.metrics is not None and out.metrics.llm_calls == 0

    with pytest.raises(ValidationError):
        GeneratorOutput.model_validate({**out.model_dump(), "fraud_score": 0.9})


def test_generator_context_serialization_compact_and_lossless_ids():
    ctx = _make_context("CLM-SYN-001")
    snapshot = ctx.evidence_store.model_dump()
    raw = serialize_generator_context(GeneratorInput(context=ctx))
    parsed = json.loads(raw)

    assert "incident_type" not in parsed
    assert "description" not in parsed
    assert parsed["tool_results"] == {"compare_dates": {"status": "consistent"}}
    assert {e["evidence_id"]: e["source_ref"] for e in parsed["evidences"]} == {
        ev.evidence_id: ev.source_ref for ev in ctx.evidence_store.evidences
    }
    assert ctx.evidence_store.model_dump() == snapshot


def test_generator_with_llm_does_not_call_tools_and_supports_retry():
    ctx = _make_context("CLM-SYN-001")
    valid_json = json.dumps(
        {
            "claim_id": "CLM-SYN-001",
            "incident_category": "collision",
            "relevance_assessments": [
                {
                    "evidence_id": ev.evidence_id,
                    "status": "relevant",
                    "reason": "Pertinent.",
                    "evidence_domain": "unknown",
                }
                for ev in ctx.evidence_store.evidences
            ],
            "consistency_findings": [],
            "limitations": [],
        }
    )

    tool_backend = ScriptedBackend(
        [LLMResponse(tool_calls=[ToolCallRequest(id="t1", name="compare_dates", arguments={})])]
    )
    with pytest.raises(AgentOutputValidationError):
        GeneratorAgent(backend=tool_backend).run(GeneratorInput(context=ctx))

    retry_backend = ScriptedBackend(
        [
            LLMResponse(content="{not json"),
            LLMResponse(content=valid_json, prompt_tokens=100, completion_tokens=50),
        ]
    )
    out = GeneratorAgent(
        backend=retry_backend,
        config=GeneratorConfig(max_validation_retries=1),
    ).run(GeneratorInput(context=ctx))
    assert out.claim_id == "CLM-SYN-001"
    assert retry_backend.calls[0][1] == []
    assert out.metrics is not None
    assert out.metrics.llm_calls == 2
    assert out.metrics.validation_retries == 1


def test_generator_has_no_dependency_on_reflection_or_tool_registry():
    for key in list(sys.modules):
        if key.startswith("vericlaim.agents.reflection"):
            del sys.modules[key]
    import vericlaim.agents.generator.agent as gen_mod

    source = Path(gen_mod.__file__).read_text(encoding="utf-8")
    assert "agents.reflection" not in source
    assert "EvidenceToolRegistry" not in source

