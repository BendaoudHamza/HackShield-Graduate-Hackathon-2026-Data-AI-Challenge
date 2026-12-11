"""Tests unitaires et de contrats pour ReflectionAgent (propriété Yassir)."""

import json
import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.agents.reflection import ReflectionAgent, ReflectionConfig
from vericlaim.analysis import (
    AgentOutputValidationError,
    EvidenceToolRegistry,
    LLMProviderError,
    LLMResponse,
    ToolCallRequest,
)
from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.ingestion import build_evidence_store, load_synthetic_claim
from vericlaim.orchestration import AgentOrchestrator
from vericlaim.schemas import (
    AgentExecutionContext,
    ConsistencyFinding,
    Evidence,
    EvidenceRelevance,
    GeneratorOutput,
    ReflectionCorrection,
    ReflectionCritique,
    ReflectionInput,
    ReflectionOutput,
)
from vericlaim.validation import EvidenceValidator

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
    assert any(c.category == "unsupported_claim" for c in res.critiques)
    assert any(
        corr.target_type == "consistency_finding"
        and corr.target_key == "declared_vs_visual_damage"
        and corr.field_name == "outcome"
        and corr.original_value == "inconsistent"
        and corr.corrected_value == "ambiguous"
        for corr in res.corrections
    )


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
    assert res.corrections == []
    assert res.rejection_reason is not None
    assert res.metrics is not None and res.metrics.llm_calls == 0
    assert any(c.category == "invalid_citation" for c in res.critiques)


def test_reflection_llm_cannot_invent_ids_or_call_tools():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    bad_tool_backend = ScriptedBackend(
        [LLMResponse(tool_calls=[ToolCallRequest(id="1", name="compare_dates", arguments={})])]
    )
    with pytest.raises(AgentOutputValidationError):
        ReflectionAgent(backend=bad_tool_backend).run(
            ReflectionInput(context=ctx, generator_output=gen_out)
        )

    edited_out = gen_out.model_copy(
        update={"limitations": ["Limitation ajoutée avec citation inventée."]}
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
                                "critique_id": "cr-1",
                                "category": "other",
                                "severity": "warning",
                                "message": "Invention.",
                                "affected_target_type": "limitations",
                                "affected_target_key": None,
                                "why_incorrect": "Test citation inventée.",
                                "evidence_ids": ["ev-fake-404"],
                            }
                        ],
                        "corrections": [
                            {
                                "target_type": "limitations",
                                "operation": "update",
                                "target_key": None,
                                "field_name": None,
                                "original_value": [],
                                "corrected_value": ["Limitation ajoutée avec citation inventée."],
                                "reason": "Ajout limitation.",
                                "critique_ids": ["cr-1"],
                                "supporting_evidence_ids": [],
                            }
                        ],
                        "corrected_output": edited_out.model_dump(exclude={"metrics"}),
                        "rejection_reason": None,
                        "requires_human_review": False,
                    }
                )
            )
        ]
    )
    with pytest.raises(AgentOutputValidationError) as exc_info:
        ReflectionAgent(
            backend=inventing_llm,
            config=ReflectionConfig(strict_mode=True),
        ).run(ReflectionInput(context=ctx, generator_output=gen_out))
    assert exc_info.value.error_code == "citation_invalid"
    assert inventing_llm.calls[0][1] == []


def test_reflection_prevalidation_rejects_structural_defects_with_zero_llm_calls():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    store_snapshot = ctx.evidence_store.model_dump()

    defective_variants = [
        # 1. Doublon d'evidence_id dans relevance_assessments
        gen_out.model_copy(
            update={
                "relevance_assessments": [
                    *gen_out.relevance_assessments,
                    gen_out.relevance_assessments[0].model_copy(deep=True),
                ]
            }
        ),
        # 2. Doublon de check dans consistency_findings
        gen_out.model_copy(
            update={
                "consistency_findings": [
                    *gen_out.consistency_findings,
                    gen_out.consistency_findings[0].model_copy(deep=True),
                ]
            }
        ),
        # 3. Doublon dans evidence_ids d'un finding
        gen_out.model_copy(
            update={
                "consistency_findings": [
                    ConsistencyFinding(
                        check="incident_vs_document_date",
                        outcome="consistent",
                        message="Doublon.",
                        evidence_ids=[
                            "ev-form-incident-date",
                            "ev-form-incident-date",
                        ],
                    )
                ]
            }
        ),
        # 4. Chevauchement entre evidence_ids et excluded_evidence_ids
        gen_out.model_copy(
            update={
                "consistency_findings": [
                    ConsistencyFinding(
                        check="incident_vs_document_date",
                        outcome="consistent",
                        message="Chevauchement.",
                        evidence_ids=["ev-form-incident-date"],
                        excluded_evidence_ids=["ev-form-incident-date"],
                    )
                ]
            }
        ),
    ]

    for bad_gen in defective_variants:
        backend = ScriptedBackend([LLMResponse(content='{"decision": "approved"}')])
        res = ReflectionAgent(backend=backend).run(
            ReflectionInput(context=ctx, generator_output=bad_gen)
        )
        assert res.decision == "rejected"
        assert res.requires_human_review is True
        assert res.corrected_output is None
        assert res.corrections == []
        assert res.rejection_reason is not None
        assert res.metrics is not None and res.metrics.llm_calls == 0
        assert backend.calls == []
    assert ctx.evidence_store.model_dump() == store_snapshot


def test_reflection_postvalidation_enforces_bijective_corrections_and_reordering():
    ctx, gen_out = _baseline_output("CLM-SYN-001")

    # 1. Correction valide + réordonnancement pur des collections (accepté)
    reordered_and_edited = gen_out.model_copy(
        update={
            "relevance_assessments": list(reversed(gen_out.relevance_assessments)),
            "consistency_findings": list(reversed(gen_out.consistency_findings)),
            "limitations": ["Contexte synthétique uniquement."],
        }
    )
    valid_payload = {
        "claim_id": "CLM-SYN-001",
        "decision": "corrected",
        "justification": "Ajout d'une limitation explicite.",
        "critiques": [
            {
                "critique_id": "cr-1",
                "category": "inconsistent_assessment",
                "severity": "info",
                "message": "Limitation méthodologique absente.",
                "affected_target_type": "limitations",
                "affected_target_key": None,
                "why_incorrect": "La limitation doit être mentionnée.",
                "evidence_ids": [],
            }
        ],
        "corrections": [
            {
                "target_type": "limitations",
                "operation": "update",
                "target_key": None,
                "field_name": None,
                "original_value": [],
                "corrected_value": ["Contexte synthétique uniquement."],
                "reason": "Ajout de la limitation.",
                "critique_ids": ["cr-1"],
                "supporting_evidence_ids": [],
            }
        ],
        "corrected_output": reordered_and_edited.model_dump(exclude={"metrics"}),
        "rejection_reason": None,
        "confidence": 0.9,
        "requires_human_review": False,
    }
    res_ok = ReflectionAgent(
        backend=ScriptedBackend([LLMResponse(content=json.dumps(valid_payload))])
    ).run(ReflectionInput(context=ctx, generator_output=gen_out))
    assert res_ok.decision == "corrected"
    assert len(res_ok.corrections) == 1
    assert res_ok.confidence == 0.9

    # 2. Modification silencieuse supplémentaire (incident_category non déclaré dans corrections) -> rejeté
    silent_edit = reordered_and_edited.model_copy(update={"incident_category": "other"})
    silent_payload = {
        **valid_payload,
        "corrected_output": silent_edit.model_dump(exclude={"metrics"}),
    }
    with pytest.raises(AgentOutputValidationError):
        ReflectionAgent(
            backend=ScriptedBackend([LLMResponse(content=json.dumps(silent_payload))])
        ).run(ReflectionInput(context=ctx, generator_output=gen_out))

    # 3. Correction fantôme (déclarée mais non appliquée dans corrected_output) -> rejeté
    ghost_payload = {
        **valid_payload,
        "corrected_output": gen_out.model_dump(exclude={"metrics"}),
    }
    with pytest.raises(AgentOutputValidationError):
        ReflectionAgent(
            backend=ScriptedBackend([LLMResponse(content=json.dumps(ghost_payload))])
        ).run(ReflectionInput(context=ctx, generator_output=gen_out))

    # 4. Doublon introduit dans evidence_ids d'un finding corrigé -> rejeté (jamais masqué)
    dup_findings = [f.model_copy(deep=True) for f in reordered_and_edited.consistency_findings]
    target_f = next(f for f in dup_findings if f.evidence_ids)
    target_f.evidence_ids = [*target_f.evidence_ids, target_f.evidence_ids[0]]
    dup_payload = {
        **valid_payload,
        "corrected_output": reordered_and_edited.model_copy(
            update={"consistency_findings": dup_findings}
        ).model_dump(exclude={"metrics"}),
    }
    with pytest.raises(AgentOutputValidationError):
        ReflectionAgent(
            backend=ScriptedBackend([LLMResponse(content=json.dumps(dup_payload))])
        ).run(ReflectionInput(context=ctx, generator_output=gen_out))


