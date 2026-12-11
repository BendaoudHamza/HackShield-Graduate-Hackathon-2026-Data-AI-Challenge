"""Opt-in Live LLM Integration Tests (skipped by default in offline regression suite).

How to run explicitly (PowerShell):
    $env:VERICLAIM_RUN_LIVE_LLM_TESTS="1"
    uv run pytest -v -s tests/test_live_llm_integration.py

Required environment variables (or local ignored .env):
    - LLM_API_KEY
    - LLM_MODEL
    - LLM_BASE_URL (optional; defaults to https://api.openai.com/v1)

Uses ONLY synthetic claim fixtures (CLM-SYN-001..004) and never prints API keys or tokens.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vericlaim.orchestration import (
    ClaimsPipeline,
    LLMRuntimeConfig,
    ShadowEvidenceAgentConfig,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"

_LIVE_FLAG_ENABLED = os.environ.get("VERICLAIM_RUN_LIVE_LLM_TESTS") == "1"

pytestmark = pytest.mark.skipif(
    not _LIVE_FLAG_ENABLED,
    reason="Opt-in live LLM tests disabled (set VERICLAIM_RUN_LIVE_LLM_TESTS=1 to run).",
)


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_live_llm_active_and_shadow_pipeline_on_synthetic_claims(claim_id: str):
    """Execute Generator + Reflection + isolated shadow EvidenceAnalysisAgent against a live LLM."""
    cfg = LLMRuntimeConfig.from_env(
        REPO_ROOT / ".env",
        mode="live",
        timeout_seconds=30.0,
        max_rate_limit_retries=2,
        generator_validation_retries=1,
        reflection_validation_retries=1,
    )
    meta = cfg.safe_metadata()
    assert meta["mode"] == "live"
    assert meta["model"] is not None
    assert meta["has_api_key"] is True

    pipeline = ClaimsPipeline(
        early_exit_mode="shadow",
        llm_config=cfg,
        shadow_evidence_agent_config=ShadowEvidenceAgentConfig(
            enabled=True,
            max_tool_rounds=3,
            max_validation_retries=1,
        ),
    )

    result = pipeline.run_from_synthetic_claim(claim_id, CLAIMS_PATH, POLICIES_PATH)

    # Validate active path contracts & evidence citations (never assert exact natural-language wording).
    assert result.claim_id == claim_id
    assert result.early_exit_used is False
    assert result.final_analysis is not None
    assert result.final_analysis.total_metrics.llm_calls >= 1

    valid_eids = {ev.evidence_id for ev in result.evidence_store.evidences}
    for eid in result.final_decision.evidence_ids:
        assert eid in valid_eids
    for cid in result.final_decision.all_clause_ids:
        assert cid in result.policy_package.clauses

    # Validate isolated shadow diagnostic & comparison record.
    diag = result.shadow_evidence_diagnostic
    comp = result.shadow_comparison
    assert diag is not None
    assert diag.enabled is True
    assert diag.executed is True
    assert diag.status in ("succeeded", "failed")
    assert diag.invalid_evidence_ids == ()
    assert comp is not None

    # Safe diagnostic summary (model ID, latency, usage metadata — zero credentials).
    m = result.final_analysis.total_metrics
    print(
        f"[LIVE LLM] {claim_id} | model={meta['model']} | "
        f"active(calls={m.llm_calls}, tokens={m.prompt_tokens}/{m.completion_tokens}, "
        f"latency_ms={m.latency_ms}, validation={result.final_analysis.validation_passed}, "
        f"route={result.final_decision.final_route}) | "
        f"shadow(status={diag.status}, calls={diag.llm_calls}, tools={diag.tool_calls_total}, "
        f"tokens={diag.prompt_tokens}/{diag.completion_tokens}, latency_ms={diag.latency_ms}) | "
        f"agreement(cat={comp.incident_category_match}, rel={comp.relevance_agreement_rate}, "
        f"contradictions={comp.contradiction_agreement})"
    )
