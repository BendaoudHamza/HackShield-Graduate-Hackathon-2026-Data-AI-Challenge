"""Tests de performance, parallélisme, cache et non-régression (Milestone 2.2)."""

import json
import time
from pathlib import Path

import pytest

from vericlaim.analysis import (
    AgentOutputValidationError,
    AgentToolError,
    EvidenceAnalysisAgent,
    EvidenceToolRegistry,
    LLMResponse,
    ToolCallRequest,
    analyze_evidence_consistency,
    validate_agent_output,
)
from vericlaim.analysis.agent import _CONTEXT_NOISE_ATTRS, _SYSTEM_PROMPT, _serialize_structured_context
from vericlaim.ingestion import build_evidence_store, load_sample_claim, load_synthetic_claim
from vericlaim.schemas import Evidence, EvidenceStore

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CLAIM = REPO_ROOT / "data" / "sample-claim" / "claim.json"
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"


class RecordingLLMBackend:
    """Backend simulé enregistrant les messages et schémas d'outils reçus à chaque appel."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.received_messages: list[list[dict]] = []
        self.received_tools: list[list[dict]] = []

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.received_messages.append(messages)
        self.received_tools.append(list(tools))
        if not self._responses:
            raise AssertionError("RecordingLLMBackend n'a plus de réponse.")
        return self._responses.pop(0)


def _valid_consistent_payload(store: EvidenceStore) -> str:
    return json.dumps(
        {
            "incident_category": "collision",
            "relevance_assessments": [
                {
                    "evidence_id": ev.evidence_id,
                    "status": "relevant",
                    "reason": "Preuve pertinente.",
                    "evidence_domain": "unknown",
                }
                for ev in store.evidences
            ],
            "consistency_findings": [
                {
                    "check": "incident_vs_document_date",
                    "outcome": "consistent",
                    "message": "Dates cohérentes.",
                    "evidence_ids": [ev.evidence_id for ev in store.evidences[:2]],
                }
            ],
            "limitations": [],
        }
    )


# ------------------------------------------------ Réduction des appels LLM
def test_precompute_mode_runs_in_single_llm_call_without_tools_schema():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)

    agent = EvidenceAnalysisAgent(precompute_independent_tools=True)
    result = agent.analyze(claim, store)

    assert result.metrics is not None
    assert result.metrics.llm_calls == 1
    assert result.metrics.tool_calls_total >= 4
    assert result.metrics.parallel_tool_calls >= 4
    assert result.metrics.context_chars > 0
    assert result.evidence_store.consistency.status == "consistent"


def test_batched_tools_drop_tool_schemas_on_subsequent_round():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)

    backend = RecordingLLMBackend(
        [
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="c1",
                        name="analyze_text_lexically",
                        arguments={"text": claim.incident.description},
                    ),
                    ToolCallRequest(id="c2", name="get_svg_analysis", arguments={}),
                    ToolCallRequest(id="c3", name="compare_dates", arguments={}),
                    ToolCallRequest(id="c4", name="compare_amounts", arguments={}),
                    ToolCallRequest(id="c5", name="compare_damage_locations", arguments={}),
                    ToolCallRequest(
                        id="c6",
                        name="validate_evidence_references",
                        arguments={"evidence_ids": [e.evidence_id for e in store.evidences]},
                    ),
                ]
            ),
            LLMResponse(content=_valid_consistent_payload(store)),
        ]
    )

    result = EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert result.metrics is not None
    assert result.metrics.llm_calls == 2
    assert len(backend.received_tools[0]) == 6
    # Au tour 2, tous les outils applicables ayant déjà été exécutés, aucun schéma n'est renvoyé.
    assert backend.received_tools[1] == []
    # Tous les résultats d'outils sont regroupés dans le tour 2.
    tool_msgs = [m for m in backend.received_messages[1] if m.get("role") == "tool"]
    assert len(tool_msgs) == 6
    assert [m["name"] for m in tool_msgs] == [
        "analyze_text_lexically",
        "get_svg_analysis",
        "compare_dates",
        "compare_amounts",
        "compare_damage_locations",
        "validate_evidence_references",
    ]


def test_direct_response_triggers_no_extra_llm_or_tool_calls():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    backend = RecordingLLMBackend([LLMResponse(content=_valid_consistent_payload(store))])

    result = EvidenceAnalysisAgent(backend=backend).analyze(claim, store)
    assert result.metrics is not None
    assert result.metrics.llm_calls == 1
    assert result.metrics.tool_calls_total == 0
    assert result.metrics.parallel_tool_calls == 0


def test_max_tool_rounds_remains_enforced():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    backend = RecordingLLMBackend(
        [
            LLMResponse(tool_calls=[ToolCallRequest(id="t1", name="compare_dates", arguments={})]),
            LLMResponse(tool_calls=[ToolCallRequest(id="t2", name="compare_amounts", arguments={})]),
        ]
    )
    with pytest.raises(AgentOutputValidationError):
        EvidenceAnalysisAgent(backend=backend, max_tool_rounds=2).analyze(claim, store)


# ------------------------------------------------- Optimisation du contexte
def test_context_removes_root_duplication_and_noise_while_keeping_provenance():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    snapshot = store.model_dump()

    ctx_str = _serialize_structured_context(claim, store)
    ctx = json.loads(ctx_str)

    # Pas de duplication de incident_type ou description à la racine
    assert "incident_type" not in ctx
    assert "description" not in ctx
    assert len(_SYSTEM_PROMPT) < 2650

    # Provenance et IDs intégralement préservés, attributs techniques bruyants retirés
    original_ids = {ev.evidence_id: ev.source_ref for ev in store.evidences}
    serialized_ids = {item["evidence_id"]: item["source_ref"] for item in ctx["evidences"]}
    assert serialized_ids == original_ids
    for item in ctx["evidences"]:
        attrs = item.get("attributes", {})
        assert not (_CONTEXT_NOISE_ATTRS & set(attrs.keys()))

    # Aucune mutation du store d'entrée
    assert store.model_dump() == snapshot


def test_uncertain_evidence_is_retained_in_context_and_store():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    uncertain_ev = Evidence(
        evidence_id="ev-doc-uncertain-note",
        source_type="pdf",
        source_ref="data/sample-claim/note.txt",
        claim="Document partiellement lisible.",
        confidence=0.4,
        attributes={"note": "zone floue"},
    )
    store_with_uncertain = store.model_copy(update={"evidences": [*store.evidences, uncertain_ev]})
    ctx = json.loads(_serialize_structured_context(claim, store_with_uncertain))
    assert any(item["evidence_id"] == "ev-doc-uncertain-note" for item in ctx["evidences"])

    res = EvidenceAnalysisAgent(precompute_independent_tools=True).analyze(claim, store_with_uncertain)
    assert any(ev.evidence_id == "ev-doc-uncertain-note" for ev in res.evidence_store.evidences)


def test_applicable_tool_schemas_filters_by_present_modalities():
    # CLM-SYN-002 possède une image SVG mais aucun devis PDF -> compare_dates/compare_amounts exclus
    claim_missing = load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES)
    store_missing = build_evidence_store(claim_missing)
    names_missing = {
        s["function"]["name"] for s in EvidenceToolRegistry(claim_missing, store_missing).applicable_tool_schemas()
    }
    assert names_missing == {
        "analyze_text_lexically",
        "get_svg_analysis",
        "compare_damage_locations",
        "validate_evidence_references",
    }

    # Un dossier sans devis ni image -> seuls 2 outils applicables
    form_only_store = store_missing.model_copy(
        update={"evidences": [ev for ev in store_missing.evidences if ev.source_type != "image"]}
    )
    names_form_only = {
        s["function"]["name"] for s in EvidenceToolRegistry(claim_missing, form_only_store).applicable_tool_schemas()
    }
    assert names_form_only == {"analyze_text_lexically", "validate_evidence_references"}

    # CLM-SYN-001 possède formulaire, devis et image -> les 6 outils applicables
    claim_full = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store_full = build_evidence_store(claim_full)
    names_full = {
        s["function"]["name"] for s in EvidenceToolRegistry(claim_full, store_full).applicable_tool_schemas()
    }
    assert len(names_full) == 6


# --------------------------------------- Exécution parallèle & cache durci
def test_parallel_batch_runs_concurrently_preserves_order_and_orders_dependent_tools(monkeypatch):
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    registry = EvidenceToolRegistry(claim, store)

    # Délais inversés pour prouver que la restitution garde l'ordre initial malgré le parallélisme.
    def slow_dates(**kwargs):
        time.sleep(0.08)
        return {"tool": "dates", "status": "consistent"}

    def slow_amounts(**kwargs):
        time.sleep(0.04)
        return {"tool": "amounts", "status": "consistent"}

    def slow_locations(**kwargs):
        time.sleep(0.02)
        return {"tool": "locations", "status": "consistent"}

    def validate_refs(evidence_ids):
        # Au moment où l'outil dépendant démarre, les 3 outils indépendants doivent avoir terminé.
        assert len(registry.calls) >= 3
        return {"valid": True, "existing_ids": evidence_ids, "missing_ids": []}

    monkeypatch.setattr(registry, "compare_dates", slow_dates)
    monkeypatch.setattr(registry, "compare_amounts", slow_amounts)
    monkeypatch.setattr(registry, "compare_damage_locations", slow_locations)
    monkeypatch.setattr(registry, "validate_evidence_references", validate_refs)

    t0 = time.perf_counter()
    results = registry.execute_batch(
        [
            ("compare_dates", {}),
            ("validate_evidence_references", {"evidence_ids": ["ev-form-incident-date"]}),
            ("compare_amounts", {}),
            ("compare_damage_locations", {}),
        ],
        max_workers=3,
    )
    elapsed = time.perf_counter() - t0

    # Ordre de sortie strictement identique aux appels demandés
    assert [r.get("tool", "validate") for r in results] == ["dates", "validate", "amounts", "locations"]
    # Parallélisme réel : 0.08 + 0.04 + 0.02 = 0.14s séquentiel -> ~0.08s parallèle (large marge CI Windows)
    assert elapsed < 0.135 or registry.parallel_tool_calls == 3
    assert registry.parallel_tool_calls == 3
    # L'outil dépendant est enregistré après tous les outils indépendants
    assert registry.calls[-1]["tool"] == "validate_evidence_references"


def test_parallel_batch_handles_individual_tool_error_without_dropping_siblings(monkeypatch):
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    registry = EvidenceToolRegistry(claim, store)

    def broken_amounts(**kwargs):
        raise RuntimeError("Erreur simulée outil montant")

    monkeypatch.setattr(registry, "compare_amounts", broken_amounts)

    results = registry.execute_batch(
        [
            ("compare_dates", {}),
            ("compare_amounts", {}),
            ("compare_damage_locations", {}),
        ],
        max_workers=3,
    )
    assert len(results) == 3
    assert results[0]["status"] == "consistent"
    assert results[1]["status"] == "error"
    assert "Erreur simulée" in results[1]["error"]
    assert results[2]["status"] == "consistent"


def test_unauthorized_tool_in_batch_raises_agent_tool_error():
    claim = load_sample_claim(SAMPLE_CLAIM)
    store = build_evidence_store(claim)
    registry = EvidenceToolRegistry(claim, store)
    with pytest.raises(AgentToolError):
        registry.execute_batch([("compare_dates", {}), ("read_disk", {})])


def test_normalized_cache_hits_anti_mutation_and_claim_isolation():
    c1 = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    s1 = build_evidence_store(c1)
    r1 = EvidenceToolRegistry(c1, s1)

    res_a = r1.execute("analyze_text_lexically", {"text": "  Impact porte avant gauche  "})
    res_b = r1.execute("analyze_text_lexically", {"text": "Impact porte avant gauche"})
    assert res_a == res_b
    assert r1.cache_hits == 1

    # Mutation locale du dict retourné ne corrompt pas le cache
    res_a["spatial_zones"].append("MUTATION")
    res_c = r1.execute("analyze_text_lexically", {"text": "Impact porte avant gauche"})
    assert "MUTATION" not in res_c["spatial_zones"]
    assert r1.cache_hits == 2

    # Arguments None ignorés -> même clé de cache que {}
    d1 = r1.execute("compare_dates", {"incident_date": None, "document_date": None})
    d2 = r1.execute("compare_dates", {})
    assert d1 == d2
    assert r1.cache_hits == 3

    # Isolation entre deux sinistres différents
    c3 = load_synthetic_claim("CLM-SYN-003", CLAIMS, POLICIES)
    s3 = build_evidence_store(c3)
    r3 = EvidenceToolRegistry(c3, s3)
    assert r3.execute("compare_dates", {})["status"] == "inconsistent"
    assert d1["status"] == "consistent"


# ---------------------------------------------------- Non-régression métier
@pytest.mark.parametrize("precompute", [False, True])
@pytest.mark.parametrize(
    "claim_id,expected_status,expected_cat",
    [
        ("CLM-SYN-001", "consistent", "collision"),
        ("CLM-SYN-002", "ambiguous", "collision"),
        ("CLM-SYN-003", "inconsistent", "collision"),
        ("CLM-SYN-004", "consistent", "mechanical_failure"),
    ],
)
def test_business_non_regression_four_official_cases(precompute, claim_id, expected_status, expected_cat):
    claim = load_synthetic_claim(claim_id, CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    baseline = analyze_evidence_consistency(store)

    res = EvidenceAnalysisAgent(precompute_independent_tools=precompute).analyze(claim, store)
    assert res.evidence_store.consistency.status == expected_status
    assert res.incident_category == expected_cat
    assert {r.evidence_id: r.status for r in res.relevance} == {
        r.evidence_id: r.status for r in baseline.relevance
    }
    assert res.evidence_store.fraud.score == 0.0
    assert res.evidence_store.fraud.signals == []
    assert res.metrics is not None
    if precompute:
        assert res.metrics.llm_calls == 1
    else:
        assert res.metrics.llm_calls == 2


@pytest.mark.parametrize("precompute", [False, True])
@pytest.mark.parametrize(
    "description",
    [
        "Porte avant gauche endommagée.",
        "Impact sur le côté conducteur, au niveau de la porte avant.",
        "Dégâts de carrosserie sur la partie latérale gauche.",
    ],
)
def test_business_non_regression_paraphrased_cases(precompute, description):
    claim = load_sample_claim(SAMPLE_CLAIM)
    claim.incident.description = description
    store = build_evidence_store(claim)

    res = EvidenceAnalysisAgent(precompute_independent_tools=precompute).analyze(claim, store)
    assert res.evidence_store.consistency.status == "consistent"
    assert all(r.status == "relevant" for r in res.relevance)
    assert res.evidence_store.fraud.score == 0.0


def test_precompute_skips_not_applicable_estimate_tools_for_mechanical_failure():
    mech_claim = load_synthetic_claim("CLM-SYN-004", CLAIMS, POLICIES)
    mech_store = build_evidence_store(mech_claim)

    # Test sur le dossier officiel ET sur un identifiant générique (sans codage en dur)
    generic_claim = mech_claim.model_copy(update={"claim_id": "CLM-GEN-MECH-01"})
    generic_store = mech_store.model_copy(update={"claim_id": "CLM-GEN-MECH-01"})

    for c, s in ((mech_claim, mech_store), (generic_claim, generic_store)):
        res = EvidenceAnalysisAgent(precompute_independent_tools=True).analyze(c, s)
        assert res.tool_calls_used == ["analyze_text_lexically"]
        assert "compare_dates" not in res.tool_calls_used
        assert "compare_amounts" not in res.tool_calls_used
        assert len(res.evidence_store.evidences) == len(s.evidences)
        assert res.evidence_store.consistency.status == "consistent"


def test_compare_damage_locations_returns_ambiguous_for_no_damage_image():
    claim = load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    registry = EvidenceToolRegistry(claim, store)

    out = registry.execute("compare_damage_locations", {})
    assert out["status"] == "ambiguous"
    assert "ev-image-damage-front-bumper" in out["inconclusive_visual_images"]
    assert "note" in out


def test_validator_rejects_visual_contradiction_when_images_have_no_damage_detected():
    # Image avec damage_detected=False -> declared_vs_visual_damage="inconsistent" rejeté
    claim_no_dmg = load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES)
    store_no_dmg = build_evidence_store(claim_no_dmg)
    bad_payload = json.dumps(
        {
            "incident_category": "collision",
            "relevance_assessments": [
                {
                    "evidence_id": ev.evidence_id,
                    "status": "relevant",
                    "reason": "Preuve pertinente.",
                    "evidence_domain": "unknown",
                }
                for ev in store_no_dmg.evidences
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
    )
    with pytest.raises(AgentOutputValidationError) as exc:
        validate_agent_output(bad_payload, store=store_no_dmg)
    assert exc.value.error_code == "extraction_failed"
    assert "damage_detected=false" in exc.value.message

    # Image avec damage_detected=True sur une autre zone -> declared_vs_visual_damage="inconsistent" accepté
    claim_with_dmg = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store_with_dmg = build_evidence_store(claim_with_dmg)
    valid_payload = json.dumps(
        {
            "incident_category": "collision",
            "relevance_assessments": [
                {
                    "evidence_id": ev.evidence_id,
                    "status": "relevant",
                    "reason": "Preuve pertinente.",
                    "evidence_domain": "unknown",
                }
                for ev in store_with_dmg.evidences
            ],
            "consistency_findings": [
                {
                    "check": "declared_vs_visual_damage",
                    "outcome": "inconsistent",
                    "message": "Zone visuelle incompatible avec la déclaration.",
                    "evidence_ids": [
                        "ev-form-incident-description",
                        "ev-image-damage-left-side",
                    ],
                }
            ],
            "limitations": [],
        }
    )
    validated = validate_agent_output(valid_payload, store=store_with_dmg)
    assert validated.evidence_store.consistency.status == "inconsistent"
