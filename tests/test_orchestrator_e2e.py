"""Tests d'intégration de bout en bout pour AgentOrchestrator (propriété Yassir)."""

import json
from pathlib import Path

import pytest

from vericlaim.agents.generator import GeneratorAgent
from vericlaim.agents.image_analysis import ImageAnalysisAgent
from vericlaim.agents.pdf_analysis import PDFAnalysisAgent
from vericlaim.agents.reflection import ReflectionAgent
from vericlaim.analysis import AgentOutputValidationError, EvidenceToolRegistry, LLMResponse
from vericlaim.ingestion import build_evidence_store, load_synthetic_claim
from vericlaim.orchestration import AgentOrchestrator
from vericlaim.schemas import (
    FinalAnalysisResult,
    GeneratorInput,
    GeneratorOutput,
    ReflectionInput,
    ReflectionOutput,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"


class ScriptedLLM:
    def __init__(self, payload: dict) -> None:
        self._payload = json.dumps(payload, ensure_ascii=False)

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        return LLMResponse(content=self._payload, prompt_tokens=120, completion_tokens=80)


def test_orchestrator_order_single_tool_execution_and_single_reflection(monkeypatch):
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    snapshot = store.model_dump()

    events: list[str] = []
    orig_batch = EvidenceToolRegistry.execute_batch

    def spy_batch(self, calls, *, max_workers=4):
        events.append(f"tools:{len(calls)}")
        return orig_batch(self, calls, max_workers=max_workers)

    monkeypatch.setattr(EvidenceToolRegistry, "execute_batch", spy_batch)

    gen = GeneratorAgent()
    orig_gen_run = gen.run

    def spy_gen(inp: GeneratorInput) -> GeneratorOutput:
        events.append("generator")
        return orig_gen_run(inp)

    monkeypatch.setattr(gen, "run", spy_gen)

    ref = ReflectionAgent()
    orig_ref_run = ref.run

    def spy_ref(inp: ReflectionInput) -> ReflectionOutput:
        events.append("reflection")
        return orig_ref_run(inp)

    monkeypatch.setattr(ref, "run", spy_ref)

    orch = AgentOrchestrator(generator=gen, reflection=ref, precompute_independent_tools=True)
    final = orch.run(claim, store)

    assert isinstance(final, FinalAnalysisResult)
    assert len(events) == 3
    assert events[0].startswith("tools:")
    assert events[1:] == ["generator", "reflection"]
    assert store.model_dump() == snapshot
    assert final.reflection_decision == "approved"
    assert final.validation_passed is True
    assert final.total_metrics.tool_calls_total == 5
    assert final.total_metrics.parallel_tool_calls == 5


def test_multimodal_orchestrator_order_with_image_pdf_adapter_and_tools(monkeypatch):
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    events: list[str] = []

    img_agent = ImageAnalysisAgent()
    orig_img = img_agent.analyze

    def spy_img(path, *, source_ref=None):
        events.append("image_agent")
        return orig_img(path, source_ref=source_ref)

    pdf_agent = PDFAnalysisAgent()
    orig_pdf = pdf_agent.analyze

    def spy_pdf(path, *, source_ref=None):
        events.append("pdf_agent")
        return orig_pdf(path, source_ref=source_ref)

    orig_batch = EvidenceToolRegistry.execute_batch

    def spy_batch(self, calls, *, max_workers=4):
        events.append("tools")
        return orig_batch(self, calls, max_workers=max_workers)

    gen = GeneratorAgent()
    orig_gen = gen.run

    def spy_gen(inp: GeneratorInput) -> GeneratorOutput:
        events.append("generator")
        return orig_gen(inp)

    ref = ReflectionAgent()
    orig_ref = ref.run

    def spy_ref(inp: ReflectionInput) -> ReflectionOutput:
        events.append("reflection")
        return orig_ref(inp)

    monkeypatch.setattr(img_agent, "analyze", spy_img)
    monkeypatch.setattr(pdf_agent, "analyze", spy_pdf)
    monkeypatch.setattr(EvidenceToolRegistry, "execute_batch", spy_batch)
    monkeypatch.setattr(gen, "run", spy_gen)
    monkeypatch.setattr(ref, "run", spy_ref)

    orch = AgentOrchestrator(
        generator=gen,
        reflection=ref,
        image_agent=img_agent,
        pdf_agent=pdf_agent,
        precompute_independent_tools=True,
    )
    res = orch.run_multimodal_from_claim(claim)

    assert res.validation_passed is True
    assert res.analysis.evidence_store.consistency.status == "consistent"
    # L'ordre multimodal respecte : pdf_agent/image_agent -> tools -> generator -> reflection
    assert set(events[:2]) == {"pdf_agent", "image_agent"}
    assert events[2:] == ["tools", "generator", "reflection"]


@pytest.mark.parametrize("precompute", [False, True])
@pytest.mark.parametrize("use_multimodal", [False, True])
@pytest.mark.parametrize(
    "claim_id,expected_status,expected_cat",
    [
        ("CLM-SYN-001", "consistent", "collision"),
        ("CLM-SYN-002", "ambiguous", "collision"),
        ("CLM-SYN-003", "inconsistent", "collision"),
        ("CLM-SYN-004", "consistent", "mechanical_failure"),
    ],
)
def test_orchestrator_non_regression_four_official_cases(
    precompute, use_multimodal, claim_id, expected_status, expected_cat
):
    claim = load_synthetic_claim(claim_id, CLAIMS, POLICIES)
    orch = AgentOrchestrator(precompute_independent_tools=precompute)
    result = (
        orch.run_multimodal_from_claim(claim)
        if use_multimodal
        else orch.run_from_claim(claim)
    )

    assert result.claim_id == claim_id
    assert result.validation_passed is True
    assert result.analysis.evidence_store.consistency.status == expected_status
    assert result.analysis.incident_category == expected_cat
    assert result.analysis.evidence_store.fraud.score == 0.0
    assert result.analysis.evidence_store.fraud.signals == []
    if precompute and claim_id == "CLM-SYN-004":
        assert result.analysis.tool_calls_used == ["analyze_text_lexically"]


def test_orchestrator_handles_reflection_correction_and_rejection():
    claim = load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES)
    store = build_evidence_store(claim)

    flawed_gen_payload = {
        "claim_id": "CLM-SYN-002",
        "incident_category": "collision",
        "relevance_assessments": [
            {
                "evidence_id": ev.evidence_id,
                "status": "relevant",
                "reason": "Pertinent.",
                "evidence_domain": "unknown",
            }
            for ev in store.evidences
        ],
        "consistency_findings": [
            {
                "check": "declared_vs_visual_damage",
                "outcome": "inconsistent",
                "message": "Aucun dommage visible sur l'image.",
                "evidence_ids": [
                    "ev-form-incident-description",
                    "ev-image-damage-front-bumper",
                ],
            }
        ],
        "limitations": [],
    }
    res_corrected = AgentOrchestrator(
        generator=GeneratorAgent(backend=ScriptedLLM(flawed_gen_payload)),
        reflection=ReflectionAgent(),
    ).run(claim, store)
    assert res_corrected.reflection_decision == "corrected"
    assert res_corrected.validation_passed is True
    assert res_corrected.analysis.evidence_store.consistency.status == "ambiguous"

    invented_payload = {
        **flawed_gen_payload,
        "consistency_findings": [
            {
                "check": "incident_vs_document_date",
                "outcome": "inconsistent",
                "message": "Citation inventée.",
                "evidence_ids": ["ev-invented-999"],
            }
        ],
    }
    res_rejected = AgentOrchestrator(
        generator=GeneratorAgent(backend=ScriptedLLM(invented_payload)),
        reflection=ReflectionAgent(),
    ).run(claim, store)
    assert res_rejected.reflection_decision == "rejected"
    assert res_rejected.requires_human_review is True
    assert res_rejected.validation_passed is False
    assert res_rejected.analysis.evidence_store.consistency.status == "ambiguous"
    assert len(res_rejected.analysis.evidence_store.evidences) == len(store.evidences)


