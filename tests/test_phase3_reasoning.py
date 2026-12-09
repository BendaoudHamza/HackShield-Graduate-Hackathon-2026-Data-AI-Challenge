"""Phase 3 tests: EXIF/audio consistency, FreeLLMAPI RAG embeddings, hybrid fraud, and retries."""

from __future__ import annotations

import json
from typing import Any

import pytest

from vericlaim.arbitrator import BlindArbitrator
from vericlaim.arbitrator.blind_arbitrator import LLMArbitratorDraft
from vericlaim.auditor import ConsistencyAuditor
from vericlaim.config import Settings, get_settings
from vericlaim.fraud import FraudScorer
from vericlaim.llm import LiteLLMClient, LLMCallStats, LLMUnavailableError
from vericlaim.rag import HybridContractRAG, parse_contract_clauses
from vericlaim.schemas import (
    ConsistencyStatus,
    CoverageDecision,
    ErrorState,
    EvidenceItem,
    EvidenceStore,
    FraudRiskLevel,
    RouteDecision,
    SourceType,
)


def test_auditor_and_fraud_detect_exif_and_audio_contradictions() -> None:
    evidences = [
        EvidenceItem(
            evidence_id="ev-form-incident-date",
            source_type=SourceType.FORM,
            claim="Sinistre le 2026-11-20",
            confidence=1.0,
            attributes={"incident_date": "2026-11-20"},
        ),
        EvidenceItem(
            evidence_id="ev-form-incident-type",
            source_type=SourceType.FORM,
            claim="collision",
            confidence=1.0,
            attributes={"incident_type": "collision", "description": "Lateral scrape"},
        ),
        EvidenceItem(
            evidence_id="ev-form-declared-amount",
            source_type=SourceType.FORM,
            claim="2000 EUR",
            confidence=1.0,
            attributes={"declared_amount_eur": 2000.0},
        ),
        EvidenceItem(
            evidence_id="ev-policy-coverage",
            source_type=SourceType.CONTRACT,
            claim="collision covered",
            confidence=1.0,
            attributes={"coverage": ["collision_damage"], "deductible_eur": 300.0},
        ),
        EvidenceItem(
            evidence_id="ev-image-photo-old",
            source_type=SourceType.IMAGE,
            claim="Photo dommage portiere",
            confidence=0.9,
            attributes={
                "zone": "portiere avant gauche",
                "severity": "moderate",
                "damage_detected": True,
                "exif_date": "2026-08-05",
            },
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-amount",
            source_type=SourceType.PDF,
            claim="2000 EUR",
            confidence=0.98,
            attributes={"amount_eur": 2000.0, "estimate_date": "2026-11-21"},
        ),
        EvidenceItem(
            evidence_id="ev-audio-call",
            source_type=SourceType.AUDIO,
            claim="Client mentionne une autre date et montant.",
            confidence=0.88,
            attributes={
                "claimed_incident_date": "2026-11-10",
                "claimed_amount_eur": 5500.0,
                "claimed_zone": "pare-chocs avant",
            },
        ),
    ]

    ctx = ConsistencyAuditor().audit(evidences)
    assert ctx.image_exif_predates_incident is True
    assert ctx.audio_date_mismatch is True
    assert ctx.audio_amount_mismatch is True
    assert ctx.audio_zone_mismatch is True
    assert ctx.assessment.status == ConsistencyStatus.INCONSISTENT

    assessment, risk = FraudScorer().score(ctx)
    assert risk == FraudRiskLevel.HIGH
    assert assessment.score >= 0.55
    assert any("EXIF" in s for s in assessment.signals)
    assert any("audio" in s.lower() for s in assessment.signals)


@pytest.mark.asyncio
async def test_hybrid_rag_uses_freellmapi_embeddings_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
    )
    client = LiteLLMClient(settings)
    rag = HybridContractRAG(get_settings().default_contract_path)

    async def fake_embed(texts: list[str]) -> list[list[float]]:
        return [[float(i + 1), 1.0, 0.5] for i, _ in enumerate(texts)]

    monkeypatch.setattr(client, "embed_texts", fake_embed)
    clauses, used_dense = await rag.retrieve_async("collision deductible", llm_client=client)
    assert used_dense is True
    assert len(clauses) == 5

    async def failing_embed(texts: list[str]) -> list[list[float]]:
        raise LLMUnavailableError("down")

    rag2 = HybridContractRAG(get_settings().default_contract_path)
    monkeypatch.setattr(client, "embed_texts", failing_embed)
    clauses_fb, used_dense_fb = await rag2.retrieve_async("mechanical failure", llm_client=client)
    assert used_dense_fb is False
    assert clauses_fb[0].clause_id == "C-02"


