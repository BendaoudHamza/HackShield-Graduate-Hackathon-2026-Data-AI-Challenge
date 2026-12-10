"""Tests of the decision stage: blind arbiter, citation validator, guardrails and writer.

The 4 reference cases run through every agent (BM25 retrieval, no LLM) and must give exactly
the expected decision, route, fraud risk and clauses. LLM behavior is tested with a scripted
fake provider (offline).
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from vericlaim.agents import (
    analysis_queries,
    apply_guardrails,
    arbitrate,
    claim_queries,
    classify_attachments,
    finding_queries,
    load_synthetic_case,
    rule_based_decision,
    run_consistency_agent,
    run_contract_agent,
    run_document_agent,
    run_form_agent,
    run_fraud_agent,
    template_letter,
    validate_citations,
    write_letter,
)
from vericlaim.agents.arbiter import MAX_REGENERATIONS, store_prompt
from vericlaim.config import REPO_ROOT, Settings
from vericlaim.llm import LLMClient
from vericlaim.rag import build_retriever
from vericlaim.schemas import Decision, EvidenceStore, ExpectedResult, Statement

SYNTH = REPO_ROOT / "data" / "synthetic-dataset"
EXPECTED = {
    r["claim_id"]: ExpectedResult.model_validate(r)
    for r in json.loads((SYNTH / "expected-results.json").read_text(encoding="utf-8"))
}


async def _store(case: str) -> EvidenceStore:
    """Run every agent up to the EvidenceStore (deterministic, offline)."""
    retriever = build_retriever(Settings(_env_file=None, rag_use_dense=False))  # type: ignore[call-arg]
    claim = load_synthetic_case(case, SYNTH).claim
    assert claim is not None
    classified = classify_attachments(claim)
    form = await run_form_agent(claim)
    document = await run_document_agent(classified.files)
    evidences = classified.output.evidences + form.evidences + document.evidences
    consistency = await run_consistency_agent(evidences)
    fraud = await run_fraud_agent(evidences, consistency)
    queries = (
        claim_queries(claim)
        + finding_queries(evidences)
        + analysis_queries(consistency.assessment.status, fraud.risk)
    )
    contract = await run_contract_agent(queries, retriever=retriever)
    return EvidenceStore(
        claim_id=claim.claim_id,
        evidences=evidences + contract.evidences,
        fraud=fraud.assessment,
        consistency=consistency.assessment,
    )


@pytest.fixture(scope="module")
def stores() -> dict[str, EvidenceStore]:
    """EvidenceStores of the 4 reference cases (built once)."""
    import asyncio

    return {case: asyncio.run(_store(case)) for case in EXPECTED}


def _fake_llm(*answers: Any) -> tuple[LLMClient, list[dict[str, Any]]]:
    """LLM client replaying ``answers`` (JSON strings or exceptions); returns (client, calls)."""
    script = list(answers)
    calls: list[dict[str, Any]] = []

    async def provider(**kwargs: Any) -> Any:
        calls.append(kwargs)
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=item))],
            usage=SimpleNamespace(prompt_tokens=500, completion_tokens=100),
        )

    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, llm_api_key="sk-or-test-key-123456", llm_max_retries=0
    )
    return LLMClient(settings, completion_fn=provider, cost_fn=lambda _: 0.0), calls


# --- the 4 reference cases end to end --------------------------------------------------------


@pytest.mark.parametrize("case", list(EXPECTED))
async def test_reference_cases_match_expected_results(
    stores: dict[str, EvidenceStore], case: str
) -> None:
    """Decision, route, fraud risk and required clauses match ``expected-results.json``."""
    store = stores[case]
    result = await arbitrate(store)
    final = apply_guardrails(result.decision, store, result.rule_decision).decision
    expected = EXPECTED[case]
    assert final.coverage_decision == expected.coverage_decision
    assert final.route == expected.route
    assert final.fraud_risk == expected.fraud_risk
    assert set(expected.required_citations) <= set(final.clause_ids)
    assert validate_citations(final, store).valid
    for clause in final.clause_ids:  # every clause is backed by a cited evidence
        assert f"ev-contract-{clause.lower()}" in final.cited_evidence_ids


async def test_case_001_amount(stores: dict[str, EvidenceStore]) -> None:
    """Covered collision: 1850 EUR estimate - 300 EUR deductible = 1550 EUR."""
    decision = rule_based_decision(stores["CLM-SYN-001"])
    assert decision.eligible_amount_eur == 1550
    assert {"ev-pdf-estimate-amount", "ev-policy-deductible"} <= decision.cited_evidence_ids


async def test_fraud_statement_is_not_an_accusation(stores: dict[str, EvidenceStore]) -> None:
    """Case 003 explains contradictions as signals, never as proven fraud."""
    text = " ".join(s.text for s in rule_based_decision(stores["CLM-SYN-003"]).statements)
    assert "not proof of fraud" in text


def test_arbiter_prompt_is_blind(stores: dict[str, EvidenceStore]) -> None:
    """The LLM sees evidences only: no file path, no raw document text."""
    prompt = store_prompt(stores["CLM-SYN-001"])
    assert "DOCUMENT SYNTHETIQUE" not in prompt  # raw estimate text never included
    assert ":\\" not in prompt and "/Users" not in prompt and "data/" not in prompt
    assert "ev-pdf-estimate-amount" in prompt and "allowed_clause_ids" in prompt


# --- citation validator --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"statements": [{"text": "x", "evidence_ids": ["ev-invented"]}]},
         "not in the EvidenceStore"),
        ({"clause_ids": ["C-01", "C-05", "C-09"]}, "without contract evidence"),
        ({"eligible_amount_eur": 1850}, "does not match"),
        ({"clause_ids": []}, "must cite at least one contract clause"),
    ],
)  # fmt: skip
def test_validator_rejects_bad_citations(
    stores: dict[str, EvidenceStore], change: dict[str, Any], problem: str
) -> None:
    """Invented ids, unknown clauses, wrong amounts and uncited coverage are rejected."""
    store = stores["CLM-SYN-001"]
    base = rule_based_decision(store).model_dump()
    report = validate_citations(Decision.model_validate(base | change), store)
    assert not report.valid
    assert any(problem in p for p in report.problems)


def test_validator_requires_clause_evidence(stores: dict[str, EvidenceStore]) -> None:
    """Listing C-05 without citing ev-contract-c-05 in any statement is rejected."""
    store = stores["CLM-SYN-001"]
    decision = rule_based_decision(store)
    stripped = [
        s.model_copy(
            update={"evidence_ids": [i for i in s.evidence_ids if i != "ev-contract-c-05"]}
        )
        for s in decision.statements
    ]
    report = validate_citations(decision.model_copy(update={"statements": stripped}), store)
    assert any("never cited" in p for p in report.problems)


# --- LLM arbiter ---------------------------------------------------------------------------------


async def test_llm_arbiter_valid_answer(stores: dict[str, EvidenceStore]) -> None:
    """A valid LLM decision is used as is."""
    store = stores["CLM-SYN-001"]
    llm, calls = _fake_llm(rule_based_decision(store).model_dump_json())
    result = await arbitrate(store, llm)
    assert result.method == "llm" and result.attempts == 1 and result.output.ok
    assert result.decision.eligible_amount_eur == 1550
    assert "EvidenceStore" in calls[0]["messages"][-1]["content"]


async def test_llm_arbiter_regenerates_after_invalid_citations(
    stores: dict[str, EvidenceStore],
) -> None:
    """An invented id is reported to the model, which then answers correctly."""
    store = stores["CLM-SYN-001"]
    good = rule_based_decision(store)
    bad = good.model_copy(
        update={"statements": [*good.statements, Statement(text="x", evidence_ids=["ev-invented"])]}
    )
    llm, calls = _fake_llm(bad.model_dump_json(), good.model_dump_json())
    result = await arbitrate(store, llm)
    assert result.method == "llm" and result.attempts == 2
    assert any("ev-invented" in p for p in result.citation_problems)
    assert "rejected by the citation validator" in calls[1]["messages"][-1]["content"]


async def test_llm_arbiter_gives_up_after_max_regenerations(
    stores: dict[str, EvidenceStore],
) -> None:
    """Still invalid after 2 regenerations -> citation_invalid and human review."""
    store = stores["CLM-SYN-001"]
    bad = rule_based_decision(store).model_copy(update={"clause_ids": ["C-01", "C-05", "C-09"]})
    llm, _ = _fake_llm(*[bad.model_dump_json()] * (1 + MAX_REGENERATIONS))
    result = await arbitrate(store, llm)
    assert result.attempts == 1 + MAX_REGENERATIONS
    assert result.decision.route == "human_review"
    assert result.decision.coverage_decision == "undetermined"
    assert [e.state for e in result.output.errors] == ["citation_invalid"]
    assert validate_citations(result.decision, store).valid


async def test_llm_arbiter_falls_back_to_rules(stores: dict[str, EvidenceStore]) -> None:
    """Provider failure -> rule-based decision, error recorded."""
    store = stores["CLM-SYN-004"]
    error = Exception("boom")
    error.status_code = 401  # type: ignore[attr-defined]
    llm, _ = _fake_llm(error)
    result = await arbitrate(store, llm)
    assert result.method == "rules" and result.decision == result.rule_decision
    assert result.output.errors[0].state == "extraction_failed"


# --- guardrails ----------------------------------------------------------------------------------


def _with(store: EvidenceStore, **blocks: Any) -> EvidenceStore:
    return EvidenceStore.model_validate(store.model_dump() | blocks)


def test_guardrail_fraud_overrides_payment(stores: dict[str, EvidenceStore]) -> None:
    """A covered decision on a high-risk store becomes fraud_review without payment."""
    store = stores["CLM-SYN-001"]
    risky = _with(store, fraud={"score": 0.8, "signals": ["Signal: x [ev-form-declared-amount]"]})
    result = apply_guardrails(rule_based_decision(store), risky)
    assert result.decision.route == "fraud_review"
    assert result.decision.eligible_amount_eur is None and result.decision.fraud_risk == "high"
    assert result.applied == ["fraud_review_on_contradictions"]
    assert "ev-form-declared-amount" in result.decision.statements[-1].evidence_ids


def test_guardrail_keeps_clear_exclusion_automatic(stores: dict[str, EvidenceStore]) -> None:
    """A decline by exclusion stays automatic even with fraud signals (nothing is paid)."""
    store = _with(stores["CLM-SYN-004"], fraud={"score": 0.9, "signals": []})
    result = apply_guardrails(rule_based_decision(stores["CLM-SYN-004"]), store)
    assert result.decision.coverage_decision == "not_covered"
    assert result.decision.route == "automatic" and result.applied == []


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"consistency": {"status": "ambiguous", "issues": ["[ev-form-declared-amount] x"]}},
         "human_review_ambiguous"),
        ({"confidence": 0.4}, "human_review_low_confidence"),
        ({"clause_ids": [],
          "statements": [Statement(text="ok", evidence_ids=["ev-form-incident-date"])]},
         "human_review_no_clause"),
    ],
)  # fmt: skip
def test_guardrails_on_payment(
    stores: dict[str, EvidenceStore], change: dict[str, Any], code: str
) -> None:
    """Payments with ambiguity, low confidence or no clause go to a human."""
    store = stores["CLM-SYN-001"]
    decision = rule_based_decision(store)
    if "consistency" in change:
        store = _with(store, consistency=change["consistency"])
    else:
        decision = decision.model_copy(update=change)
    result = apply_guardrails(decision, store)
    assert result.decision.route == "human_review" and code in result.applied


def test_guardrail_disagreement(stores: dict[str, EvidenceStore]) -> None:
    """An automatic LLM decision that contradicts the rules goes to a human."""
    store = stores["CLM-SYN-004"]
    llm_decision = rule_based_decision(stores["CLM-SYN-001"]).model_copy(
        update={"claim_id": "CLM-SYN-004", "eligible_amount_eur": None,
                "coverage_decision": "covered", "clause_ids": []}
    )  # fmt: skip
    result = apply_guardrails(llm_decision, store, reference=rule_based_decision(store))
    assert result.decision.route == "human_review"
    assert (
        "human_review_disagreement" in result.applied or "human_review_no_clause" in result.applied
    )


def test_guardrails_never_fire_on_reference_cases(stores: dict[str, EvidenceStore]) -> None:
    """The rule-based arbiter already respects every guardrail on the 4 cases."""
    for store in stores.values():
        decision = rule_based_decision(store)
        assert apply_guardrails(decision, store, decision).applied == []


# --- writer --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case", "subject", "phrase"),
    [
        ("CLM-SYN-001", "accord de prise en charge", "1 550 EUR"),
        ("CLM-SYN-002", "examen par un gestionnaire", "devis de réparation"),
        ("CLM-SYN-003", "vérifications complémentaires", "bonne foi"),
        ("CLM-SYN-004", "décision concernant votre sinistre", "C-02"),
    ],
)
def test_template_letters(
    stores: dict[str, EvidenceStore], case: str, subject: str, phrase: str
) -> None:
    """Each route gets the right letter; fraud review letters never accuse."""
    decision = rule_based_decision(stores[case])
    letter = template_letter(decision)
    assert subject in letter.subject and phrase in letter.body
    assert "fraude" not in letter.body.lower()
    assert set(letter.cited_evidence_ids) == decision.cited_evidence_ids


async def test_llm_letter_is_checked(stores: dict[str, EvidenceStore]) -> None:
    """An LLM letter dropping the amount or citing new evidences is replaced by the template."""
    decision = rule_based_decision(stores["CLM-SYN-001"])
    base = template_letter(decision)
    good = base.model_copy(update={"body": base.body.replace("Nous avons", "Nous avons bien")})
    bad = base.model_copy(update={"body": "Accord sans montant.", "cited_evidence_ids": ["ev-x"]})
    llm_ok, _ = _fake_llm(good.model_dump_json())
    llm_bad, _ = _fake_llm(bad.model_dump_json())
    assert (await write_letter(decision, llm_ok))[1] == "llm"
    letter, method = await write_letter(decision, llm_bad)
    assert method == "template" and letter == base
