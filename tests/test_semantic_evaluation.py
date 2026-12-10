"""Tests sémantiques et de sécurité hors ligne pour le Milestone 2.1 (sans clé API)."""

import io
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from vericlaim.analysis import (
    AgentOutputValidationError,
    EvidenceAnalysisAgent,
    EvidenceToolRegistry,
    LLMProviderError,
    LLMResponse,
    OpenAICompatibleLLMBackend,
    ToolCallRequest,
    analyze_evidence_consistency,
)
from vericlaim.ingestion import build_evidence_store, load_sample_claim
from vericlaim.schemas import (
    AgentExecutionMetrics,
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CLAIM = REPO_ROOT / "data" / "sample-claim" / "claim.json"


class _MockLLM:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        return self._responses.pop(0)


def _store(
    *,
    claim_id: str = "CLM-SEM-001",
    incident_date: str = "2026-11-17",
    incident_type: str | None = None,
    description: str = "Porte avant gauche endommagee.",
    declared_amount: float = 1850.0,
    estimate_date: str | None = "2026-11-18",
    estimate_amount: float | None = 1850.0,
    estimate_zone: str | None = "aile avant gauche et portiere avant gauche",
    image_zone: str | None = "portiere avant gauche",
    image_damage: bool | None = True,
) -> EvidenceStore:
    desc_attrs: dict = {"description": description}
    if incident_type is not None:
        desc_attrs["incident_type"] = incident_type

    evidences = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref="claim.json#date",
            claim=f"Date : {incident_date}.",
            confidence=1.0,
            attributes={"incident_date": incident_date},
        ),
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref="claim.json#description",
            claim=description,
            confidence=1.0,
            attributes=desc_attrs,
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref="claim.json#amount",
            claim=f"Montant : {declared_amount}.",
            confidence=1.0,
            attributes={"declared_amount_eur": declared_amount},
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref="policy.json#POL-X",
            claim="Garantie collision active.",
            confidence=1.0,
            attributes={"policy_id": "POL-X", "coverages": ["collision_damage"], "deductible_eur": 300},
        ),
    ]
    if estimate_date is not None and estimate_amount is not None and estimate_zone is not None:
        evidences.extend(
            [
                Evidence(
                    evidence_id="ev-pdf-estimate-zone",
                    source_type="pdf",
                    source_ref="est.txt#Zone",
                    claim=f"Zone : {estimate_zone}.",
                    confidence=0.99,
                    attributes={"damaged_zone": estimate_zone},
                ),
                Evidence(
                    evidence_id="ev-pdf-estimate-amount",
                    source_type="pdf",
                    source_ref="est.txt#Montant",
                    claim=f"Montant : {estimate_amount} EUR.",
                    confidence=0.99,
                    attributes={"amount_eur": estimate_amount},
                ),
                Evidence(
                    evidence_id="ev-pdf-estimate-date",
                    source_type="pdf",
                    source_ref="est.txt#Date",
                    claim=f"Date : {estimate_date}.",
                    confidence=0.99,
                    attributes={"estimate_date": estimate_date},
                ),
            ]
        )
    if image_zone is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-image-left",
                source_type="image",
                source_ref="img.svg#zone",
                claim=f"Constat visuel sur {image_zone}.",
                confidence=0.9,
                attributes={"zone": image_zone, "damage_detected": image_damage, "severity": "moderate"},
            )
        )
    return EvidenceStore(
        claim_id=claim_id,
        domain="auto",
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )


# ----------------------------------------- A. Reformulations sémantiques
@pytest.mark.parametrize(
    "claim_id,description",
    [
        ("CLM-REF-A", "Porte avant gauche endommagée."),
        ("CLM-REF-B", "Impact sur le côté conducteur, au niveau de la porte avant."),
        ("CLM-REF-C", "Dégâts de carrosserie sur la partie latérale gauche."),
    ],
)
def test_semantic_reformulations_recognized_independently_of_ids(claim_id, description):
    claim = load_sample_claim(SAMPLE_CLAIM)
    claim.claim_id = claim_id
    claim.incident.description = description
    store = _store(claim_id=claim_id, description=description)

    baseline = analyze_evidence_consistency(store)
    agent_res = EvidenceAnalysisAgent().analyze(claim, store)

    assert baseline.incident_category == "collision"
    assert baseline.evidence_store.consistency.status == "consistent"
    assert agent_res.incident_category == "collision"
    assert agent_res.evidence_store.consistency.status == "consistent"
    assert all(r.status == "relevant" for r in agent_res.relevance)