def test_reflection_clm_syn_004_mechanical_failure_skips_bodywork_and_visual_check():
    ctx, gen_out = _baseline_output("CLM-SYN-004")
    store_snapshot = ctx.evidence_store.model_dump()
    flawed = gen_out.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart de montant.",
                    evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"],
                ),
                ConsistencyFinding(
                    check="declared_vs_visual_damage",
                    outcome="ambiguous",
                    message="Aucune photo fournie.",
                    evidence_ids=[],
                ),
            ]
        }
    )

    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["declared_vs_estimate_amount"].outcome == "skipped"
    assert "ev-pdf-estimate-amount" in by_check["declared_vs_estimate_amount"].excluded_evidence_ids
    assert by_check["declared_vs_visual_damage"].outcome == "skipped"
    assert res.requires_human_review is False
    assert ctx.evidence_store.model_dump() == store_snapshot


def test_reflection_propagates_llm_provider_error():
    ctx, gen_out = _baseline_output("CLM-SYN-001")

    class FailingBackend:
        def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
            raise LLMProviderError("extraction_failed", "HTTP 503 fournisseur indisponible")

    with pytest.raises(LLMProviderError):
        ReflectionAgent(backend=FailingBackend()).run(
            ReflectionInput(context=ctx, generator_output=gen_out)
        )


def test_reflection_legacy_category_normalization_and_aliases():
    c1 = ReflectionCritique(category="unsupported_conclusion", severity="warning", message="A")  # type: ignore[arg-type]
    c2 = ReflectionCritique(category="invalid_evidence_reference", severity="error", message="B")  # type: ignore[arg-type]
    c3 = ReflectionCritique(category="other", severity="info", message="C")  # type: ignore[arg-type]
    assert c1.category == "unsupported_claim"
    assert c2.category == "invalid_citation"
    assert c3.category == "inconsistent_assessment"

    out = ReflectionOutput(
        claim_id="CLM-SYN-001",
        decision="approved",
        justification="Conforme.",
        critiques=[c3],
    )
    assert out.status == "approved"
    assert out.findings == [c3]
    assert out.review_summary == "Conforme."
    assert out.confidence is None

    # Vérification qu'un réordonnancement pur de limitations est refusé dans ReflectionCorrection
    with pytest.raises(ValidationError):
        ReflectionCorrection(
            target_type="limitations",
            operation="update",
            original_value=["A", "B"],
            corrected_value=["B", "A"],
            reason="Réordonnancement pur.",
            critique_ids=["cr-1"],
        )


def test_reflection_has_no_dependency_on_generator_or_tool_registry():
    import vericlaim.agents.reflection.agent as ref_mod

    source = Path(ref_mod.__file__).read_text(encoding="utf-8")
    assert "agents.generator" not in source
    assert "EvidenceToolRegistry" not in source


# ------------------------------------ Phase 3 Review Fixes : tests ciblés


def _with_extra_evidences(
    ctx: AgentExecutionContext,
    gen_out: GeneratorOutput,
    extras: list[tuple[Evidence, EvidenceRelevance]],
    *,
    relevance_overrides: dict[str, str] | None = None,
) -> tuple[AgentExecutionContext, GeneratorOutput]:
    new_store = ctx.evidence_store.model_copy(
        update={"evidences": [*ctx.evidence_store.evidences, *(ev for ev, _ in extras)]}
    )
    new_rels = [
        (
            r.model_copy(update={"status": relevance_overrides[r.evidence_id]})
            if relevance_overrides and r.evidence_id in relevance_overrides
            else r.model_copy(deep=True)
        )
        for r in gen_out.relevance_assessments
    ]
    new_rels.extend(rel for _, rel in extras)
    new_ctx = ctx.model_copy(update={"evidence_store": new_store})
    new_gen = gen_out.model_copy(update={"relevance_assessments": new_rels})
    return new_ctx, new_gen