@pytest.mark.asyncio
async def test_hybrid_fraud_scorer_clamps_llm_weak_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vericlaim.fraud.scorer import WeakFraudSignals

    settings = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
    )
    client = LiteLLMClient(settings)

    async def fake_structured(**kwargs: Any) -> tuple[WeakFraudSignals, LLMCallStats]:
        return (
            WeakFraudSignals(
                narrative_risk_delta=0.12,
                weak_signals=["Description tres vague sur lieu exact."],
            ),
            LLMCallStats(latency_ms=8.0, used_llm=True, routed_via="google/gemini-2.5-flash"),
        )

    monkeypatch.setattr(client, "complete_structured", fake_structured)
    evidences = [
        EvidenceItem(
            evidence_id="ev-form-incident-date",
            source_type=SourceType.FORM,
            claim="2026-11-17",
            confidence=1.0,
            attributes={"incident_date": "2026-11-17"},
        ),
        EvidenceItem(
            evidence_id="ev-policy-coverage",
            source_type=SourceType.CONTRACT,
            claim="collision",
            confidence=1.0,
            attributes={"coverage": ["collision_damage"], "deductible_eur": 300.0},
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-amount",
            source_type=SourceType.PDF,
            claim="1850 EUR",
            confidence=0.98,
            attributes={"amount_eur": 1850.0, "estimate_date": "2026-11-18"},
        ),
        EvidenceItem(
            evidence_id="ev-image-left",
            source_type=SourceType.IMAGE,
            claim="Dommage gauche",
            confidence=0.9,
            attributes={
                "zone": "portiere avant gauche",
                "severity": "moderate",
                "damage_detected": True,
            },
        ),
    ]
    ctx = ConsistencyAuditor().audit(evidences)
    assessment, risk, telemetry = await FraudScorer(settings).score_async(
        ctx, evidences, llm_client=client
    )
    assert risk == FraudRiskLevel.LOW
    assert assessment.score == 0.20
    assert telemetry.routed_via == "google/gemini-2.5-flash"
    assert any("Signal faible LLM" in s for s in assessment.signals)


@pytest.mark.asyncio
async def test_blind_arbitrator_retries_and_flags_citation_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_settings = get_settings()
    raw = json.loads(
        (base_settings.sample_claim_path.parent / "expected-evidence-store.json").read_text(
            encoding="utf-8"
        )
    )
    raw["evidences"][-1]["attributes"]["coverage"] = ["collision_damage"]
    raw["evidences"][-1]["attributes"]["deductible_eur"] = 300.0
    store = EvidenceStore.model_validate(raw)
    clauses = parse_contract_clauses(base_settings.default_contract_path)

    online_cfg = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
        max_arbitrator_retries=1,
    )
    client = LiteLLMClient(online_cfg)

    # Case 1: Self-corrects on retry #2
    attempts_1 = {"n": 0}

    async def self_correcting_llm(**kwargs: Any) -> tuple[LLMArbitratorDraft, LLMCallStats]:
        attempts_1["n"] += 1
        cits = (
            ["ev-invented-999", "C-01", "C-05"]
            if attempts_1["n"] == 1
            else ["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"]
        )
        return (
            LLMArbitratorDraft(
                decision=CoverageDecision.COVERED,
                route=RouteDecision.AUTOMATIC,
                eligible_amount_eur=1550.0,
                citations=cits,
                confidence=0.91,
                needs_human_review=False,
                explanation="Collision couverte moins franchise.",
            ),
            LLMCallStats(latency_ms=10.0, used_llm=True, routed_via="auto"),
        )

    monkeypatch.setattr(client, "complete_structured", self_correcting_llm)
    arb = BlindArbitrator(llm_client=client, settings=online_cfg)
    dec, val, retries, _, err = await arb.arbitrate(store, clauses)
    assert err is None
    assert retries == 1
    assert val.valid is True
    assert dec.decision == CoverageDecision.COVERED

    # Case 2: All retries hallucinate -> explicit CITATION_INVALID + HUMAN_REVIEW
    async def always_hallucinating(**kwargs: Any) -> tuple[LLMArbitratorDraft, LLMCallStats]:
        return (
            LLMArbitratorDraft(
                decision=CoverageDecision.COVERED,
                route=RouteDecision.AUTOMATIC,
                eligible_amount_eur=1550.0,
                citations=["ev-fake-id", "C-99"],
                confidence=0.9,
                needs_human_review=False,
                explanation="Bad citations",
            ),
            LLMCallStats(latency_ms=10.0, used_llm=True),
        )

    monkeypatch.setattr(client, "complete_structured", always_hallucinating)
    dec2, _, retries2, _, err2 = await arb.arbitrate(store, clauses)
    assert err2 == ErrorState.CITATION_INVALID
    assert retries2 == 2
    assert dec2.route == RouteDecision.HUMAN_REVIEW
    assert dec2.needs_human_review is True
