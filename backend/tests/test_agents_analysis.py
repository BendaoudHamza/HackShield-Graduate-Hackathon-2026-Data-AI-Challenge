"""Tests of the analysis agents: consistency and fraud (deterministic, evidence-only)."""

from __future__ import annotations

from typing import Any

import pytest

from vericlaim.agents import (
    analysis_queries,
    claim_queries,
    classify_attachments,
    finding_queries,
    load_synthetic_case,
    noisy_or,
    risk_level,
    run_consistency_agent,
    run_contract_agent,
    run_document_agent,
    run_form_agent,
    run_fraud_agent,
)
from vericlaim.config import REPO_ROOT, Settings
from vericlaim.rag import ContractRetriever, build_retriever
from vericlaim.schemas import Evidence, EvidenceStore, assert_conforms

SYNTH = REPO_ROOT / "data" / "synthetic-dataset"


@pytest.fixture(scope="module")
def bm25() -> ContractRetriever:
    """Deterministic BM25-only retriever."""
    return build_retriever(Settings(_env_file=None, rag_use_dense=False))  # type: ignore[call-arg]


async def _evidences(case: str) -> list[Evidence]:
    """Evidences of the input agents for a synthetic case."""
    claim = load_synthetic_case(case, SYNTH).claim
    assert claim is not None
    classified = classify_attachments(claim)
    form = await run_form_agent(claim)
    document = await run_document_agent(classified.files)
    return classified.output.evidences + form.evidences + document.evidences


def _ev(evidence_id: str, source: str = "form", **attributes: Any) -> Evidence:
    """Hand-made evidence for rule tests."""
    return Evidence(
        evidence_id=evidence_id,
        source_type=source,  # type: ignore[arg-type]
        claim=f"test fact {evidence_id}",
        confidence=1.0,
        attributes=attributes,
    )


BASE = [
    _ev("ev-form-incident-date", incident_date="2026-11-17"),
    _ev("ev-form-incident-type", incident_type="collision"),
    _ev("ev-form-incident-description", description="Lateral impact while parking."),
]


# --- the 4 reference cases --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case", "status", "risk", "codes"),
    [
        ("CLM-SYN-001", "consistent", "low", set()),
        ("CLM-SYN-002", "consistent", "unknown", set()),
        (
            "CLM-SYN-003",
            "inconsistent",
            "high",
            {"amount_mismatch", "estimate_before_incident", "vague_circumstances"},
        ),
        ("CLM-SYN-004", "ambiguous", "low", {"estimate_unrelated"}),
    ],
)
async def test_reference_cases(case: str, status: str, risk: str, codes: set[str]) -> None:
    """Consistency status, fraud risk and signal codes match the expected outcomes."""
    evidences = await _evidences(case)
    consistency = await run_consistency_agent(evidences)
    fraud = await run_fraud_agent(evidences, consistency)
    assert consistency.assessment.status == status
    assert fraud.risk == risk
    assert {s.code for s in fraud.signals} == codes
    assert len(fraud.assessment.signals) == len(fraud.signals)


async def test_case_003_details() -> None:
    """Case 003: explicit values, cited evidences, score and wording without accusation."""
    evidences = await _evidences("CLM-SYN-003")
    consistency = await run_consistency_agent(evidences)
    fraud = await run_fraud_agent(evidences, consistency)
    amount = next(c for c in consistency.contradictions if c.code == "amount_mismatch")
    assert "9800" in amount.message and "1850" in amount.message and amount.severity == "major"
    assert amount.evidence_ids == ["ev-form-declared-amount", "ev-pdf-estimate-amount"]
    assert fraud.assessment.score == pytest.approx(1 - 0.55 * 0.55 * 0.9, abs=1e-4)
    assert all(s.startswith("Signal:") for s in fraud.assessment.signals)
    assert not any("fraud" in s.lower() and "proof" in s.lower() for s in fraud.assessment.signals)
    assert all(i.startswith("[") for i in consistency.assessment.issues)


async def test_case_004_unrelated_estimate_is_not_compared() -> None:
    """A bodywork estimate cannot contradict an engine failure: no amount/date contradiction."""
    evidences = await _evidences("CLM-SYN-004")
    consistency = await run_consistency_agent(evidences)
    assert consistency.estimate_related is False
    assert [c.code for c in consistency.contradictions] == ["estimate_unrelated"]


@pytest.mark.parametrize(
    ("case", "clause_expected"),
    [("CLM-SYN-003", True), ("CLM-SYN-001", False), ("CLM-SYN-004", False)],
)
async def test_fraud_findings_trigger_clause_c04(
    bm25: ContractRetriever, case: str, clause_expected: bool
) -> None:
    """Only a suspicious claim triggers the fraud-review query, which retrieves C-04."""
    evidences = await _evidences(case)
    consistency = await run_consistency_agent(evidences)
    fraud = await run_fraud_agent(evidences, consistency)
    queries = analysis_queries(consistency.assessment.status, fraud.risk)
    assert bool(queries) is clause_expected
    if queries:
        assert bm25.retrieve(queries[0])[0].clause.clause_id == "C-04"  # best hit
        out = await run_contract_agent(queries, retriever=bm25)
        assert "ev-contract-c-04" in {e.evidence_id for e in out.evidences}