def test_reflection_mixed_not_applicable_and_uncertain_downgrades_to_ambiguous():
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    extra_not_app = (
        Evidence(
            evidence_id="ev-pdf-not-app-bodywork",
            source_type="pdf",
            source_ref="unrelated.txt",
            claim="Montant hors sujet : 500 EUR",
            confidence=0.9,
            attributes={"amount_eur": 500.0},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-not-app-bodywork",
            status="not_applicable",
            reason="Document sans rapport avec le sinistre.",
            evidence_domain="bodywork_repair",
        ),
    )
    extra_uncertain = (
        Evidence(
            evidence_id="ev-pdf-uncertain-doc",
            source_type="pdf",
            source_ref="uncertain.txt",
            claim="Montant ambigu : 2200 EUR",
            confidence=0.5,
            attributes={"amount_eur": 2200.0},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-uncertain-doc",
            status="uncertain",
            reason="Pertinence incertaine.",
            evidence_domain="unknown",
        ),
    )
    ctx2, gen2 = _with_extra_evidences(ctx, gen_out, [extra_not_app, extra_uncertain])
    flawed = gen2.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart de montant.",
                    evidence_ids=["ev-pdf-not-app-bodywork", "ev-pdf-uncertain-doc"],
                )
            ]
        }
    )

    res = ReflectionAgent().run(ReflectionInput(context=ctx2, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    f0 = res.corrected_output.consistency_findings[0]
    assert f0.outcome == "ambiguous"
    assert f0.evidence_ids == ["ev-pdf-uncertain-doc"]
    assert f0.excluded_evidence_ids == ["ev-pdf-not-app-bodywork"]
    assert res.requires_human_review is True


def test_reflection_not_applicable_plus_relevant_preserves_or_skips_by_support():
    # A. 1 relevant + 1 not_applicable -> plus de paire applicable -> skipped
    ctx4, gen4 = _baseline_output("CLM-SYN-004")
    flawed_a = gen4.model_copy(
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
    res_a = ReflectionAgent().run(ReflectionInput(context=ctx4, generator_output=flawed_a))
    assert res_a.decision == "corrected"
    assert res_a.corrected_output is not None
    fa = res_a.corrected_output.consistency_findings[0]
    assert fa.outcome == "skipped"
    assert fa.evidence_ids == []
    assert fa.excluded_evidence_ids == ["ev-pdf-estimate-amount"]

    # B. 2 relevant contradictoires (1850 vs 9800 sur CLM-SYN-003) + 1 not_applicable -> inconsistent conservé
    ctx3, gen3 = _baseline_output("CLM-SYN-003")
    extra_not_app = (
        Evidence(
            evidence_id="ev-pdf-unrelated-note",
            source_type="pdf",
            source_ref="unrelated.txt",
            claim="Document hors sujet.",
            confidence=0.8,
            attributes={"amount_eur": 300.0},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-unrelated-note",
            status="not_applicable",
            reason="Hors sujet.",
            evidence_domain="unknown",
        ),
    )
    ctx3b, gen3b = _with_extra_evidences(ctx3, gen3, [extra_not_app])
    flawed_b = gen3b.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart majeur de montant.",
                    evidence_ids=[
                        "ev-form-declared-amount",
                        "ev-pdf-estimate-amount",
                        "ev-pdf-unrelated-note",
                    ],
                )
            ]
        }
    )
    res_b = ReflectionAgent().run(ReflectionInput(context=ctx3b, generator_output=flawed_b))
    assert res_b.decision == "corrected"
    assert res_b.corrected_output is not None
    fb = res_b.corrected_output.consistency_findings[0]
    assert fb.outcome == "inconsistent"
    assert fb.evidence_ids == ["ev-form-declared-amount", "ev-pdf-estimate-amount"]
    assert fb.excluded_evidence_ids == ["ev-pdf-unrelated-note"]

    # C. 2 relevant cohérents (1850 vs 1850 sur CLM-SYN-001) + 1 not_applicable -> pas de faux inconsistent
    ctx1, gen1 = _baseline_output("CLM-SYN-001")
    ctx1b, gen1b = _with_extra_evidences(ctx1, gen1, [extra_not_app])
    flawed_c = gen1b.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart supposé.",
                    evidence_ids=[
                        "ev-form-declared-amount",
                        "ev-pdf-estimate-amount",
                        "ev-pdf-unrelated-note",
                    ],
                )
            ]
        }
    )
    res_c = ReflectionAgent().run(ReflectionInput(context=ctx1b, generator_output=flawed_c))
    assert res_c.decision == "corrected"
    assert res_c.corrected_output is not None
    fc = res_c.corrected_output.consistency_findings[0]
    assert fc.outcome == "consistent"
    assert fc.evidence_ids == ["ev-form-declared-amount", "ev-pdf-estimate-amount"]
    assert fc.excluded_evidence_ids == ["ev-pdf-unrelated-note"]


def test_reflection_only_not_applicable_skips_finding():
    ctx, gen_out = _baseline_output("CLM-SYN-004")
    flawed = gen_out.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Contradiction non fondée.",
                    evidence_ids=["ev-pdf-estimate-amount", "ev-pdf-estimate-date"],
                )
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    f0 = res.corrected_output.consistency_findings[0]
    assert f0.outcome == "skipped"
    assert f0.evidence_ids == []
    assert f0.excluded_evidence_ids == ["ev-pdf-estimate-amount", "ev-pdf-estimate-date"]


def test_reflection_only_uncertain_downgrades_to_ambiguous():
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    ctx2, gen2 = _with_extra_evidences(
        ctx,
        gen_out,
        [],
        relevance_overrides={"ev-pdf-estimate-amount": "uncertain"},
    )
    flawed = gen2.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Preuve incertaine.",
                    evidence_ids=["ev-pdf-estimate-amount"],
                )
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx2, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    f0 = res.corrected_output.consistency_findings[0]
    assert f0.outcome == "ambiguous"
    assert f0.evidence_ids == ["ev-pdf-estimate-amount"]
    assert f0.excluded_evidence_ids == []


def test_reflection_multiple_relevant_with_one_uncertain_never_stays_inconsistent():
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    extra_uncertain = (
        Evidence(
            evidence_id="ev-pdf-uncertain-supplement",
            source_type="pdf",
            source_ref="supplement.txt",
            claim="Complément de pertinence incertaine.",
            confidence=0.5,
            attributes={"amount_eur": 4500.0},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-uncertain-supplement",
            status="uncertain",
            reason="Origine du document incertaine.",
            evidence_domain="unknown",
        ),
    )
    ctx2, gen2 = _with_extra_evidences(ctx, gen_out, [extra_uncertain])
    flawed = gen2.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Contradiction incluant une preuve incertaine.",
                    evidence_ids=[
                        "ev-form-declared-amount",
                        "ev-pdf-estimate-amount",
                        "ev-pdf-uncertain-supplement",
                    ],
                )
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx2, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    f0 = res.corrected_output.consistency_findings[0]
    assert f0.outcome == "ambiguous"
    assert "ev-pdf-uncertain-supplement" in f0.evidence_ids
    assert f0.excluded_evidence_ids == []


@pytest.mark.parametrize(
    "image_status,expected_decision,expected_outcome,expected_hr",
    [
        ("not_applicable", "corrected", "skipped", False),
        ("uncertain", "approved", "ambiguous", True),
        ("relevant", "approved", "ambiguous", True),
    ],
)
def test_reflection_mechanical_failure_image_availability_by_relevance(
    image_status, expected_decision, expected_outcome, expected_hr
):
    ctx, gen_out = _baseline_output("CLM-SYN-004")
    img_ev = Evidence(
        evidence_id="ev-image-mechanical-photo",
        source_type="image",
        source_ref="photo-engine.svg",
        claim="Photo sans dommage apparent.",
        confidence=0.7,
        attributes={"zone": "moteur", "damage_detected": False},
    )
    img_rel = EvidenceRelevance(
        evidence_id="ev-image-mechanical-photo",
        status=image_status,
        reason=f"Statut testé : {image_status}.",
        evidence_domain="bodywork_visual",
    )
    ctx2, gen2 = _with_extra_evidences(ctx, gen_out, [(img_ev, img_rel)])
    base_findings = [
        f for f in gen2.consistency_findings if f.check != "declared_vs_visual_damage"
    ]
    base_findings.append(
        ConsistencyFinding(
            check="declared_vs_visual_damage",
            outcome="ambiguous",
            message="Aucun dommage visible sur l'image.",
            evidence_ids=[
                "ev-form-incident-description",
                "ev-image-mechanical-photo",
            ],
        )
    )
    candidate = gen2.model_copy(update={"consistency_findings": base_findings})

    res = ReflectionAgent().run(ReflectionInput(context=ctx2, generator_output=candidate))
    assert res.decision == expected_decision
    assert res.requires_human_review is expected_hr
    if expected_decision == "corrected":
        assert res.corrected_output is not None
        by_check = {f.check: f for f in res.corrected_output.consistency_findings}
        f_vis = by_check["declared_vs_visual_damage"]
        assert f_vis.outcome == expected_outcome
        assert f_vis.evidence_ids == []
        assert "ev-image-mechanical-photo" in f_vis.excluded_evidence_ids
    else:
        assert res.corrected_output is None
        assert not any(c.category == "irrelevant_evidence" for c in res.critiques)