# ----------------------------------------- B. Informations ambiguës
def test_vague_description_and_partial_estimate_yield_uncertain():
    store = _store(
        claim_id="CLM-AMB-1",
        description="Problème constaté sur le véhicule.",
        estimate_zone="reparation diverse sans detail",
        image_zone="zone non identifiee",
        image_damage=None,
    )
    res = analyze_evidence_consistency(store)
    rel = res.relevance_by_id()
    assert res.incident_category == "unknown"
    assert rel["ev-pdf-estimate-zone"].status == "uncertain"
    assert rel["ev-image-left"].status == "uncertain"
    assert all(f.outcome != "inconsistent" for f in res.findings)
    assert res.evidence_store.fraud.score == 0.0


def test_unidentifiable_location_or_missing_estimate_is_ambiguous_not_fraud():
    no_est = _store(
        claim_id="CLM-AMB-2",
        incident_type="collision",
        description="Choc lateral gauche.",
        estimate_date=None,
        estimate_amount=None,
        estimate_zone=None,
        image_zone="zone non identifiee",
        image_damage=None,
    )
    res = analyze_evidence_consistency(no_est)
    assert res.evidence_store.consistency.status == "ambiguous"
    assert res.evidence_store.fraud.score == 0.0
    assert res.evidence_store.fraud.signals == []


# ----------------------------------------- C. Contradictions
def test_contradictions_dates_amounts_and_incompatible_zones():
    bad_date = analyze_evidence_consistency(
        _store(incident_date="2026-11-25", estimate_date="2026-11-18")
    )
    assert bad_date.evidence_store.consistency.status == "inconsistent"

    bad_amount = analyze_evidence_consistency(
        _store(declared_amount=5000.0, estimate_amount=1500.0)
    )
    assert bad_amount.evidence_store.consistency.status == "inconsistent"

    # Déclaration et devis sur des côtés opposés (conducteur/gauche vs droit)
    bad_zone = analyze_evidence_consistency(
        _store(
            description="Impact sur le côté conducteur, au niveau de la porte avant.",
            estimate_zone="portiere arriere droite et aile droite",
            image_zone=None,
        )
    )
    assert bad_zone.evidence_store.consistency.status == "inconsistent"
    assert any(
        f.check == "incident_vs_estimate_damage" and f.outcome == "inconsistent"
        for f in bad_zone.findings
    )


# ----------------------------------------- D. Séparation des responsabilités
def test_responsibility_separation_and_no_decision_or_fraud_mutation():
    mech = _store(
        claim_id="CLM-SEP-99",
        incident_type="mechanical_failure",
        description="Panne moteur sans collision.",
        incident_date="2026-11-28",
        estimate_date="2026-11-18",
        declared_amount=3100.0,
        estimate_amount=1850.0,
        image_zone="pare-chocs avant",
        image_damage=False,
    )
    res = analyze_evidence_consistency(mech)
    assert res.evidence_store.consistency.status == "consistent"
    assert res.evidence_store.fraud.score == 0.0
    assert res.evidence_store.fraud.signals == []
    dumped = res.evidence_store.model_dump()
    assert "coverage_decision" not in dumped
    assert "route" not in dumped