@pytest.mark.parametrize("case", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
async def test_blocks_fit_the_official_schema(bm25: ContractRetriever, case: str) -> None:
    """Fraud and consistency blocks complete a schema-valid EvidenceStore."""
    evidences = await _evidences(case)
    consistency = await run_consistency_agent(evidences)
    fraud = await run_fraud_agent(evidences, consistency)
    claim = load_synthetic_case(case, SYNTH).claim
    assert claim is not None
    queries = claim_queries(claim) + finding_queries(evidences)
    contract = await run_contract_agent(queries, retriever=bm25)
    store = EvidenceStore(
        claim_id=case,
        evidences=evidences + contract.evidences,
        fraud=fraud.assessment,
        consistency=consistency.assessment,
    )
    assert_conforms(store.to_contract_dict())
    for contradiction in consistency.contradictions:
        assert set(contradiction.evidence_ids) <= store.ids  # contradictions cite real evidences


# --- individual rules ---------------------------------------------------------------------------


async def test_amount_rules() -> None:
    """Within tolerance: nothing; moderate excess: minor; under-declaration: no fraud weight."""

    async def run(declared: float, estimate: float) -> tuple[list[str], list[str], float]:
        evidences = [
            *BASE,
            _ev("ev-form-declared-amount", amount_eur=declared),
            _ev("ev-pdf-estimate-amount", "pdf", amount_eur=estimate),
        ]
        consistency = await run_consistency_agent(evidences)
        fraud = await run_fraud_agent(evidences, consistency)
        return (
            [f"{c.code}:{c.severity}" for c in consistency.contradictions],
            [s.code for s in fraud.signals],
            fraud.assessment.score,
        )

    assert await run(1900, 1850) == ([], [], 0.0)
    assert await run(3000, 1850) == (["amount_mismatch:minor"], ["amount_mismatch"], 0.15)
    codes, signals, score = await run(1000, 1850)
    assert codes == ["amount_under_declared:minor"] and signals == [] and score == 0.0
    codes, signals, score = await run(400, 1850)  # ratio 0.22 < 1/3: major, still no fraud
    assert codes == ["amount_under_declared:major"] and signals == [] and score == 0.0


async def test_declaration_date_rules() -> None:
    """Declared before the incident is major; declared very late is minor."""
    before = [*BASE, _ev("ev-form-declared-at", declared_at="2026-11-10T09:00:00+00:00")]
    late = [*BASE, _ev("ev-form-declared-at", declared_at="2027-01-30T09:00:00+00:00")]
    c1 = await run_consistency_agent(before)
    c2 = await run_consistency_agent(late)
    assert [(c.code, c.severity) for c in c1.contradictions] == [
        ("declared_before_incident", "major")
    ]
    assert [(c.code, c.severity) for c in c2.contradictions] == [("late_declaration", "minor")]


async def test_image_without_damage_on_a_collision() -> None:
    """Photos all showing no damage while a collision is declared (image agent, M6)."""
    evidences = [
        *BASE,
        _ev("ev-image-front-no-damage", "image", damage_class="none"),
        _ev("ev-image-rear-no-damage", "image", damage_class="none"),
    ]
    consistency = await run_consistency_agent(evidences)
    assert [c.code for c in consistency.contradictions] == ["no_visible_damage"]
    damaged = [*evidences, _ev("ev-image-left-dent-1", "image", damage_class="dent")]
    assert (await run_consistency_agent(damaged)).contradictions == []


async def test_recent_policy_signal() -> None:
    """An incident a few days after the policy start is a weak signal (not a contradiction)."""
    evidences = [*BASE, _ev("ev-policy-period", "contract", effective_from="2026-11-10")]
    consistency = await run_consistency_agent(evidences)
    fraud = await run_fraud_agent(evidences, consistency)
    assert consistency.assessment.status == "consistent"
    assert [s.code for s in fraud.signals] == ["recent_policy"]
    assert fraud.risk == "low"


async def test_no_evidence_no_signal() -> None:
    """With only basic facts, nothing is flagged."""
    consistency = await run_consistency_agent(BASE)
    fraud = await run_fraud_agent(BASE, consistency)
    assert consistency.assessment.status == "consistent" and fraud.assessment.score == 0.0


# --- scoring ------------------------------------------------------------------------------------


def test_noisy_or() -> None:
    """Weights combine without exceeding 1; no signal gives 0."""
    assert noisy_or([]) == 0.0
    assert noisy_or([0.5]) == pytest.approx(0.5)
    assert noisy_or([0.5, 0.5]) == pytest.approx(0.75)
    assert noisy_or([0.9] * 10) < 1.0


@pytest.mark.parametrize(
    ("score", "cross_check", "risk"),
    [(0.7, True, "high"), (0.6, False, "high"), (0.3, True, "medium"), (0.1, True, "low"),
     (0.1, False, "unknown"), (0.0, False, "unknown")],
)  # fmt: skip
def test_risk_levels(score: float, cross_check: bool, risk: str) -> None:
    """Thresholds: high >= 0.6, medium >= 0.3; unknown only without cross-check evidence."""
    assert risk_level(score, cross_check) == risk


def test_analysis_queries() -> None:
    """The fraud-review query is triggered by inconsistency or medium/high risk only."""
    assert analysis_queries("inconsistent", "low")
    assert analysis_queries("consistent", "medium")
    assert analysis_queries("ambiguous", "low") == []
    assert analysis_queries("consistent", "unknown") == []