@pytest.mark.parametrize(
    "tool_name,bad_eids",
    [
        ("compare_dates", ["ev-form-incident-date", "ev-unknown-999"]),
        ("compare_dates", ["ev-form-incident-date", "ev-form-incident-date"]),
        ("compare_dates", ["ev-form-incident-date", "ev-pdf-estimate-date", "ev-pdf-estimate-date"]),
        ("compare_dates", ["ev-form-incident-date"]),
        ("compare_dates", ["ev-form-incident-date", "ev-form-declared-amount"]),
        ("compare_dates", ["ev-form-incident-date", "ev-pdf-estimate-amount"]),
        ("compare_amounts", ["ev-form-declared-amount", "ev-unknown-999"]),
        ("compare_amounts", ["ev-form-declared-amount", "ev-form-declared-amount"]),
        ("compare_amounts", ["ev-form-declared-amount", "ev-pdf-estimate-amount", "ev-pdf-estimate-amount"]),
        ("compare_amounts", ["ev-form-declared-amount"]),
        ("compare_amounts", ["ev-form-declared-amount", "ev-form-incident-date"]),
        ("compare_amounts", ["ev-form-declared-amount", "ev-pdf-estimate-date"]),
    ],
)
def test_reflection_skips_malformed_pairwise_tool_results(tool_name, bad_eids, caplog):
    # Préserver des constats baseline valides (non vides) tout en vérifiant le diagnostic observable
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    ctx_bad = ctx.model_copy(
        update={
            "tool_results": {
                tool_name: {
                    "status": "inconsistent",
                    "evidence_ids": bad_eids,
                }
            }
        }
    )

    with caplog.at_level(logging.WARNING):
        res = ReflectionAgent().run(ReflectionInput(context=ctx_bad, generator_output=gen_out))

    assert res.decision == "corrected"
    assert res.corrected_output is not None
    # Aucune fausse contradiction créée ; seul un diagnostic observable dans limitations est ajouté
    assert not any(f.outcome == "inconsistent" for f in res.corrected_output.consistency_findings)
    assert any(tool_name in lim for lim in res.corrected_output.limitations)
    assert tool_name in caplog.text


@pytest.mark.parametrize("non_relevant_status", ["not_applicable", "uncertain"])
def test_reflection_skips_pairwise_tool_results_when_evidence_not_relevant(non_relevant_status):
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    ctx2, gen2 = _with_extra_evidences(
        ctx,
        gen_out,
        [],
        relevance_overrides={
            "ev-pdf-estimate-date": non_relevant_status,
            "ev-pdf-estimate-amount": non_relevant_status,
        },
    )
    ctx2 = ctx2.model_copy(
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
    # Constats valides sans contradiction sur les preuves exclues/incertaines
    baseline_non_contradictory = gen2.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="evidence_sufficiency",
                    outcome="ambiguous" if non_relevant_status == "uncertain" else "skipped",
                    message="Statut de suffisance adapté.",
                    evidence_ids=(
                        ["ev-pdf-estimate-date", "ev-pdf-estimate-amount"]
                        if non_relevant_status == "uncertain"
                        else []
                    ),
                    excluded_evidence_ids=(
                        ["ev-pdf-estimate-date", "ev-pdf-estimate-amount"]
                        if non_relevant_status == "not_applicable"
                        else []
                    ),
                )
            ]
        }
    )

    res = ReflectionAgent().run(
        ReflectionInput(context=ctx2, generator_output=baseline_non_contradictory)
    )
    assert res.decision == "approved"
    assert res.corrected_output is None
    assert res.requires_human_review is (non_relevant_status == "uncertain")


def test_compare_damage_locations_emits_exact_compared_evidence_ids():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    base_store = build_evidence_store(claim)

    # Scénario A : conflit visuel avec la déclaration et le devis, + 1 image sans dommage (exclue du conflit)
    rear_img = Evidence(
        evidence_id="ev-image-rear-conflict",
        source_type="image",
        source_ref="rear.svg",
        claim="Impact pare-chocs arrière.",
        confidence=0.9,
        attributes={"zone": "pare-chocs arriere", "damage_detected": True},
    )
    clear_img = Evidence(
        evidence_id="ev-image-no-damage-clear",
        source_type="image",
        source_ref="clear.svg",
        claim="Aucun dommage visible.",
        confidence=0.8,
        attributes={"zone": "aile avant gauche", "damage_detected": False},
    )
    # Remplacer l'image de CLM-SYN-001 (gauche) par une image arrière en conflit + image sans dommage
    evs_a = [ev for ev in base_store.evidences if ev.source_type != "image"] + [rear_img, clear_img]
    store_a = base_store.model_copy(update={"evidences": evs_a})
    out_a = EvidenceToolRegistry(claim, store_a).execute("compare_damage_locations", {})
    assert out_a["status"] == "inconsistent"
    assert out_a["visual_conflicts"] is True
    assert out_a["description_vs_document_evidence_ids"] == [
        "ev-form-incident-description",
        "ev-pdf-estimate-zone",
    ]
    assert out_a["visual_conflict_evidence_ids"] == [
        "ev-form-incident-description",
        "ev-pdf-estimate-zone",
        "ev-image-rear-conflict",
    ]
    assert "ev-image-no-damage-clear" not in out_a["visual_conflict_evidence_ids"]

    # Scénario B : déclaration sans zone spatiale -> seul le devis est en conflit avec l'image arrière
    evs_b = [
        (
            ev.model_copy(update={"attributes": {**ev.attributes, "description": "Collision sur parking."}})
            if ev.evidence_id == "ev-form-incident-description"
            else ev
        )
        for ev in evs_a
    ]
    store_b = base_store.model_copy(update={"evidences": evs_b})
    out_b = EvidenceToolRegistry(claim, store_b).execute("compare_damage_locations", {})
    assert out_b["visual_conflicts"] is True
    assert out_b["visual_conflict_evidence_ids"] == [
        "ev-pdf-estimate-zone",
        "ev-image-rear-conflict",
    ]

    # Scénario C : surcharge texte brute (declared_text) -> ne fabrique pas d'ID form pour la surcharge
    out_c = EvidenceToolRegistry(claim, store_a).execute(
        "compare_damage_locations",
        {"declared_text": "choc avant", "documented_zone": "pare-chocs arriere"},
    )
    assert out_c["description_vs_document_conflict"] is True
    assert out_c["description_vs_document_evidence_ids"] == []
    assert out_c["visual_conflict_evidence_ids"] == []


