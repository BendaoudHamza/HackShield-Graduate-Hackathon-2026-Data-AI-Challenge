"""Tests unitaires et de contrats pour ReflectionAgent (propriété Yassir)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.agents.reflection import ReflectionAgent, ReflectionConfig
from vericlaim.analysis import AgentOutputValidationError, LLMResponse, ToolCallRequest
from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.ingestion import build_evidence_store, load_synthetic_claim
from vericlaim.schemas import (
    AgentExecutionContext,
    ConsistencyFinding,
    GeneratorOutput,
    ReflectionInput,
    ReflectionOutput,
)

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


def _baseline_output(claim_id: str) -> tuple[AgentExecutionContext, GeneratorOutput]:
    claim = load_synthetic_claim(claim_id, CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    baseline = analyze_evidence_consistency(store)
    ctx = AgentExecutionContext(
        claim_id=claim.claim_id,
        claim=claim,
        evidence_store=store,
        tool_results={},
        tool_calls_used=[],
    )
    gen_out = GeneratorOutput(
        claim_id=claim.claim_id,
        incident_category=baseline.incident_category,
        relevance_assessments=list(baseline.relevance),
        consistency_findings=list(baseline.findings),
        limitations=[],
    )
    return ctx, gen_out


def test_reflection_contracts_enforce_decision_invariants():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    with pytest.raises(ValidationError):
        ReflectionOutput(
            claim_id="CLM-SYN-001",
            decision="approved",
            justification="OK",
            corrected_output=gen_out,
        )
    with pytest.raises(ValidationError):
        ReflectionOutput(
            claim_id="CLM-SYN-001",
            decision="corrected",
            justification="Fix",
            corrected_output=None,
        )
    with pytest.raises(ValidationError):
        ReflectionOutput(
            claim_id="CLM-SYN-001",
            decision="rejected",
            justification="Bad",
            requires_human_review=False,
        )
    with pytest.raises(ValidationError):
        ReflectionInput(
            context=ctx,
            generator_output=gen_out.model_copy(update={"claim_id": "CLM-OTHER"}),
        )


def test_reflection_approves_consistent_valid_output():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=gen_out))
    assert res.decision == "approved"
    assert res.corrected_output is None
    assert res.requires_human_review is False
    assert res.critiques == []


def test_reflection_corrects_no_damage_image_visual_contradiction():
    ctx, gen_out = _baseline_output("CLM-SYN-002")
    flawed = gen_out.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_visual_damage",
                    outcome="inconsistent",
                    message="Aucun dommage visible sur l'image.",
                    evidence_ids=[
                        "ev-form-incident-description",
                        "ev-image-damage-front-bumper",
                    ],
                )
            ]
        }
    )

    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    assert res.corrected_output.consistency_findings[0].outcome == "ambiguous"
    assert any(c.category == "unsupported_conclusion" for c in res.critiques)


def test_reflection_corrects_missed_contradiction_from_tool_results():
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    ctx = ctx.model_copy(
        update={
            "tool_results": {
                "compare_dates": {
                    "status": "inconsistent",
                    "evidence_ids": ["ev-form-incident-date", "ev-pdf-estimate-date"],
                },
                "compare_amounts": {
                    "status": "inconsistent",
                    "evidence_ids": ["ev-form-declared-amount", "ev-pdf-estimate-amount"],
                },
            }
        }
    )
    blind_gen = gen_out.model_copy(update={"consistency_findings": []})

    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=blind_gen))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    checks = {f.check: f.outcome for f in res.corrected_output.consistency_findings}
    assert checks["incident_vs_document_date"] == "inconsistent"
    assert checks["declared_vs_estimate_amount"] == "inconsistent"
    assert any(c.category == "missing_contradiction" for c in res.critiques)


def test_reflection_corrects_irrelevant_evidence_in_inconsistent_finding():
    ctx, gen_out = _baseline_output("CLM-SYN-004")
    flawed = gen_out.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart de montant.",
                    evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"],
                )
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    f0 = res.corrected_output.consistency_findings[0]
    assert f0.outcome == "skipped"
    assert "ev-pdf-estimate-amount" in f0.excluded_evidence_ids
    assert any(c.category == "irrelevant_evidence" for c in res.critiques)


def test_reflection_rejects_invented_evidence_id_from_generator():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    hallucinated = gen_out.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="incident_vs_document_date",
                    outcome="inconsistent",
                    message="Preuve inventée.",
                    evidence_ids=["ev-hallucinated-999"],
                )
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=hallucinated))
    assert res.decision == "rejected"
    assert res.requires_human_review is True
    assert res.corrected_output is None
    assert any(c.category == "invalid_evidence_reference" for c in res.critiques)


def test_reflection_llm_cannot_invent_ids_or_call_tools():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    bad_tool_backend = ScriptedBackend(
        [LLMResponse(tool_calls=[ToolCallRequest(id="1", name="compare_dates", arguments={})])]
    )
    with pytest.raises(AgentOutputValidationError):
        ReflectionAgent(backend=bad_tool_backend).run(
            ReflectionInput(context=ctx, generator_output=gen_out)
        )

    inventing_llm = ScriptedBackend(
        [
            LLMResponse(
                content=json.dumps(
                    {
                        "claim_id": "CLM-SYN-001",
                        "decision": "corrected",
                        "justification": "Correction avec preuve inventée.",
                        "critiques": [
                            {
                                "category": "other",
                                "severity": "warning",
                                "message": "Invention.",
                                "evidence_ids": ["ev-fake-404"],
                            }
                        ],
                        "corrected_output": gen_out.model_dump(exclude={"metrics"}),
                        "requires_human_review": False,
                    }
                )
            )
        ]
    )
    with pytest.raises(AgentOutputValidationError):
        ReflectionAgent(
            backend=inventing_llm,
            config=ReflectionConfig(strict_mode=True),
        ).run(ReflectionInput(context=ctx, generator_output=gen_out))
    assert inventing_llm.calls[0][1] == []


def test_reflection_has_no_dependency_on_generator_or_tool_registry():
    import vericlaim.agents.reflection.agent as ref_mod

    source = Path(ref_mod.__file__).read_text(encoding="utf-8")
    assert "agents.generator" not in source
    assert "EvidenceToolRegistry" not in source