def test_validator_catches_invalid_output_even_if_reflection_approves():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    invented_gen = {
        "claim_id": "CLM-SYN-001",
        "incident_category": "collision",
        "relevance_assessments": [
            {
                "evidence_id": ev.evidence_id,
                "status": "relevant",
                "reason": "Pertinent.",
                "evidence_domain": "unknown",
            }
            for ev in store.evidences
        ],
        "consistency_findings": [
            {
                "check": "incident_vs_document_date",
                "outcome": "inconsistent",
                "message": "Inventé.",
                "evidence_ids": ["ev-not-in-store-123"],
            }
        ],
        "limitations": [],
    }
    lax_reflection = {
        "claim_id": "CLM-SYN-001",
        "decision": "approved",
        "justification": "Approuvé par erreur.",
        "critiques": [],
        "corrected_output": None,
        "requires_human_review": False,
    }
    # 1. Avec le vrai ReflectionAgent hybride, la pré-validation court-circuite avant tout appel LLM
    orch_hybrid = AgentOrchestrator(
        generator=GeneratorAgent(backend=ScriptedLLM(invented_gen)),
        reflection=ReflectionAgent(backend=ScriptedLLM(lax_reflection)),
    )
    rejected_res = orch_hybrid.run(claim, store)
    assert rejected_res.reflection_decision == "rejected"
    assert rejected_res.requires_human_review is True
    assert rejected_res.validation_passed is False
    assert rejected_res.reflection_output.rejection_reason is not None
    assert rejected_res.reflection_output.metrics is not None
    assert rejected_res.reflection_output.metrics.llm_calls == 0

    # 2. Défense en profondeur : même si un composant de réflexion défectueux retournait "approved",
    # EvidenceValidator rejette toujours la citation inventée avec error_code="citation_invalid".
    class LaxReflectionStub:
        def run(self, reflection_input: ReflectionInput) -> ReflectionOutput:
            return ReflectionOutput(
                claim_id=reflection_input.context.claim_id,
                decision="approved",
                justification="Approuvé par erreur.",
                critiques=[],
                corrections=[],
                corrected_output=None,
                rejection_reason=None,
                requires_human_review=False,
            )

    orch_stub = AgentOrchestrator(
        generator=GeneratorAgent(backend=ScriptedLLM(invented_gen)),
        reflection=LaxReflectionStub(),  # type: ignore[arg-type]
    )
    with pytest.raises(AgentOutputValidationError) as exc:
        orch_stub.run(claim, store)
    assert exc.value.error_code == "citation_invalid"