def test_reflection_reintegrates_compare_damage_locations_using_exact_ids_only():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    # Ajout de secondes preuves form/pdf/image afin de prouver qu'on ne sélectionne pas arbitrairement via next()
    second_form = (
        Evidence(
            evidence_id="ev-form-desc-second",
            source_type="form",
            source_ref="claim.json#desc2",
            claim="Choc sur le pare-chocs avant.",
            confidence=1.0,
            attributes={"description": "Choc sur le pare-chocs avant."},
        ),
        EvidenceRelevance(
            evidence_id="ev-form-desc-second",
            status="relevant",
            reason="Pertinent.",
            evidence_domain="claim_declaration",
        ),
    )
    second_pdf = (
        Evidence(
            evidence_id="ev-pdf-zone-second",
            source_type="pdf",
            source_ref="estimate2.txt",
            claim="Zone devis : pare-chocs arriere.",
            confidence=0.95,
            attributes={"damaged_zone": "pare-chocs arriere"},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-zone-second",
            status="relevant",
            reason="Pertinent.",
            evidence_domain="bodywork_repair",
        ),
    )
    second_img = (
        Evidence(
            evidence_id="ev-image-damage-second",
            source_type="image",
            source_ref="rear.svg",
            claim="Dommage arrière détecté.",
            confidence=0.9,
            attributes={"zone": "pare-chocs arriere", "damage_detected": True},
        ),
        EvidenceRelevance(
            evidence_id="ev-image-damage-second",
            status="relevant",
            reason="Pertinent.",
            evidence_domain="bodywork_visual",
        ),
    )
    ctx2, gen2 = _with_extra_evidences(ctx, gen_out, [second_form, second_pdf, second_img])
    ctx2 = ctx2.model_copy(
        update={
            "tool_results": {
                "compare_damage_locations": {
                    "status": "inconsistent",
                    "description_vs_document_conflict": True,
                    "visual_conflicts": True,
                    "description_vs_document_evidence_ids": [
                        "ev-form-desc-second",
                        "ev-pdf-zone-second",
                    ],
                    "visual_conflict_evidence_ids": [
                        "ev-form-desc-second",
                        "ev-image-damage-second",
                    ],
                }
            }
        }
    )
    blind_gen = gen2.model_copy(update={"consistency_findings": []})

    res = ReflectionAgent().run(ReflectionInput(context=ctx2, generator_output=blind_gen))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["incident_vs_estimate_damage"].outcome == "inconsistent"
    assert by_check["incident_vs_estimate_damage"].evidence_ids == [
        "ev-form-desc-second",
        "ev-pdf-zone-second",
    ]
    assert by_check["declared_vs_visual_damage"].outcome == "inconsistent"
    assert by_check["declared_vs_visual_damage"].evidence_ids == [
        "ev-form-desc-second",
        "ev-image-damage-second",
    ]


@pytest.mark.parametrize(
    "bad_loc_result",
    [
        # IDs absents -> ne doit jamais deviner via next()
        {
            "status": "inconsistent",
            "description_vs_document_conflict": True,
            "visual_conflicts": True,
        },
        # ID inconnu dans les listes
        {
            "status": "inconsistent",
            "description_vs_document_conflict": True,
            "visual_conflicts": True,
            "description_vs_document_evidence_ids": ["ev-form-incident-description", "ev-fake-404"],
            "visual_conflict_evidence_ids": ["ev-form-incident-description", "ev-fake-404"],
        },
        # Doublons
        {
            "status": "inconsistent",
            "description_vs_document_conflict": True,
            "visual_conflicts": True,
            "description_vs_document_evidence_ids": [
                "ev-form-incident-description",
                "ev-form-incident-description",
            ],
            "visual_conflict_evidence_ids": [
                "ev-form-incident-description",
                "ev-image-damage-left-side",
                "ev-image-damage-left-side",
            ],
        },
        # Un seul ID
        {
            "status": "inconsistent",
            "description_vs_document_conflict": True,
            "visual_conflicts": True,
            "description_vs_document_evidence_ids": ["ev-form-incident-description"],
            "visual_conflict_evidence_ids": ["ev-image-damage-left-side"],
        },
    ],
)
def test_reflection_skips_missing_or_malformed_compare_damage_locations_ids(bad_loc_result, caplog):
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    ctx_bad = ctx.model_copy(
        update={"tool_results": {"compare_damage_locations": bad_loc_result}}
    )

    with caplog.at_level(logging.WARNING):
        res = ReflectionAgent().run(ReflectionInput(context=ctx_bad, generator_output=gen_out))

    assert res.decision == "corrected"
    assert res.corrected_output is not None
    assert not any(f.outcome == "inconsistent" for f in res.corrected_output.consistency_findings)
    assert any("compare_damage_locations" in lim for lim in res.corrected_output.limitations)
    assert "compare_damage_locations" in caplog.text


def test_reflection_skips_compare_damage_locations_visual_conflict_with_no_damage_image(caplog):
    ctx, gen_out = _baseline_output("CLM-SYN-002")
    ctx_bad = ctx.model_copy(
        update={
            "tool_results": {
                "compare_damage_locations": {
                    "status": "inconsistent",
                    "description_vs_document_conflict": False,
                    "visual_conflicts": True,
                    "visual_conflict_evidence_ids": [
                        "ev-form-incident-description",
                        "ev-image-damage-front-bumper",  # damage_detected=False
                    ],
                }
            }
        }
    )

    with caplog.at_level(logging.WARNING):
        res = ReflectionAgent().run(ReflectionInput(context=ctx_bad, generator_output=gen_out))

    assert res.decision == "corrected"
    assert res.corrected_output is not None
    assert not any(f.outcome == "inconsistent" for f in res.corrected_output.consistency_findings)
    assert any("compare_damage_locations" in lim for lim in res.corrected_output.limitations)
    assert "ev-image-damage-front-bumper" in caplog.text


# ------------------------------------ Phase 3 Final Targeted Remediation (16 tests requis)


