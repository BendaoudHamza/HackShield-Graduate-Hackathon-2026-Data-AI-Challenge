"""Mocked/scripted LLM integration tests for ClaimsPipeline & AgentOrchestrator (offline, zero network)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.analysis.llm import (
    LLMProviderError,
    LLMResponse,
    OpenAICompatibleLLMBackend,
    ToolCallRequest,
)
from vericlaim.analysis.validator import AgentOutputValidationError
from vericlaim.ingestion import load_synthetic_claim
from vericlaim.orchestration import (
    AgentOrchestrator,
    ClaimsPipeline,
    LLMRuntimeConfig,
    PathComparisonMetrics,
    ShadowAgentDiagnostic,
    ShadowEvidenceAgentConfig,
    build_llm_backend,
)
from vericlaim.schemas.claim import IncidentInfo, NormalizedClaim, PolicyInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"


class ScriptedLLMBackend:
    """Deterministic scripted LLMBackend recording every call for strict DI verification."""

    def __init__(self, responses: list[LLMResponse | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        system_prompt = messages[0]["content"] if messages else ""
        caller = (
            "generator"
            if "GeneratorAgent" in system_prompt
            else (
                "reflection"
                if "ReflectionAgent" in system_prompt
                else (
                    "evidence_analysis"
                    if "EvidenceAnalysisAgent" in system_prompt
                    else "unknown"
                )
            )
        )
        self.calls.append(
            {
                "caller": caller,
                "messages": messages,
                "tools": list(tools),
            }
        )
        if not self._responses:
            raise AssertionError(f"ScriptedLLMBackend exhausted on call #{len(self.calls)} ({caller}).")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _valid_multimodal_generator_payload(claim_id: str) -> dict[str, Any]:
    """Derive a valid GeneratorOutput payload matching the exact EvidenceAdapter IDs."""
    claim = load_synthetic_claim(claim_id, CLAIMS_PATH, POLICIES_PATH)
    baseline_res = ClaimsPipeline(early_exit_mode="disabled").run(claim)
    assert baseline_res.final_analysis is not None
    baseline = analyze_evidence_consistency(baseline_res.evidence_store)
    return {
        "claim_id": claim_id,
        "incident_category": baseline.incident_category,
        "relevance_assessments": [r.model_dump() for r in baseline.relevance],
        "consistency_findings": [f.model_dump() for f in baseline.findings],
        "limitations": list(baseline.limitations),
    }


def _approved_reflection_payload(claim_id: str) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "decision": "approved",
        "justification": "Analyse initiale cohérente et vérifiée contre les preuves.",
        "critiques": [],
        "corrections": [],
        "corrected_output": None,
        "rejection_reason": None,
        "confidence": None,
        "requires_human_review": False,
    }


# ---------------------------------------------------------------------------
# 1. Configuration, Opt-In Guarantees & Secret Protection
# ---------------------------------------------------------------------------


def test_default_pipeline_is_deterministic_offline_with_no_backend():
    pipeline = ClaimsPipeline()
    assert pipeline.llm_config.mode == "deterministic"
    assert pipeline.llm_backend is None
    assert pipeline.orchestrator.llm_backend is None
    assert pipeline.early_exit_mode == "shadow"

    res = pipeline.run_from_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    assert res.final_analysis is not None
    assert res.final_analysis.total_metrics.llm_calls == 0
    assert res.final_decision.coverage_decision == "covered"
    assert res.final_decision.final_route == "automatic"


def test_live_mode_fails_clearly_when_config_incomplete_and_masks_secrets(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    empty_env = tmp_path / ".env"
    empty_env.write_text("# empty\n", encoding="utf-8")

    # Missing both API key and model -> explicit LLMProviderError (never silent deterministic fallback)
    with pytest.raises(LLMProviderError, match="LLM_MODEL"):
        ClaimsPipeline.from_env(empty_env)

    # Missing API key only
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    with pytest.raises(LLMProviderError, match="LLM_API_KEY"):
        LLMRuntimeConfig.from_env(empty_env, mode="live")

    # Valid env -> constructs OpenAICompatibleLLMBackend without exposing API key in repr/metadata
    secret = "sk_test_super_secret_token_999"
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("LLM_BASE_URL", "https://example.llm.local/v1")

    cfg = LLMRuntimeConfig.from_env(empty_env, mode="live")
    assert cfg.mode == "live"
    assert cfg.model == "gpt-4o-mini"
    assert cfg.base_url == "https://example.llm.local/v1"
    assert secret not in repr(cfg)
    assert secret not in str(cfg.safe_metadata())
    assert cfg.safe_metadata()["has_api_key"] is True

    backend = build_llm_backend(cfg)
    assert isinstance(backend, OpenAICompatibleLLMBackend)
    assert backend.model == "gpt-4o-mini"
    assert backend.base_url == "https://example.llm.local/v1"

    # Injecting via ClaimsPipeline.from_env wires the real OpenAICompatibleLLMBackend into both agents
    live_pipeline = ClaimsPipeline.from_env(empty_env)
    assert isinstance(live_pipeline.llm_backend, OpenAICompatibleLLMBackend)
    assert live_pipeline.orchestrator.llm_backend is live_pipeline.llm_backend
    assert live_pipeline.orchestrator._generator._backend is live_pipeline.llm_backend
    assert live_pipeline.orchestrator._reflection._backend is live_pipeline.llm_backend

    # Invalid base URL fails clearly
    monkeypatch.setenv("LLM_BASE_URL", "not-a-valid-url")
    with pytest.raises(LLMProviderError, match="LLM_BASE_URL"):
        LLMRuntimeConfig.from_env(empty_env, mode="live")


def test_contradictory_orchestrator_or_llm_config_raises_explicit_error():
    scripted = ScriptedLLMBackend([])
    with pytest.raises(ValueError, match="llm_backend"):
        ClaimsPipeline(
            llm_config=LLMRuntimeConfig.deterministic(),
            llm_backend=scripted,
        )
    with pytest.raises(ValueError, match="orchestrator"):
        ClaimsPipeline(
            orchestrator=AgentOrchestrator(),
            llm_backend=scripted,
        )


# ---------------------------------------------------------------------------
# 2. Mocked LLM End-to-End Proof: Generator & Reflection Actually Invoke Backend
# ---------------------------------------------------------------------------


def test_active_pipeline_invokes_injected_llm_backend_for_both_generator_and_reflection():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    gen_payload = _valid_multimodal_generator_payload("CLM-SYN-001")
    ref_payload = _approved_reflection_payload("CLM-SYN-001")

    backend = ScriptedLLMBackend(
        [
            LLMResponse(
                content=json.dumps(gen_payload, ensure_ascii=False),
                prompt_tokens=210,
                completion_tokens=95,
            ),
            LLMResponse(
                content=json.dumps(ref_payload, ensure_ascii=False),
                prompt_tokens=340,
                completion_tokens=60,
            ),
        ]
    )

    pipeline = ClaimsPipeline(llm_backend=backend)
    res = pipeline.run(claim)

    # Proof: BOTH GeneratorAgent and ReflectionAgent invoked the injected backend with tools=[]!
    assert [c["caller"] for c in backend.calls] == ["generator", "reflection"]
    assert backend.calls[0]["tools"] == []
    assert backend.calls[1]["tools"] == []

    assert res.final_analysis is not None
    assert res.final_analysis.validation_passed is True
    assert res.final_analysis.reflection_decision == "approved"
    assert res.final_analysis.total_metrics.llm_calls == 2
    assert res.final_analysis.total_metrics.prompt_tokens == 550
    assert res.final_analysis.total_metrics.completion_tokens == 155
    assert res.final_decision.coverage_decision == "covered"
    assert res.final_decision.fraud_risk == "low"
    assert res.final_decision.final_route == "automatic"


def test_active_pipeline_enforces_reflection_bijection_and_rejects_forbidden_tool_calls():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)

    # A. Generator requesting a tool call is explicitly rejected.
    gen_tool_backend = ScriptedLLMBackend(
        [LLMResponse(tool_calls=[ToolCallRequest(id="tc-1", name="compare_dates", arguments={})])]
    )
    with pytest.raises(AgentOutputValidationError, match="outils"):
        ClaimsPipeline(llm_backend=gen_tool_backend).run(claim)

    # B. Reflection requesting a tool call is explicitly rejected.
    gen_payload = _valid_multimodal_generator_payload("CLM-SYN-001")
    ref_tool_backend = ScriptedLLMBackend(
        [
            LLMResponse(content=json.dumps(gen_payload, ensure_ascii=False)),
            LLMResponse(tool_calls=[ToolCallRequest(id="tc-2", name="compare_amounts", arguments={})]),
        ]
    )
    with pytest.raises(AgentOutputValidationError, match="outils"):
        ClaimsPipeline(llm_backend=ref_tool_backend).run(claim)

    # C. Reflection proposing a silent modification without bijective correction entry is rejected.
    mutated = json.loads(json.dumps(gen_payload))
    mutated["limitations"] = ["Limitation ajoutée silencieusement sans entrée de correction."]
    bad_bijection_reflection = {
        "claim_id": "CLM-SYN-001",
        "decision": "corrected",
        "justification": "Correction incomplète.",
        "critiques": [
            {
                "critique_id": "cr-1",
                "category": "inconsistent_assessment",
                "severity": "warning",
                "message": "Message.",
                "affected_target_type": "limitations",
                "affected_target_key": None,
                "why_incorrect": "Manquait une limitation.",
                "evidence_ids": [],
            }
        ],
        "corrections": [
            {
                "target_type": "incident_category",
                "operation": "update",
                "target_key": None,
                "field_name": None,
                "original_value": "collision",
                "corrected_value": "collision",
                "reason": "Fausse correction fantôme.",
                "critique_ids": ["cr-1"],
                "supporting_evidence_ids": [],
            }
        ],
        "corrected_output": mutated,
        "rejection_reason": None,
        "confidence": None,
        "requires_human_review": False,
    }
    bad_bij_backend = ScriptedLLMBackend(
        [
            LLMResponse(content=json.dumps(gen_payload, ensure_ascii=False)),
            LLMResponse(content=json.dumps(bad_bijection_reflection, ensure_ascii=False)),
        ]
    )
    with pytest.raises(AgentOutputValidationError):
        ClaimsPipeline(llm_backend=bad_bij_backend).run(claim)

    # D. Backend provider error propagates explicitly (never silently falls back to deterministic).
    failing_backend = ScriptedLLMBackend(
        [LLMProviderError("extraction_failed", "Simulated provider HTTP 503")]
    )
    with pytest.raises(LLMProviderError, match="HTTP 503"):
        ClaimsPipeline(llm_backend=failing_backend).run(claim)


# ---------------------------------------------------------------------------
# 3. Isolated Shadow EvidenceAnalysisAgent & Active-vs-Shadow Comparison
# ---------------------------------------------------------------------------


def test_shadow_evidence_agent_is_disabled_by_default_and_not_invoked(monkeypatch):
    called = False

    def _fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("EvidenceAnalysisAgent should not run when shadow mode is disabled.")

    monkeypatch.setattr(
        "vericlaim.orchestration.shadow_evaluation.EvidenceAnalysisAgent",
        _fail_if_called,
    )

    pipeline = ClaimsPipeline()
    assert pipeline.shadow_evidence_agent_config.enabled is False

    res = pipeline.run_from_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    assert called is False
    assert res.shadow_evidence_diagnostic is None
    assert res.shadow_comparison is None


def test_shadow_evidence_agent_runs_multi_turn_tools_in_isolation_and_compares_metrics():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS_PATH, POLICIES_PATH)
    gen_payload = _valid_multimodal_generator_payload("CLM-SYN-001")
    ref_payload = _approved_reflection_payload("CLM-SYN-001")

    # Shadow EvidenceAnalysisAgent payload (omits claim_id as required by RawAgentOutput schema)
    shadow_final_payload = {
        "incident_category": gen_payload["incident_category"],
        "relevance_assessments": gen_payload["relevance_assessments"],
        "consistency_findings": gen_payload["consistency_findings"],
        "limitations": gen_payload["limitations"],
    }

    # Shared backend handles:
    # Call 1: GeneratorAgent (tools=[])
    # Call 2: ReflectionAgent (tools=[])
    # Call 3: Shadow EvidenceAnalysisAgent Turn 1 (requests read-only tools from EvidenceToolRegistry)
    # Call 4: Shadow EvidenceAnalysisAgent Turn 2 (returns validated JSON)
    backend = ScriptedLLMBackend(
        [
            LLMResponse(content=json.dumps(gen_payload, ensure_ascii=False), prompt_tokens=200, completion_tokens=80),
            LLMResponse(content=json.dumps(ref_payload, ensure_ascii=False), prompt_tokens=300, completion_tokens=50),
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(id="sh-1", name="compare_dates", arguments={}),
                    ToolCallRequest(id="sh-2", name="compare_amounts", arguments={}),
                ],
                prompt_tokens=180,
                completion_tokens=40,
            ),
            LLMResponse(
                content=json.dumps(shadow_final_payload, ensure_ascii=False),
                prompt_tokens=260,
                completion_tokens=90,
            ),
        ]
    )

    baseline = ClaimsPipeline().run(claim)
    shadow_pipeline = ClaimsPipeline(
        llm_backend=backend,
        shadow_evidence_agent_config=ShadowEvidenceAgentConfig(enabled=True, max_tool_rounds=4),
    )
    res = shadow_pipeline.run(claim)

    assert [c["caller"] for c in backend.calls] == [
        "generator",
        "reflection",
        "evidence_analysis",
        "evidence_analysis",
    ]
    # Generator & Reflection received zero tools; EvidenceAnalysisAgent received the 6 read-only tools.
    assert backend.calls[0]["tools"] == []
    assert backend.calls[1]["tools"] == []
    shadow_tool_names = {t["function"]["name"] for t in backend.calls[2]["tools"]}
    assert {"compare_dates", "compare_amounts", "compare_damage_locations", "get_svg_analysis"}.issubset(
        shadow_tool_names
    )

    # Diagnostic & comparison populated cleanly.
    diag = res.shadow_evidence_diagnostic
    comp = res.shadow_comparison
    assert isinstance(diag, ShadowAgentDiagnostic)
    assert isinstance(comp, PathComparisonMetrics)
    assert diag.enabled is True
    assert diag.executed is True
    assert diag.status == "succeeded"
    assert diag.llm_calls == 2
    assert diag.tool_calls_total == 2
    assert set(diag.tool_calls_used) == {"compare_dates", "compare_amounts"}
    assert diag.invalid_evidence_ids == ()
    assert diag.prompt_tokens == 440
    assert diag.completion_tokens == 130

    assert comp.shadow_status == "succeeded"
    assert comp.incident_category_match is True
    assert comp.relevance_agreement_rate == 1.0
    assert comp.contradiction_agreement is True
    assert comp.active_valid_citations_only is True
    assert comp.shadow_valid_citations_only is True
    assert comp.active_store_coverage_ratio == 1.0
    assert comp.shadow_store_coverage_ratio == 1.0

    # Isolation guarantee: active business decisions and EvidenceStore remain unchanged.
    assert res.final_decision == baseline.final_decision
    assert res.coverage_assessment == baseline.coverage_assessment
    assert res.fraud_assessment == baseline.fraud_assessment
    assert [ev.evidence_id for ev in res.evidence_store.evidences] == [
        ev.evidence_id for ev in baseline.evidence_store.evidences
    ]


def test_shadow_agent_failure_is_isolated_redacts_secrets_and_preserves_final_decision():
    claim = load_synthetic_claim("CLM-SYN-003", CLAIMS_PATH, POLICIES_PATH)
    baseline = ClaimsPipeline().run(claim)

    failing_shadow_backend = ScriptedLLMBackend(
        [LLMProviderError("extraction_failed", "Provider failed with key sk_live_leak_12345")]
    )
    res = ClaimsPipeline(
        shadow_evidence_agent_config=ShadowEvidenceAgentConfig(enabled=True),
        shadow_llm_backend=failing_shadow_backend,
    ).run(claim)

    # Pipeline succeeded and preserved exact CLM-SYN-003 fraud_review decision!
    assert res.final_decision == baseline.final_decision
    assert res.final_decision.final_route == "fraud_review"
    assert res.final_decision.fraud_risk == "high"
    assert res.coverage_assessment == baseline.coverage_assessment

    # Shadow failure recorded explicitly with secrets redacted.
    diag = res.shadow_evidence_diagnostic
    assert diag is not None
    assert diag.status == "failed"
    assert diag.executed is True
    assert diag.error_type == "LLMProviderError"
    assert diag.error_message is not None
    assert "sk_live_leak_12345" not in diag.error_message
    assert "[REDACTED]" in diag.error_message

    assert res.shadow_comparison is not None
    assert res.shadow_comparison.shadow_status == "failed"


def test_shadow_agent_never_runs_or_interferes_when_early_exit_triggers():
    excl_claim = NormalizedClaim(
        claim_id="CLM-SHADOW-EE-001",
        domain="auto",
        reported_by="policyholder",
        incident=IncidentInfo(
            incident_date=date(2026, 11, 20),
            incident_type="mechanical_failure",
            description="Engine failure without a collision.",
        ),
        declared_amount_eur=2500.0,
        declared_amount_source_ref="synthetic#CLM-SHADOW-EE-001/estimated_amount_eur",
        source_format="synthetic_dataset",
        source_file="synthetic.json",
        policy=PolicyInfo(
            policy_id="POL-SYN-AUTO-003",
            product="auto-standard",
            effective_from=date(2026, 6, 1),
            effective_to=date(2026, 12, 31),
            coverages=["collision_damage"],
            deductible_eur=750.0,
            source_ref="policies.json#POL-SYN-AUTO-003",
        ),
        attachments=[],
    )

    shadow_backend = ScriptedLLMBackend([])
    res = ClaimsPipeline(
        early_exit_mode="enabled",
        shadow_evidence_agent_config=ShadowEvidenceAgentConfig(enabled=True),
        shadow_llm_backend=shadow_backend,
    ).run(excl_claim)

    assert res.early_exit_used is True
    assert res.decision_basis == "preliminary_early_exit"
    assert res.final_decision.final_route == "automatic"
    assert res.final_decision.coverage_decision == "not_covered"
    assert shadow_backend.calls == []
    assert res.shadow_evidence_diagnostic is not None
    assert res.shadow_evidence_diagnostic.status == "skipped_early_exit"
    assert res.shadow_evidence_diagnostic.executed is False


def test_four_synthetic_claims_active_vs_shadow_evaluation_harness():
    """Run all 4 synthetic claims with shadow EvidenceAnalysisAgent (offline tool-calling backend)."""
    baseline_pipeline = ClaimsPipeline(early_exit_mode="shadow")
    shadow_pipeline = ClaimsPipeline(
        early_exit_mode="shadow",
        shadow_evidence_agent_config=ShadowEvidenceAgentConfig(enabled=True, max_tool_rounds=5),
    )

    for cid in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
        base = baseline_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)
        res = shadow_pipeline.run_from_synthetic_claim(cid, CLAIMS_PATH, POLICIES_PATH)

        # Deterministic coverage, fraud, and routing decisions are strictly identical.
        assert res.final_decision == base.final_decision
        assert res.coverage_assessment == base.coverage_assessment
        assert res.fraud_assessment == base.fraud_assessment

        assert res.shadow_evidence_diagnostic is not None
        assert res.shadow_evidence_diagnostic.status == "succeeded"
        assert res.shadow_evidence_diagnostic.invalid_evidence_ids == ()

        comp = res.shadow_comparison
        assert comp is not None
        assert comp.incident_category_match is True
        assert comp.relevance_agreement_rate == 1.0
        assert comp.contradiction_agreement is True
        assert comp.active_valid_citations_only is True
        assert comp.shadow_valid_citations_only is True
        assert comp.active_store_coverage_ratio == 1.0
        assert comp.shadow_store_coverage_ratio == 1.0