# ----------------------------------------- E. Sanitisation, cache et métriques
def test_http_error_sanitizes_private_org_and_api_keys(monkeypatch):
    def fake_urlopen(req, timeout=30.0):
        raise urllib.error.HTTPError(
            req.full_url,
            429,
            "Too Many Requests",
            hdrs={},  # type: ignore[arg-type]
            fp=io.BytesIO(
                b'{"error":{"message":"Rate limit in organization org_01secret999 with key gsk_secret123 or AIzaDemoKey12345."}}'
            ),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    backend = OpenAICompatibleLLMBackend(api_key="gsk_secret123", model="m", max_rate_limit_retries=0)
    with pytest.raises(LLMProviderError) as exc:
        backend.complete([{"role": "user", "content": "hi"}], [])
    assert "org_01secret999" not in exc.value.message
    assert "gsk_secret123" not in exc.value.message
    assert "AIzaDemoKey12345" not in exc.value.message
    assert "[REDACTED]" in exc.value.message


def test_agent_collects_metrics_and_caches_duplicate_tool_calls():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)

    registry = EvidenceToolRegistry(claim, store)
    r1 = registry.execute("compare_dates", {})
    r2 = registry.execute("compare_dates", {})
    assert r1 == r2
    assert registry.calls[0]["cached"] is False
    assert registry.calls[1]["cached"] is True

    valid_json = json.dumps(
        {
            "incident_category": "collision",
            "relevance_assessments": [
                {"evidence_id": e.evidence_id, "status": "relevant", "reason": "ok", "evidence_domain": "unknown"}
                for e in store.evidences
            ],
            "consistency_findings": [],
            "limitations": [],
        }
    )
    backend = _MockLLM(
        [
            LLMResponse(
                tool_calls=[ToolCallRequest(id="1", name="compare_dates", arguments={})],
                prompt_tokens=300,
                completion_tokens=40,
                http_429_count=1,
                retry_count=1,
            ),
            LLMResponse(
                content=valid_json,
                prompt_tokens=350,
                completion_tokens=120,
            ),
        ]
    )
    res = EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert isinstance(res.metrics, AgentExecutionMetrics)
    assert res.metrics.llm_calls == 2
    assert res.metrics.prompt_tokens == 650
    assert res.metrics.completion_tokens == 160
    assert res.metrics.http_429_count == 1
    assert res.metrics.rate_limit_retries == 1
    assert res.metrics.validation_retries == 0
    assert res.metrics.latency_ms >= 0.0


def test_not_applicable_evidence_rejected_in_ambiguous_finding():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    rels = [
        {
            "evidence_id": e.evidence_id,
            "status": "not_applicable" if e.source_type == "pdf" else "relevant",
            "reason": "Raison.",
            "evidence_domain": "unknown",
        }
        for e in store.evidences
    ]
    bad = json.dumps(
        {
            "incident_category": "mechanical_failure",
            "relevance_assessments": rels,
            "consistency_findings": [
                {
                    "check": "evidence_sufficiency",
                    "outcome": "ambiguous",
                    "message": "Ambiguïté artificielle sur preuve non applicable.",
                    "evidence_ids": ["ev-pdf-estimate-amount"],
                }
            ],
            "limitations": [],
        }
    )
    with pytest.raises(AgentOutputValidationError) as exc:
        EvidenceAnalysisAgent(backend=_MockLLM([LLMResponse(content=bad)])).analyze(claim, store)
    assert exc.value.error_code == "extraction_failed"


def test_preserves_gemini_extra_content_thought_signature(monkeypatch):
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    valid_json = json.dumps(
        {
            "incident_category": "collision",
            "relevance_assessments": [
                {"evidence_id": e.evidence_id, "status": "relevant", "reason": "ok", "evidence_domain": "unknown"}
                for e in store.evidences
            ],
            "consistency_findings": [],
            "limitations": [],
        }
    )
    sent_payloads: list[dict] = []
    call_idx = 0

    class _FakeResp:
        def __init__(self, body: dict) -> None:
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(self._body).encode("utf-8")

    def fake_urlopen(req, timeout=90.0):
        nonlocal call_idx
        sent_payloads.append(json.loads(req.data.decode("utf-8")))
        call_idx += 1
        if call_idx == 1:
            return _FakeResp(
                {
                    "choices": [
                        {
                            "message": {
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call-gem-1",
                                        "type": "function",
                                        "function": {"name": "compare_dates", "arguments": "{}"},
                                        "extra_content": {"google": {"thought_signature": "sig-123"}},
                                    }
                                ],
                            }
                        }
                    ]
                }
            )
        return _FakeResp({"choices": [{"message": {"content": valid_json}}]})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    backend = OpenAICompatibleLLMBackend(api_key="AIzaDemoKey", model="gemini-3.8-flash")
    res = EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert res.evidence_store.consistency.status == "consistent"
    second_turn_messages = sent_payloads[1]["messages"]
    assistant_msg = next(m for m in second_turn_messages if m.get("role") == "assistant")
    assert assistant_msg["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "sig-123"}}