def test_f01_two_relevant_form_evidences_cannot_establish_amount_contradiction():
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    flawed = gen_out.model_copy(
        update={
            "consistency_findings": [
                *(f for f in gen_out.consistency_findings if f.check != "declared_vs_estimate_amount"),
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Fausse contradiction entre deux preuves form.",
                    evidence_ids=["ev-form-declared-amount", "ev-form-incident-date"],
                ),
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["declared_vs_estimate_amount"].outcome == "skipped"
    assert by_check["declared_vs_estimate_amount"].evidence_ids == []


def test_f01_equal_declared_and_estimate_amounts_cannot_remain_inconsistent():
    ctx, gen_out = _baseline_output("CLM-SYN-001")  # 1850 EUR == 1850 EUR
    flawed = gen_out.model_copy(
        update={
            "consistency_findings": [
                *(f for f in gen_out.consistency_findings if f.check != "declared_vs_estimate_amount"),
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart imaginaire alors que les montants sont égaux.",
                    evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"],
                ),
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["declared_vs_estimate_amount"].outcome == "consistent"
    assert by_check["declared_vs_estimate_amount"].evidence_ids == [
        "ev-form-declared-amount",
        "ev-pdf-estimate-amount",
    ]


def test_f05_vague_incident_description_produces_ambiguous_and_invalid_date_isolated():
    # A. Description vague sans zone spatiale extractible -> ambiguous (pas consistent)
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    base_store = build_evidence_store(claim)
    vague_evs = [
        (
            ev.model_copy(
                update={"attributes": {**ev.attributes, "description": "Accrochage sur parking."}}
            )
            if ev.evidence_id == "ev-form-incident-description"
            else ev
        )
        for ev in base_store.evidences
        if ev.source_type != "image"
    ]
    vague_store = base_store.model_copy(update={"evidences": vague_evs})
    loc_out = EvidenceToolRegistry(claim, vague_store).execute("compare_damage_locations", {})
    assert loc_out["status"] == "ambiguous"

    baseline = analyze_evidence_consistency(vague_store)
    ctx = AgentExecutionContext(
        claim_id=claim.claim_id,
        claim=claim,
        evidence_store=vague_store,
        tool_results={},
        tool_calls_used=[],
    )
    flawed = GeneratorOutput(
        claim_id=claim.claim_id,
        incident_category="collision",
        relevance_assessments=list(baseline.relevance),
        consistency_findings=[
            *(f for f in baseline.findings if f.check != "incident_vs_estimate_damage"),
            ConsistencyFinding(
                check="incident_vs_estimate_damage",
                outcome="inconsistent",
                message="Contradiction supposée malgré description vague.",
                evidence_ids=["ev-form-incident-description", "ev-pdf-estimate-zone"],
            ),
        ],
        limitations=[],
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=flawed))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["incident_vs_estimate_damage"].outcome == "ambiguous"
    assert res.requires_human_review is True

    # B. Une date PDF invalide n'empêche pas d'évaluer une seconde date PDF valide contradictoire
    ctx3, gen3 = _baseline_output("CLM-SYN-003")
    bad_date_pdf = (
        Evidence(
            evidence_id="ev-pdf-bad-date",
            source_type="pdf",
            source_ref="bad-estimate.txt",
            claim="Date illisible.",
            confidence=0.6,
            attributes={"estimate_date": "not-a-date"},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-bad-date",
            status="relevant",
            reason="Pertinent.",
            evidence_domain="bodywork_repair",
        ),
    )
    ctx3b, gen3b = _with_extra_evidences(ctx3, gen3, [bad_date_pdf])
    date_out = EvidenceToolRegistry(ctx3b.claim, ctx3b.evidence_store).execute("compare_dates", {})
    assert date_out["status"] == "inconsistent"
    assert date_out["evidence_ids"] == ["ev-form-incident-date", "ev-pdf-estimate-date"]
    assert "invalid_date_candidates" in date_out


def test_f02_uncertain_image_in_mechanical_failure_triggers_human_review_e2e():
    from vericlaim.agents.generator import GeneratorAgent

    claim = load_synthetic_claim("CLM-SYN-004", CLAIMS, POLICIES)
    base_store = build_evidence_store(claim)
    uncertain_img = Evidence(
        evidence_id="ev-image-engine-uncertain",
        source_type="image",
        source_ref="unknown-part.svg",
        claim="Photo floue d'un composant non identifié.",
        confidence=0.45,
        attributes={"zone": "inconnu", "damage_detected": False},
    )
    store = base_store.model_copy(update={"evidences": [*base_store.evidences, uncertain_img]})

    # Le générateur classe l'image comme 'uncertain' et émet un constat visuel 'ambiguous'
    gen_payload = {
        "claim_id": claim.claim_id,
        "incident_category": "mechanical_failure",
        "relevance_assessments": [
            {
                "evidence_id": ev.evidence_id,
                "status": (
                    "uncertain"
                    if ev.evidence_id == "ev-image-engine-uncertain"
                    else ("not_applicable" if ev.source_type == "pdf" else "relevant")
                ),
                "reason": "Pertinence évaluée.",
                "evidence_domain": "unknown",
            }
            for ev in store.evidences
        ],
        "consistency_findings": [
            {
                "check": "declared_vs_visual_damage",
                "outcome": "ambiguous",
                "message": "Pertinence et contenu de l'image incertains.",
                "evidence_ids": ["ev-image-engine-uncertain"],
                "excluded_evidence_ids": [],
            },
            {
                "check": "evidence_sufficiency",
                "outcome": "ambiguous",
                "message": "Preuve visuelle incertaine : revue humaine requise.",
                "evidence_ids": ["ev-image-engine-uncertain"],
                "excluded_evidence_ids": [],
            },
        ],
        "limitations": [],
    }
    orch = AgentOrchestrator(
        generator=GeneratorAgent(backend=ScriptedBackend([LLMResponse(content=json.dumps(gen_payload))])),
        reflection=ReflectionAgent(),
    )
    final = orch.run(claim, store)
    assert final.validation_passed is True
    assert final.requires_human_review is True
    assert final.analysis.evidence_store.consistency.status == "ambiguous"
    assert not any(c.category == "irrelevant_evidence" for c in final.reflection_output.critiques)


def test_f02_collision_uncertain_image_preserves_uncertainty_and_not_app_cleans_form():
    # A. Image uncertain sur collision -> ambiguous + human review
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    ctx_unc, gen_unc = _with_extra_evidences(
        ctx,
        gen_out,
        [],
        relevance_overrides={"ev-image-damage-left-side": "uncertain"},
    )
    flawed_unc = gen_unc.model_copy(
        update={
            "consistency_findings": [
                *(f for f in gen_unc.consistency_findings if f.check != "declared_vs_visual_damage"),
                ConsistencyFinding(
                    check="declared_vs_visual_damage",
                    outcome="inconsistent",
                    message="Contradiction sur image incertaine.",
                    evidence_ids=["ev-form-incident-description", "ev-image-damage-left-side"],
                ),
            ]
        }
    )
    res_unc = ReflectionAgent().run(ReflectionInput(context=ctx_unc, generator_output=flawed_unc))
    assert res_unc.decision == "corrected"
    assert res_unc.corrected_output is not None
    by_check_unc = {f.check: f for f in res_unc.corrected_output.consistency_findings}
    assert by_check_unc["declared_vs_visual_damage"].outcome == "ambiguous"
    assert res_unc.requires_human_review is True

    # B. Image not_applicable sur collision -> skipped et aucun form ID résiduel
    ctx_na, gen_na = _with_extra_evidences(
        ctx,
        gen_out,
        [],
        relevance_overrides={"ev-image-damage-left-side": "not_applicable"},
    )
    flawed_na = gen_na.model_copy(
        update={
            "consistency_findings": [
                *(f for f in gen_na.consistency_findings if f.check != "declared_vs_visual_damage"),
                ConsistencyFinding(
                    check="declared_vs_visual_damage",
                    outcome="ambiguous",
                    message="Ambiguïté artificielle sur image hors sujet.",
                    evidence_ids=["ev-form-incident-description", "ev-image-damage-left-side"],
                ),
            ]
        }
    )
    res_na = ReflectionAgent().run(ReflectionInput(context=ctx_na, generator_output=flawed_na))
    assert res_na.decision == "corrected"
    assert res_na.corrected_output is not None
    by_check_na = {f.check: f for f in res_na.corrected_output.consistency_findings}
    assert by_check_na["declared_vs_visual_damage"].outcome == "skipped"
    assert by_check_na["declared_vs_visual_damage"].evidence_ids == []
    assert "ev-image-damage-left-side" in by_check_na["declared_vs_visual_damage"].excluded_evidence_ids


def test_f06_independent_relevant_pair_establishes_contradiction_without_citing_uncertain():
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    extra_uncertain = (
        Evidence(
            evidence_id="ev-pdf-uncertain-extra",
            source_type="pdf",
            source_ref="extra-uncertain.txt",
            claim="Document complémentaire de pertinence incertaine.",
            confidence=0.5,
            attributes={"amount_eur": 3000.0},
        ),
        EvidenceRelevance(
            evidence_id="ev-pdf-uncertain-extra",
            status="uncertain",
            reason="Pertinence incertaine.",
            evidence_domain="unknown",
        ),
    )
    ctx2, gen2 = _with_extra_evidences(ctx, gen_out, [extra_uncertain])

    # 1. Paire pertinente indépendante déjà propre -> inconsistent conservé + incertitude préservée
    res_clean = ReflectionAgent().run(ReflectionInput(context=ctx2, generator_output=gen2))
    assert res_clean.decision == "approved"
    assert res_clean.requires_human_review is True
    by_check_clean = {f.check: f for f in gen2.consistency_findings}
    assert by_check_clean["declared_vs_estimate_amount"].outcome == "inconsistent"
    assert "ev-pdf-uncertain-extra" not in by_check_clean["declared_vs_estimate_amount"].evidence_ids

    # 2. Générateur a mêlé la preuve uncertain MAIS l'outil confirme la paire pertinente indépendante :
    #    1 seule critique cohérente (pas de critiques contradictoires), paire pertinente isolée,
    #    incertitude préservée dans limitations et excluded_evidence_ids.
    ctx2_with_tool = ctx2.model_copy(
        update={
            "tool_results": {
                "compare_amounts": {
                    "status": "inconsistent",
                    "evidence_ids": ["ev-form-declared-amount", "ev-pdf-estimate-amount"],
                }
            }
        }
    )
    mixed_gen = gen2.model_copy(
        update={
            "consistency_findings": [
                *(f for f in gen2.consistency_findings if f.check != "declared_vs_estimate_amount"),
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="inconsistent",
                    message="Écart majeur de montant.",
                    evidence_ids=[
                        "ev-form-declared-amount",
                        "ev-pdf-estimate-amount",
                        "ev-pdf-uncertain-extra",
                    ],
                ),
            ]
        }
    )
    res_tool = ReflectionAgent().run(
        ReflectionInput(context=ctx2_with_tool, generator_output=mixed_gen)
    )
    assert res_tool.decision == "corrected"
    assert res_tool.corrected_output is not None
    by_check_tool = {f.check: f for f in res_tool.corrected_output.consistency_findings}
    f_amt = by_check_tool["declared_vs_estimate_amount"]
    assert f_amt.outcome == "inconsistent"
    assert f_amt.evidence_ids == ["ev-form-declared-amount", "ev-pdf-estimate-amount"]
    assert "ev-pdf-uncertain-extra" in f_amt.excluded_evidence_ids
    assert any("ev-pdf-uncertain-extra" in lim for lim in res_tool.corrected_output.limitations)
    amt_critiques = [
        c for c in res_tool.critiques if c.affected_target_key == "declared_vs_estimate_amount"
    ]
    assert len(amt_critiques) == 1
    assert res_tool.requires_human_review is True


def test_f03_empty_consistency_findings_cannot_approve_incomplete_analysis():
    for claim_id in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003"):
        ctx, gen_out = _baseline_output(claim_id)
        empty_gen = gen_out.model_copy(update={"consistency_findings": []})

        res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=empty_gen))
        assert res.decision == "rejected"
        assert res.requires_human_review is True
        assert res.rejection_reason is not None
        assert res.corrected_output is None

        # EvidenceValidator rejette aussi directement toute tentative de validation d'une liste vide
        with pytest.raises(AgentOutputValidationError) as exc:
            EvidenceValidator().validate_generator_output(empty_gen, store=ctx.evidence_store)
        assert exc.value.error_code == "extraction_failed"


