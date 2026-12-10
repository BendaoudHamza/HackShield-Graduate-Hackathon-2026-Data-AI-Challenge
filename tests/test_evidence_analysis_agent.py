import json
import logging
from pathlib import Path

import pytest

from vericlaim.analysis import (
    AgentOutputValidationError,
    AgentToolError,
    EvidenceAnalysisAgent,
    EvidenceToolRegistry,
    LLMProviderError,
    LLMResponse,
    OpenAICompatibleLLMBackend,
    ToolCallRequest,
    analyze_evidence_consistency,
    load_env_file,
)
from vericlaim.ingestion import build_evidence_store, load_sample_claim, load_synthetic_claim
from vericlaim.schemas import Evidence, EvidenceStore, IngestionError

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CLAIM = REPO_ROOT / "data" / "sample-claim" / "claim.json"
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"


class ScriptedLLMBackend:
    """Backend simulé rejouant une séquence prédéfinie de réponses LLM."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.received_messages: list[list[dict]] = []

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.received_messages.append(messages)
        if not self._responses:
            raise AssertionError("ScriptedLLMBackend n'a plus de réponse programmée.")
        return self._responses.pop(0)


def _all_relevant_json(
    store: EvidenceStore,
    *,
    incident_category: str = "collision",
    findings: list[dict] | None = None,
    overrides: dict[str, tuple[str, str]] | None = None,
) -> str:
    overrides = overrides or {}
    rels = []
    for ev in store.evidences:
        status, reason = overrides.get(ev.evidence_id, ("relevant", "Preuve pertinente pour le sinistre."))
        rels.append(
            {
                "evidence_id": ev.evidence_id,
                "status": status,
                "reason": reason,
                "evidence_domain": "unknown",
            }
        )
    return json.dumps(
        {
            "incident_category": incident_category,
            "relevance_assessments": rels,
            "consistency_findings": findings or [],
            "limitations": [],
        }
    )


# ---------------------------------------------- 4 cas officiels & comparaison
@pytest.mark.parametrize(
    "claim_id,expected_status",
    [
        ("CLM-SYN-001", "consistent"),
        ("CLM-SYN-002", "ambiguous"),
        ("CLM-SYN-003", "inconsistent"),
        ("CLM-SYN-004", "consistent"),
    ],
)
def test_agent_matches_baseline_on_official_synthetic_cases(claim_id, expected_status):
    claim = load_synthetic_claim(claim_id, CLAIMS, POLICIES)
    store = build_evidence_store(claim)

    baseline = analyze_evidence_consistency(store)
    agent_result = EvidenceAnalysisAgent().analyze(claim, store)

    assert agent_result.analysis_mode == "hybrid_agent"
    assert agent_result.evidence_store.consistency.status == expected_status
    assert agent_result.evidence_store.consistency.status == baseline.evidence_store.consistency.status
    assert agent_result.incident_category == baseline.incident_category
    assert {r.evidence_id: r.status for r in agent_result.relevance} == {
        r.evidence_id: r.status for r in baseline.relevance
    }
    assert len(agent_result.evidence_store.evidences) == len(store.evidences)
    assert agent_result.evidence_store.fraud.score == 0.0
    assert agent_result.evidence_store.fraud.signals == []
    assert "compare_dates" in agent_result.tool_calls_used
    assert "validate_evidence_references" in agent_result.tool_calls_used


def test_agent_sample_claim_and_contract_compliance():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    result = EvidenceAnalysisAgent().analyze(claim, store)

    assert result.evidence_store.consistency.status == "consistent"
    assert len(result.evidence_store.evidences) == 11
    schema = json.loads((REPO_ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))
    dumped = result.evidence_store.model_dump(mode="json")
    assert set(schema["required"]) <= set(dumped)
    assert dumped["consistency"]["status"] in schema["properties"]["consistency"]["properties"]["status"]["enum"]


def test_syn_004_preserves_estimate_with_provenance_and_excludes_from_checks():
    claim = load_synthetic_claim("CLM-SYN-004", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    res = EvidenceAnalysisAgent().analyze(claim, store)

    by_id = {e.evidence_id: e for e in res.evidence_store.evidences}
    assert by_id["ev-pdf-estimate-amount"].source_ref == "repair-estimate.txt#Montant total TTC"
    assert by_id["ev-pdf-estimate-amount"].attributes["relevance_status"] == "not_applicable"
    assert res.evidence_store.consistency.status == "consistent"
    assert res.evidence_store.fraud.score == 0.0


# ------------------------------------------------ tests individuels des outils
def test_tools_execute_deterministically_without_filesystem_access():
    claim = load_synthetic_claim("CLM-SYN-003", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    # Simuler des chemins bruts inexistants pour prouver qu'aucun outil ne lit le disque.
    for att in claim.attachments:
        att.resolved_path = Path("Z:/inexistant/fichier.svg")

    registry = EvidenceToolRegistry(claim, store)
    assert len(registry.tool_schemas()) == 6

    lex = registry.execute("analyze_text_lexically", {"text": "Choc latéral gauche sans gravité."})
    assert "lateral" in lex["spatial_zones"]
    assert "left" in lex["spatial_zones"]
    assert "choc" in lex["collision_terms"]

    svg = registry.execute("get_svg_analysis", {})
    assert svg["count"] == 1
    assert svg["images"][0]["evidence_id"] == "ev-image-damage-left-side"
    assert registry.execute("get_svg_analysis", {"evidence_id": "ev-unknown"})["found"] is False

    dates = registry.execute("compare_dates", {})
    assert dates["status"] == "inconsistent"
    assert dates["document_predates_incident"] is True
    assert dates["delta_days"] == -7

    amounts = registry.execute("compare_amounts", {})
    assert amounts["status"] == "inconsistent"
    assert amounts["absolute_diff_eur"] == 7950.0

    locs = registry.execute("compare_damage_locations", {})
    assert locs["status"] == "consistent"

    refs = registry.execute(
        "validate_evidence_references",
        {"evidence_ids": ["ev-form-incident-date", "ev-fake-999"]},
    )
    assert refs == {
        "valid": False,
        "existing_ids": ["ev-form-incident-date"],
        "missing_ids": ["ev-fake-999"],
    }


def test_unauthorized_tool_rejected():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    registry = EvidenceToolRegistry(claim, store)
    with pytest.raises(AgentToolError):
        registry.execute("delete_file", {"path": "claim.json"})


# ------------------------------------ scénarios sémantiques & multi-tours LLM
def test_paraphrased_description_handled_by_hybrid_agent():
    claim = load_sample_claim(SAMPLE_CLAIM)
    claim.incident.description = (
        "J'ai frotte un pilier en beton dans le parking souterrain, le flanc cote conducteur est raye."
    )
    store = build_evidence_store(claim)

    final_json = _all_relevant_json(
        store,
        incident_category="collision",
        findings=[
            {
                "check": "incident_vs_document_date",
                "outcome": "consistent",
                "message": "Le devis du 2026-11-18 est postérieur au sinistre du 2026-11-17.",
                "evidence_ids": ["ev-form-incident-date", "ev-pdf-estimate-date"],
            },
            {
                "check": "declared_vs_estimate_amount",
                "outcome": "consistent",
                "message": "Montant déclaré et montant du devis identiques (1850 EUR).",
                "evidence_ids": ["ev-form-declared-amount", "ev-pdf-estimate-amount"],
            },
            {
                "check": "declared_vs_visual_damage",
                "outcome": "consistent",
                "message": "Le frottement côté conducteur correspond à la portière avant gauche endommagée.",
                "evidence_ids": ["ev-form-incident-description", "ev-image-damage-left-side"],
            },
        ],
    )
    backend = ScriptedLLMBackend(
        [
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(id="t1", name="compare_dates", arguments={}),
                    ToolCallRequest(id="t2", name="compare_amounts", arguments={}),
                    ToolCallRequest(id="t3", name="get_svg_analysis", arguments={}),
                    ToolCallRequest(
                        id="t4",
                        name="validate_evidence_references",
                        arguments={"evidence_ids": ["ev-form-incident-date", "ev-pdf-estimate-amount"]},
                    ),
                ]
            ),
            LLMResponse(content=final_json),
        ]
    )

    result = EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert result.evidence_store.consistency.status == "consistent"
    assert result.tool_calls_used == [
        "compare_dates",
        "compare_amounts",
        "get_svg_analysis",
        "validate_evidence_references",
    ]
    # L'outil a bien été renvoyé au LLM au tour 2.
    assert any(m.get("role") == "tool" for m in backend.received_messages[-1])


def test_agent_ambiguous_contradictory_and_irrelevant_scenarios():
    claim = load_synthetic_claim("CLM-SYN-003", CLAIMS, POLICIES)
    store = build_evidence_store(claim)

    # 1. Preuve incertaine -> ne produit pas d'inconsistent
    uncertain_json = _all_relevant_json(
        store,
        overrides={"ev-pdf-estimate-amount": ("uncertain", "Libellé ambigu sur le devis.")},
        findings=[
            {
                "check": "evidence_sufficiency",
                "outcome": "ambiguous",
                "message": "Pertinence incertaine du devis : vérification humaine recommandée.",
                "excluded_evidence_ids": ["ev-pdf-estimate-amount"],
            }
        ],
    )
    res_unc = EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=uncertain_json)])).analyze(claim, store)
    assert res_unc.evidence_store.consistency.status == "ambiguous"
    assert res_unc.evidence_store.fraud.score == 0.0

    # 2. Contradiction fondée sur preuves pertinentes -> inconsistent
    inconsistent_json = _all_relevant_json(
        store,
        findings=[
            {
                "check": "incident_vs_document_date",
                "outcome": "inconsistent",
                "message": "Devis antérieur de 7 jours à l'incident.",
                "evidence_ids": ["ev-form-incident-date", "ev-pdf-estimate-date"],
            }
        ],
    )
    res_inc = EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=inconsistent_json)])).analyze(claim, store)
    assert res_inc.evidence_store.consistency.status == "inconsistent"

    # 3. Preuve non pertinente conservée avec provenance
    not_app_json = _all_relevant_json(
        store,
        incident_category="mechanical_failure",
        overrides={"ev-pdf-estimate-amount": ("not_applicable", "Devis carrosserie non applicable.")},
        findings=[
            {
                "check": "declared_vs_estimate_amount",
                "outcome": "skipped",
                "message": "Preuve exclue de la comparaison.",
                "excluded_evidence_ids": ["ev-pdf-estimate-amount"],
            }
        ],
    )
    res_na = EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=not_app_json)])).analyze(claim, store)
    assert res_na.evidence_store.consistency.status == "consistent"
    assert any(e.evidence_id == "ev-pdf-estimate-amount" for e in res_na.evidence_store.evidences)


# ------------------------------------------- sécurité & rejets de sorties LLM
def test_rejects_hallucinated_evidence_id_and_logs(caplog):
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    bad_json = _all_relevant_json(
        store,
        findings=[
            {
                "check": "incident_vs_document_date",
                "outcome": "inconsistent",
                "message": "Contradiction inventée.",
                "evidence_ids": ["ev-hallucinated-999"],
            }
        ],
    )
    backend = ScriptedLLMBackend([LLMResponse(content=bad_json)])
    with caplog.at_level(logging.WARNING):
        with pytest.raises(AgentOutputValidationError) as exc:
            EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert exc.value.error_code == "citation_invalid"
    assert "ev-hallucinated-999" in caplog.text


@pytest.mark.parametrize("bad_content", ["not valid json {", "[]", '"just a string"'])
def test_rejects_invalid_json(bad_content):
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    backend = ScriptedLLMBackend([LLMResponse(content=bad_content)])
    with pytest.raises(AgentOutputValidationError) as exc:
        EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert exc.value.error_code == "extraction_failed"


@pytest.mark.parametrize(
    "forbidden_field",
    [
        {"fraud_score": 0.9},
        {"coverage_decision": "covered"},
        {"route": "automatic"},
    ],
)
def test_rejects_forbidden_decision_or_fraud_fields(forbidden_field):
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    payload = json.loads(_all_relevant_json(store))
    payload.update(forbidden_field)
    backend = ScriptedLLMBackend([LLMResponse(content=json.dumps(payload))])
    with pytest.raises(AgentOutputValidationError) as exc:
        EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert exc.value.error_code == "extraction_failed"


def test_rejects_uncertain_or_not_applicable_evidence_turned_into_contradiction():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    for status in ("uncertain", "not_applicable"):
        bad = _all_relevant_json(
            store,
            overrides={"ev-pdf-estimate-amount": (status, "Raison.")},
            findings=[
                {
                    "check": "declared_vs_estimate_amount",
                    "outcome": "inconsistent",
                    "message": "Contradiction abusive.",
                    "evidence_ids": ["ev-form-declared-amount", "ev-pdf-estimate-amount"],
                }
            ],
        )
        with pytest.raises(AgentOutputValidationError) as exc:
            EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=bad)])).analyze(claim, store)
        assert exc.value.error_code == "extraction_failed"


def test_rejects_missing_evidence_in_relevance_and_empty_citation_for_inconsistent():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)

    # Preuve oubliée dans relevance_assessments
    partial = json.loads(_all_relevant_json(store))
    partial["relevance_assessments"].pop()
    with pytest.raises(AgentOutputValidationError):
        EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=json.dumps(partial))])).analyze(claim, store)

    # Contradiction sans citation
    no_ref = _all_relevant_json(
        store,
        findings=[
            {
                "check": "incident_vs_document_date",
                "outcome": "inconsistent",
                "message": "Contradiction sans preuve.",
                "evidence_ids": [],
            }
        ],
    )
    with pytest.raises(AgentOutputValidationError):
        EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=no_ref)])).analyze(claim, store)


def test_rejects_unauthorized_tool_from_llm_and_infinite_tool_loop():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)

    bad_tool = ScriptedLLMBackend(
        [LLMResponse(tool_calls=[ToolCallRequest(id="1", name="read_disk", arguments={})])]
    )
    with pytest.raises(AgentToolError):
        EvidenceAnalysisAgent(backend=bad_tool).analyze(claim, store)

    looping = ScriptedLLMBackend(
        [
            LLMResponse(tool_calls=[ToolCallRequest(id="1", name="compare_dates", arguments={})]),
            LLMResponse(tool_calls=[ToolCallRequest(id="2", name="compare_dates", arguments={})]),
        ]
    )
    with pytest.raises(AgentOutputValidationError):
        EvidenceAnalysisAgent(backend=looping, max_tool_rounds=2).analyze(claim, store)


def test_input_immutability_and_mismatched_claim_id():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    snapshot = store.model_dump()

    result = EvidenceAnalysisAgent().analyze(claim, store)
    # Le store d'origine ne doit pas avoir été muté.
    assert store.model_dump() == snapshot
    assert result.evidence_store.evidences[0].attributes["relevance_status"] == "relevant"

    wrong_store = store.model_copy(update={"claim_id": "CLM-OTHER"})
    with pytest.raises(IngestionError) as exc:
        EvidenceAnalysisAgent().analyze(claim, wrong_store)
    assert exc.value.error_code == "invalid_input"


def test_openai_backend_requires_configuration(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    backend = OpenAICompatibleLLMBackend()
    with pytest.raises(LLMProviderError):
        backend.complete([{"role": "user", "content": "hi"}], [])


def test_load_env_file_parses_values_and_handles_missing(tmp_path):
    assert load_env_file(tmp_path / "absent.env") == {}

    env_file = tmp_path / ".env"
    env_file.write_text(
        '# Commentaire\n\nLLM_API_KEY="secret-demo"\nexport LLM_MODEL=\'test-model\'\nLLM_BASE_URL=https://api.example.com/v1\n',
        encoding="utf-8",
    )
    parsed = load_env_file(env_file)
    assert parsed == {
        "LLM_API_KEY": "secret-demo",
        "LLM_MODEL": "test-model",
        "LLM_BASE_URL": "https://api.example.com/v1",
    }


def test_openai_backend_from_env_headers_and_http_error(tmp_path, monkeypatch):
    import io
    import urllib.error
    import urllib.request

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_API_KEY=demo-key-123\nLLM_MODEL=demo-model\nLLM_BASE_URL=https://api.groq.com/openai/v1/\n",
        encoding="utf-8",
    )
    backend = OpenAICompatibleLLMBackend.from_env(env_file)
    assert backend.api_key == "demo-key-123"
    assert backend.model == "demo-model"
    assert backend.base_url == "https://api.groq.com/openai/v1"

    # Priorité aux variables d'environnement déjà définies
    monkeypatch.setenv("LLM_MODEL", "override-model")
    assert OpenAICompatibleLLMBackend.from_env(env_file).model == "override-model"

    captured_headers: dict[str, str] = {}

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"content": "{}", "tool_calls": None}}]}
            ).encode("utf-8")

    def fake_urlopen(req, timeout=30.0):
        captured_headers.update(dict(req.header_items()))
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    resp = backend.complete([{"role": "user", "content": "hi"}], [])
    assert resp.content == "{}"
    assert resp.tool_calls == []
    assert captured_headers.get("User-agent") == "VeriClaim/0.1"

    def fake_http_error(req, timeout=30.0):
        raise urllib.error.HTTPError(
            req.full_url,
            403,
            "Forbidden",
            hdrs={},  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"error": "blocked"}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_http_error)
    with pytest.raises(LLMProviderError) as exc:
        backend.complete([{"role": "user", "content": "hi"}], [])
    assert "403" in exc.value.message
    assert "demo-key-123" not in exc.value.message


def test_validator_strips_markdown_json_fence_and_keeps_strict_checks():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    valid_json = _all_relevant_json(store)
    fenced = f"```json\n{valid_json}\n```"

    res = EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=fenced)])).analyze(
        claim, store
    )
    assert res.evidence_store.consistency.status == "consistent"

    # Un identifiant halluciné à l'intérieur d'un bloc markdown reste rejeté.
    bad_fenced = f"```json\n{_all_relevant_json(store, findings=[{'check': 'incident_vs_document_date', 'outcome': 'inconsistent', 'message': 'x', 'evidence_ids': ['ev-fake']}])}\n```"
    with pytest.raises(AgentOutputValidationError) as exc:
        EvidenceAnalysisAgent(ScriptedLLMBackend([LLMResponse(content=bad_fenced)])).analyze(
            claim, store
        )
    assert exc.value.error_code == "citation_invalid"


def test_validation_retry_recovers_when_enabled(caplog):
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    backend = ScriptedLLMBackend(
        [
            LLMResponse(content='{"bad": "schema"}'),
            LLMResponse(content=_all_relevant_json(store)),
        ]
    )
    with caplog.at_level(logging.WARNING):
        res = EvidenceAnalysisAgent(backend=backend, max_validation_retries=1).analyze(
            claim, store
        )
    assert res.evidence_store.consistency.status == "consistent"
    assert "Sortie EvidenceAnalysisAgent rejetée" in caplog.text


def test_openai_backend_retries_on_http_429_when_enabled(monkeypatch):
    import io
    import time
    import urllib.error
    import urllib.request

    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda s: sleeps.append(s))

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode("utf-8")

    attempts = 0

    def fake_urlopen(req, timeout=30.0):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise urllib.error.HTTPError(
                req.full_url,
                429,
                "Too Many Requests",
                hdrs={},  # type: ignore[arg-type]
                fp=io.BytesIO(b'{"error":{"message":"Please try again in 1.5s."}}'),
            )
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    no_retry = OpenAICompatibleLLMBackend(api_key="k", model="m", max_rate_limit_retries=0)
    with pytest.raises(LLMProviderError) as exc:
        no_retry.complete([{"role": "user", "content": "hi"}], [])
    assert "429" in exc.value.message

    attempts = 0
    with_retry = OpenAICompatibleLLMBackend(api_key="k", model="m", max_rate_limit_retries=1)
    resp = with_retry.complete([{"role": "user", "content": "hi"}], [])
    assert resp.content == "ok"
    assert sleeps == [2.0]