def test_f04_multiple_pdfs_first_not_applicable_second_relevant_contradictory_real_tools():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    base_store = build_evidence_store(claim)
    # Remplacer les preuves PDF par :
    # PDF 1 (en premier dans l'EvidenceStore) : document hors sujet (not_applicable) cohérent
    # PDF 2 (en second) : vrai devis carrosserie (relevant) contradictoire sur date, montant et zone
    non_pdf_evs = [ev for ev in base_store.evidences if ev.source_type != "pdf"]
    pdf1_evs = [
        Evidence(
            evidence_id="ev-pdf-first-date",
            source_type="pdf",
            source_ref="maintenance-old.txt#Date",
            claim="Date document entretien : 2026-11-20",
            confidence=0.95,
            attributes={"estimate_date": "2026-11-20"},
        ),
        Evidence(
            evidence_id="ev-pdf-first-amount",
            source_type="pdf",
            source_ref="maintenance-old.txt#Montant",
            claim="Montant entretien : 1850 EUR",
            confidence=0.95,
            attributes={"amount_eur": 1850.0},
        ),
        Evidence(
            evidence_id="ev-pdf-first-zone",
            source_type="pdf",
            source_ref="maintenance-old.txt#Zone",
            claim="Zone : aile avant gauche",
            confidence=0.95,
            attributes={"damaged_zone": "aile avant gauche"},
        ),
    ]
    pdf2_evs = [
        Evidence(
            evidence_id="ev-pdf-second-date",
            source_type="pdf",
            source_ref="bodywork-estimate.txt#Date",
            claim="Date devis carrosserie : 2026-11-05",
            confidence=0.95,
            attributes={"estimate_date": "2026-11-05"},
        ),
        Evidence(
            evidence_id="ev-pdf-second-amount",
            source_type="pdf",
            source_ref="bodywork-estimate.txt#Montant",
            claim="Montant devis carrosserie : 9800 EUR",
            confidence=0.95,
            attributes={"amount_eur": 9800.0},
        ),
        Evidence(
            evidence_id="ev-pdf-second-zone",
            source_type="pdf",
            source_ref="bodywork-estimate.txt#Zone",
            claim="Zone devis carrosserie : pare-chocs arriere",
            confidence=0.95,
            attributes={"damaged_zone": "pare-chocs arriere"},
        ),
    ]
    multi_store = base_store.model_copy(update={"evidences": [*non_pdf_evs, *pdf1_evs, *pdf2_evs]})

    # Exécution RÉELLE de EvidenceToolRegistry (aucun mock de tool_results)
    registry = EvidenceToolRegistry(claim, multi_store)
    dates_res = registry.execute("compare_dates", {})
    amounts_res = registry.execute("compare_amounts", {})
    locs_res = registry.execute("compare_damage_locations", {})

    # Provenance source_ref préservée sur tous les outils multi-documents (Test #10)
    assert dates_res["status"] == "inconsistent"
    assert dates_res["evidence_ids"] == ["ev-form-incident-date", "ev-pdf-second-date"]
    assert dates_res["source_refs"]["ev-pdf-second-date"] == "bodywork-estimate.txt#Date"
    assert amounts_res["status"] == "inconsistent"
    assert amounts_res["evidence_ids"] == ["ev-form-declared-amount", "ev-pdf-second-amount"]
    assert amounts_res["source_refs"]["ev-pdf-second-amount"] == "bodywork-estimate.txt#Montant"
    assert locs_res["status"] == "inconsistent"
    assert locs_res["description_vs_document_evidence_ids"] == [
        "ev-form-incident-description",
        "ev-pdf-second-zone",
    ]
    assert locs_res["source_refs"]["ev-pdf-first-zone"] == "maintenance-old.txt#Zone"
    assert locs_res["source_refs"]["ev-pdf-second-zone"] == "bodywork-estimate.txt#Zone"

    # ReflectionAgent réintègre les 3 contradictions sur le 2e PDF pertinent (et jamais le 1er not_applicable)
    rels = [
        EvidenceRelevance(
            evidence_id=ev.evidence_id,
            status="not_applicable" if ev.evidence_id.startswith("ev-pdf-first-") else "relevant",
            reason="Pertinence explicite.",
            evidence_domain="bodywork_repair" if ev.source_type == "pdf" else "claim_declaration",
        )
        for ev in multi_store.evidences
    ]
    ctx = AgentExecutionContext(
        claim_id=claim.claim_id,
        claim=claim,
        evidence_store=multi_store,
        tool_results={
            "compare_dates": dates_res,
            "compare_amounts": amounts_res,
            "compare_damage_locations": locs_res,
        },
        tool_calls_used=["compare_dates", "compare_amounts", "compare_damage_locations"],
    )
    gen_omitting = GeneratorOutput(
        claim_id=claim.claim_id,
        incident_category="collision",
        relevance_assessments=rels,
        consistency_findings=[
            ConsistencyFinding(
                check="evidence_sufficiency",
                outcome="consistent",
                message="Preuves présentes.",
            )
        ],
        limitations=[],
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=gen_omitting))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["incident_vs_document_date"].evidence_ids == [
        "ev-form-incident-date",
        "ev-pdf-second-date",
    ]
    assert by_check["declared_vs_estimate_amount"].evidence_ids == [
        "ev-form-declared-amount",
        "ev-pdf-second-amount",
    ]
    assert by_check["incident_vs_estimate_damage"].evidence_ids == [
        "ev-form-incident-description",
        "ev-pdf-second-zone",
    ]


def test_f07_scalar_overrides_and_wrong_explicit_id_do_not_misattribute_evidence_ids():
    claim = load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    registry = EvidenceToolRegistry(claim, store)

    # Surcharge scalaire sur compare_dates : ne doit pas citer ev-form-incident-date
    d_override = registry.execute("compare_dates", {"incident_date": "2026-12-01"})
    assert d_override["status"] == "inconsistent"
    assert "ev-form-incident-date" not in d_override["evidence_ids"]
    assert d_override["evidence_ids"] == ["ev-pdf-estimate-date"]

    # Surcharge scalaire sur compare_amounts : ne doit pas citer ev-form-declared-amount
    a_override = registry.execute("compare_amounts", {"declared_amount_eur": 9999.0})
    assert a_override["status"] == "inconsistent"
    assert "ev-form-declared-amount" not in a_override["evidence_ids"]
    assert a_override["evidence_ids"] == ["ev-pdf-estimate-amount"]

    # Mauvais type passé en incident_evidence_id -> unavailable + evidence_ids=[]
    bad_id = registry.execute("compare_dates", {"incident_evidence_id": "ev-image-damage-left-side"})
    assert bad_id["status"] == "unavailable"
    assert bad_id["evidence_ids"] == []


def test_f07_stale_tool_result_inconsistent_with_evidence_store_is_rejected(caplog):
    ctx, gen_out = _baseline_output("CLM-SYN-001")  # Dates et montants cohérents dans EvidenceStore
    stale_ctx = ctx.model_copy(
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

    with caplog.at_level(logging.WARNING):
        res = ReflectionAgent().run(ReflectionInput(context=stale_ctx, generator_output=gen_out))

    assert res.decision == "corrected"
    assert res.corrected_output is not None
    assert not any(f.outcome == "inconsistent" for f in res.corrected_output.consistency_findings)
    assert any("compare_dates" in lim for lim in res.corrected_output.limitations)
    assert any("compare_amounts" in lim for lim in res.corrected_output.limitations)
    assert "Résultat d'outil rejeté" in caplog.text


def test_f08_missing_and_error_tool_results_produce_observable_diagnostics(caplog):
    ctx, gen_out = _baseline_output("CLM-SYN-001")
    err_ctx = ctx.model_copy(
        update={
            "tool_calls_used": ["compare_dates", "compare_amounts"],
            "tool_results": {
                # compare_dates déclaré dans tool_calls_used mais absent de tool_results
                "compare_amounts": {
                    "status": "error",
                    "tool": "compare_amounts",
                    "error": "Timeout déterministe simulé",
                },
            },
        }
    )

    with caplog.at_level(logging.WARNING):
        res = ReflectionAgent().run(ReflectionInput(context=err_ctx, generator_output=gen_out))

    assert res.decision == "corrected"
    assert res.corrected_output is not None
    # L'erreur d'infrastructure ne devient JAMAIS une contradiction sémantique
    assert not any(f.outcome == "inconsistent" for f in res.corrected_output.consistency_findings)
    assert any("compare_dates" in lim for lim in res.corrected_output.limitations)
    assert any("compare_amounts" in lim and "erreur" in lim for lim in res.corrected_output.limitations)
    assert "compare_dates" in caplog.text and "compare_amounts" in caplog.text


def test_f10_no_damage_image_cannot_support_consistent_visual_conclusion():
    ctx, gen_out = _baseline_output("CLM-SYN-002")
    false_consistent = gen_out.model_copy(
        update={
            "consistency_findings": [
                *(f for f in gen_out.consistency_findings if f.check != "declared_vs_visual_damage"),
                ConsistencyFinding(
                    check="declared_vs_visual_damage",
                    outcome="consistent",
                    message="Aucun dommage détecté donc conforme.",
                    evidence_ids=[
                        "ev-form-incident-description",
                        "ev-image-damage-front-bumper",
                    ],
                ),
            ]
        }
    )
    # 1. ReflectionAgent corrige consistent -> ambiguous
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=false_consistent))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["declared_vs_visual_damage"].outcome == "ambiguous"
    assert res.requires_human_review is True

    # 2. EvidenceValidator / validate_agent_output rejette directement un tel constat consistent
    with pytest.raises(AgentOutputValidationError) as exc:
        EvidenceValidator().validate_generator_output(false_consistent, store=ctx.evidence_store)
    assert exc.value.error_code == "extraction_failed"


def test_f09_skipped_finding_cleans_residual_ids_and_strips_unrelated_check_ids():
    ctx, gen_out = _baseline_output("CLM-SYN-003")
    dirty_gen = gen_out.model_copy(
        update={
            "consistency_findings": [
                ConsistencyFinding(
                    check="incident_vs_document_date",
                    outcome="inconsistent",
                    message="Contradiction de date avec image hors rôle.",
                    evidence_ids=[
                        "ev-form-incident-date",
                        "ev-pdf-estimate-date",
                        "ev-image-damage-left-side",  # hors rôle pour un contrôle de dates
                    ],
                ),
                ConsistencyFinding(
                    check="declared_vs_estimate_amount",
                    outcome="skipped",
                    message="Ignoré.",
                    evidence_ids=["ev-form-declared-amount"],  # résidu interdit sur skipped
                ),
                ConsistencyFinding(
                    check="evidence_sufficiency",
                    outcome="consistent",
                    message="OK.",
                ),
            ]
        }
    )
    res = ReflectionAgent().run(ReflectionInput(context=ctx, generator_output=dirty_gen))
    assert res.decision == "corrected"
    assert res.corrected_output is not None
    by_check = {f.check: f for f in res.corrected_output.consistency_findings}
    assert by_check["incident_vs_document_date"].evidence_ids == [
        "ev-form-incident-date",
        "ev-pdf-estimate-date",
    ]
    assert by_check["declared_vs_estimate_amount"].evidence_ids == []

    # EvidenceValidator rejette aussi un finding skipped conservant des evidence_ids résiduels
    with pytest.raises(AgentOutputValidationError) as exc:
        EvidenceValidator().validate_generator_output(dirty_gen, store=ctx.evidence_store)
    assert exc.value.error_code == "extraction_failed"

