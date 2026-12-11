"""S7 tests: the blind rule-engine arbiter and the LiteLLM wrapper around it.

* Blindness is proven three ways: an AST allow-list on ``vericlaim/arbiter.py``, a run with every
  file-reading entry point patched to fail, and a run from a JSON round-tripped store with the raw
  data folder absent.
* The four reference cases go through the REAL consistency, contract and fraud agents (the
  specialists are replaced by hand-built evidence, as in S10 "fake stores").
* The LLM wrapper is tested with a fake ``completion`` function and a stub ``litellm`` module:
  no network, no API key, no ``pip install litellm``.
"""

from __future__ import annotations

import ast
import builtins
import copy
import inspect
import json
import logging
import pathlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

import vericlaim.arbiter as arbiter_module
from vericlaim import llm_arbiter
from vericlaim.agents.consistency_agent import audit
from vericlaim.agents.contract_agent import retrieve
from vericlaim.agents.fraud_agent import aggregate
from vericlaim.arbiter import CONFIDENCE_FLOOR, arbitrate
from vericlaim.llm_arbiter import LLMConfig, build_messages, llm_arbitrate
from vericlaim.schemas import (
    Clause,
    Conclusion,
    Consistency,
    Decision,
    ErrorState,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)

ROOT = Path(__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# Fixtures: clauses and stores
# --------------------------------------------------------------------------- #

CLAUSES = [
    Clause(clause_id="C-01", title="Collision damage", text="Collision damage is covered when the incident date is inside the policy period and the policy covers collision."),
    Clause(clause_id="C-02", title="Mechanical failure excluded", text="Mechanical failure is excluded from collision coverage."),
    Clause(clause_id="C-03", title="Missing evidence", text="Missing evidence is not a fraud signal and requires human review."),
    Clause(clause_id="C-04", title="Contradictions", text="Contradictions between declared date, damage and repair estimate require fraud review."),
    Clause(clause_id="C-05", title="Deductible", text="The deductible is subtracted from the repair amount of an accepted claim."),
]
LEFT_ZONE = "portiere avant gauche"


def _ev(eid: str, source_type: str, claim: str, attrs: dict, conf: float = 1.0) -> Evidence:
    return Evidence(evidence_id=eid, source_type=source_type, claim=claim, confidence=conf, attributes=attrs)


def make_store(
    *,
    claim_id: str = "CLM-T",
    incident_type: str = "collision",
    incident_date: str = "2026-11-17",
    declared: float = 1850,
    estimate: float | None = 1850,
    estimate_date: str = "2026-11-18",
    deductible: float | None = 300,
    description: str = "Choc lateral lors d'un stationnement.",
    image: str | None = "damage",
    in_period: bool = True,
    covers: bool = True,
) -> EvidenceStore:
    s = EvidenceStore(claim_id=claim_id)
    s.add(_ev("ev-form-incident-date", "form", "Date du sinistre.", {"incident_date": incident_date}))
    s.add(_ev("ev-form-incident-type", "form", "Type de sinistre.", {"incident_type": incident_type}))
    s.add(_ev("ev-form-declared-amount", "form", "Montant declare.", {"declared_amount_eur": declared}))
    s.add(_ev("ev-form-description", "form", "Description.", {"description": description, "description_provided": bool(description)}))
    s.add(_ev("ev-policy-period", "form", "Periode.", {"incident_date": incident_date, "period_known": True, "incident_in_policy_period": in_period}))
    s.add(_ev("ev-policy-coverage", "form", "Garanties.", {"incident_type": incident_type, "coverage_includes_incident_type": covers}))
    s.add(_ev("ev-policy-deductible", "form", "Franchise.", {"deductible_eur": deductible}))
    if estimate is None:
        s.add(_ev("ev-pdf-missing-estimate", "pdf", "Aucun devis n'est joint.", {"missing": True, "reason": "not_attached", "low_quality": False}))
    else:
        zones = ["aile avant gauche", LEFT_ZONE]
        s.add(_ev("ev-pdf-estimate-amount", "pdf", "Total du devis.", {"amount_eur": estimate}, 0.99))
        s.add(_ev("ev-pdf-estimate-date", "pdf", "Date du devis.", {"estimate_date": estimate_date}, 0.99))
        s.add(_ev("ev-pdf-estimate-zone", "pdf", "Zone du devis.", {"zone": " et ".join(zones), "zones": zones}, 0.99))
    if image == "damage":
        s.add(_ev("ev-image-left-side-damage", "image", "Zone endommagee.", {"damage": True, "zone": LEFT_ZONE, "zones": [LEFT_ZONE], "view": "side", "severity": "moderate"}, 0.9))
    elif image == "clear":
        s.add(_ev("ev-image-front-bumper-clear", "image", "Aucun dommage.", {"damage": False, "zone": None, "view": "front", "severity": "none"}, 0.9))
    return s


def run_pipeline(store: EvidenceStore) -> EvidenceStore:
    """consistency -> contract -> fraud, the orchestrator's order (S8)."""
    audit(store)
    retrieve(store, CLAUSES)
    aggregate(store)
    return store


def case(n: int) -> EvidenceStore:
    if n == 1:
        s = make_store(claim_id="CLM-SYN-001")
    elif n == 2:
        s = make_store(claim_id="CLM-SYN-002", incident_date="2026-11-20", declared=4200, estimate=None, image="clear")
    elif n == 3:
        s = make_store(claim_id="CLM-SYN-003", incident_date="2026-11-25", declared=9800, description="major damage, alleged overnight incident")
    else:
        s = make_store(claim_id="CLM-SYN-004", incident_type="mechanical_failure", incident_date="2026-11-28", declared=3100, image=None, covers=False, description="Panne moteur sur la route.")
    return run_pipeline(s)


def replace_evidence(store: EvidenceStore, evidence_id: str, **update) -> None:
    store.evidences[:] = [e.model_copy(update=update) if e.evidence_id == evidence_id else e for e in store.evidences]


ACCUSATION = re.compile(r"fraud|fraude|frauduleu|suspect|suspicio|mensong|menteur|\bfaux\b|falsif|escroc|tromp|accus|\blie\b|cheat|\bfake\b", re.IGNORECASE)


@pytest.fixture(autouse=True)
def _quiet_contract_logs(caplog):
    caplog.set_level(logging.CRITICAL)


# --------------------------------------------------------------------------- #
# Blindness
# --------------------------------------------------------------------------- #

ALLOWED_IMPORTS = {"__future__", "dataclasses", "math", "typing", "vericlaim.schemas"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input"}
FORBIDDEN_ATTRS = {"read_text", "read_bytes", "open", "read", "readlines", "load", "loads", "listdir", "walk", "glob"}


def _arbiter_tree() -> ast.Module:
    return ast.parse(Path(arbiter_module.__file__).read_text(encoding="utf-8"))


def test_arbiter_imports_only_the_allow_list():
    modules: set[str] = set()
    for node in ast.walk(_arbiter_tree()):
        if isinstance(node, ast.Import):
            modules |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative imports are not allowed"
            modules.add(node.module or "")
    assert modules <= ALLOWED_IMPORTS, f"unexpected imports: {sorted(modules - ALLOWED_IMPORTS)}"
    # Spelled out, the ones the architecture forbids:
    for banned in ("os", "pathlib", "io", "json", "intake", "vericlaim.intake", "vericlaim.agents", "vericlaim.orchestrator", "vericlaim.llm_arbiter"):
        assert banned not in modules and not any(m.startswith(f"{banned}.") for m in modules)


def test_arbiter_contains_no_file_reading_calls():
    for node in ast.walk(_arbiter_tree()):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                assert node.func.id not in FORBIDDEN_CALLS, node.func.id
            if isinstance(node.func, ast.Attribute):
                assert node.func.attr not in FORBIDDEN_ATTRS, node.func.attr


def test_arbitrate_takes_only_store_and_clauses():
    sig = inspect.signature(arbitrate)
    assert list(sig.parameters) == ["store", "clauses"]
    assert all(p.kind is p.POSITIONAL_OR_KEYWORD and p.default is p.empty for p in sig.parameters.values())
    hints = inspect.get_annotations(arbitrate, eval_str=True)
    assert hints["store"] is EvidenceStore and hints["return"] is Decision


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_arbitrate_runs_with_all_file_access_disabled(n, monkeypatch):
    store = case(n)

    def boom(*a, **k):
        raise AssertionError("file access attempted by the arbiter")

    monkeypatch.setattr(builtins, "open", boom)
    for name in ("read_text", "read_bytes", "open", "iterdir", "glob", "exists"):
        monkeypatch.setattr(pathlib.Path, name, boom)
    assert arbitrate(store, CLAUSES).claim_id == store.claim_id


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_same_decision_from_a_json_store_with_the_raw_data_absent(n, tmp_path):
    original = case(n)
    expected = arbitrate(original, CLAUSES)

    raw_dir = tmp_path / "data"  # the "raw claim folder": created, then removed
    raw_dir.mkdir()
    (raw_dir / "repair-estimate.txt").write_text("Montant total TTC: 9999 EUR", encoding="utf-8")
    (tmp_path / "store.json").write_text(original.model_dump_json(), encoding="utf-8")
    for f in raw_dir.iterdir():
        f.unlink()
    raw_dir.rmdir()
    assert not raw_dir.exists()

    reloaded = EvidenceStore.model_validate_json((tmp_path / "store.json").read_text(encoding="utf-8"))
    clauses = [Clause.model_validate_json(c.model_dump_json()) for c in CLAUSES]
    actual = arbitrate(reloaded, clauses)
    assert actual == expected
    assert actual.model_dump_json() == expected.model_dump_json()


def test_arbitrate_is_pure_and_deterministic():
    store = case(3)
    before = store.model_dump()
    clauses_before = copy.deepcopy([c.model_dump() for c in CLAUSES])
    first = arbitrate(store, CLAUSES)
    second = arbitrate(store, CLAUSES)
    assert first == second
    assert store.model_dump() == before
    assert [c.model_dump() for c in CLAUSES] == clauses_before


# --------------------------------------------------------------------------- #
# The four reference cases
# --------------------------------------------------------------------------- #


def test_case_001_covered_automatic_1550():
    store = case(1)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("covered", "automatic")
    assert d.eligible_amount_eur == 1550.0  # 1850 - 300
    assert {"C-01", "C-05", "ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible"} <= set(d.citations)
    assert d.needs_human_review is False and d.error_states == []
    assert d.fraud_score < 0.15 and store.fraud.risk_level == "low"
    assert d.confidence == pytest.approx((1.0 + 0.99 + 1.0) / 3, abs=1e-4)


def test_case_002_undetermined_human_review_c03():
    store = case(2)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert "C-03" in d.citations and "ev-pdf-missing-estimate" in d.citations
    assert d.eligible_amount_eur is None and d.needs_human_review is True
    assert store.fraud.risk_level == "unknown"
    assert d.reasoning[0].kind == "missing_evidence"
    assert ErrorState.needs_human_review in d.error_states


def test_case_003_undetermined_fraud_review_c01_c04():
    store = case(3)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "fraud_review")
    assert {"C-01", "C-04"} <= set(d.citations)
    signal_evidence = {e for s in store.fraud.signal_details for e in s.evidence_ids}
    assert signal_evidence and signal_evidence <= set(d.citations)
    assert store.fraud.risk_level == "high" and len(d.fraud_signals) >= 3
    assert d.eligible_amount_eur is None and d.needs_human_review is True
    assert d.reasoning[0].kind == "fraud_review"


def test_case_004_not_covered_automatic_amount_zero_c02():
    store = case(4)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("not_covered", "automatic")
    assert d.eligible_amount_eur == 0.0 and d.needs_human_review is False
    assert "C-02" in d.citations and "ev-policy-coverage" in d.citations
    assert "C-04" not in d.citations  # even though the contract agent lists it as applicable
    assert store.fraud.risk_level == "low"


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_reference_decisions_pass_the_citation_validator(n):
    validator = pytest.importorskip("vericlaim.validator")
    store = case(n)
    assert validator.validate_decision(arbitrate(store, CLAUSES), store, CLAUSES) == []


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_wording_is_neutral_and_citations_are_traceable(n):
    store = case(n)
    d = arbitrate(store, CLAUSES)
    assert not ACCUSATION.search(d.explanation)
    for c in d.reasoning:
        assert not ACCUSATION.search(c.statement)
        assert c.citations and set(c.citations) <= set(d.citations)
    valid = store.ids() | (set(store.clause_ids) & {c.clause_id for c in CLAUSES})
    assert d.all_citations() <= valid


# --------------------------------------------------------------------------- #
# Rule priority (first match wins)
# --------------------------------------------------------------------------- #


def test_rule_1_open_error_beats_everything_including_exclusion():
    store = case(4)
    store.add_error("extraction_failed", "image", "boom")
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert ErrorState.extraction_failed in d.error_states and ErrorState.needs_human_review in d.error_states
    assert d.citations  # still traceable


def test_rule_1_integrity_issue_evidence():
    store = case(1)
    store.add(_ev("ev-pdf-integrity-issue", "pdf", "Texte a verifier.", {"integrity_issue": True}))
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert "ev-pdf-integrity-issue" in d.citations


def test_rule_1_intake_validation_evidence():
    store = EvidenceStore(claim_id="CLM-BAD")
    store.add(_ev("ev-intake-validation", "form", "Entree invalide.", {"problems": ["date"]}))
    store.add_error("invalid_input", "intake", "bad date")
    d = arbitrate(store, [])
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert d.citations == ["ev-intake-validation"]
    assert ErrorState.invalid_input in d.error_states


def test_rule_2_exclusion_beats_high_fraud_risk():
    store = case(4)
    store.fraud = FraudAssessment(score=0.9)  # even a "high" score cannot override an exclusion
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route, d.eligible_amount_eur) == ("not_covered", "automatic", 0.0)


def test_rule_2_outside_policy_period_is_not_covered():
    store = run_pipeline(make_store(in_period=False))
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route, d.eligible_amount_eur) == ("not_covered", "automatic", 0.0)
    assert "ev-policy-period" in d.citations
    # The contract agent lists no coverage clause for an out-of-period collision, so none is cited:
    # the arbiter never cites a clause that is not applicable.
    assert not {"C-01", "C-02"} & set(d.citations)


def test_rule_3_high_risk_beats_missing_evidence():
    store = case(1)
    store.add(_ev("ev-pdf-missing-estimate", "pdf", "Aucun devis.", {"missing": True, "low_quality": False}))
    store.fraud = FraudAssessment(score=0.8)
    store.clause_ids = ["C-01", "C-03", "C-04"]
    assert arbitrate(store, CLAUSES).route == "fraud_review"


def test_rule_4_missing_evidence_beats_medium_risk():
    store = case(2)
    store.fraud = FraudAssessment(score=0.4, evidence_insufficient=True)
    d = arbitrate(store, CLAUSES)
    assert d.reasoning[0].kind == "missing_evidence" and "C-03" in d.citations


def test_rule_4_unusable_photo_goes_to_human_review():
    store = make_store(image=None)
    store.add(_ev("ev-image-front-unverified", "image", "Image non verifiable.", {"damage": None, "low_quality": True}, 0.3))
    run_pipeline(store)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert "ev-image-front-unverified" in d.citations and "C-03" in d.citations


def test_rule_5_medium_risk_and_confidence_is_reduced():
    store = case(1)
    store.fraud = FraudAssessment(score=0.4)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    mean = sum(store.get(i).confidence for i in ("ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible")) / 3
    assert d.confidence == pytest.approx(mean * (1 - 0.4), abs=1e-4)


def test_rule_5_ambiguous_consistency():
    store = case(1)
    store.consistency = Consistency(status="ambiguous", issues=["x"], details=[])
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")


def test_rule_5_inconsistent_with_low_risk_is_never_paid_automatically():
    # Declared 1400 vs estimate 1850: a >20 % gap (inconsistent) but not an over-declaration signal.
    store = run_pipeline(make_store(declared=1400))
    assert store.consistency.status == "inconsistent" and store.fraud.risk_level == "low"
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")


def test_rule_5_low_confidence_extraction():
    store = case(1)
    replace_evidence(store, "ev-form-incident-date", confidence=0.2)
    replace_evidence(store, "ev-pdf-estimate-amount", confidence=0.2)
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert (0.2 + 0.2 + 1.0) / 3 < CONFIDENCE_FLOOR


def test_unprocessed_store_defaults_to_human_review():
    store = make_store()  # no consistency / contract / fraud step: fail-safe defaults apply
    d = arbitrate(store, CLAUSES)
    assert d.route == "human_review" and d.decision == "undetermined"


def test_covered_requires_c01_to_be_applicable():
    store = case(1)
    store.clause_ids = []
    d = arbitrate(store, CLAUSES)
    assert (d.decision, d.route) == ("undetermined", "human_review")


# --------------------------------------------------------------------------- #
# Amount, clauses, confidence
# --------------------------------------------------------------------------- #


def test_eligible_amount_never_negative():
    d = arbitrate(run_pipeline(make_store(declared=200, estimate=200, deductible=300)), CLAUSES)
    assert d.decision == "covered" and d.eligible_amount_eur == 0.0


def test_no_deductible_means_full_amount_and_no_c05():
    d = arbitrate(run_pipeline(make_store(deductible=None)), CLAUSES)
    assert d.decision == "covered" and d.eligible_amount_eur == 1850.0
    assert "C-05" not in d.citations and "ev-policy-deductible" not in d.citations


def test_only_applicable_and_loaded_clauses_are_cited():
    store = case(1)
    d = arbitrate(store, [c for c in CLAUSES if c.clause_id != "C-05"])  # C-05 not loaded
    assert "C-05" not in d.citations and "C-01" in d.citations
    store.clause_ids = ["C-01"]  # C-05 loaded but not applicable
    assert "C-05" not in arbitrate(store, CLAUSES).citations


def test_confidence_is_derived_from_cited_evidence_not_constant():
    store = case(1)
    base = arbitrate(store, CLAUSES).confidence
    replace_evidence(store, "ev-pdf-estimate-amount", confidence=0.70)
    lowered = arbitrate(store, CLAUSES)
    assert lowered.decision == "covered"
    assert lowered.confidence == pytest.approx((1.0 + 0.70 + 1.0) / 3, abs=1e-4)
    assert lowered.confidence < base


# --------------------------------------------------------------------------- #
# LLM wrapper (fake completion, no network)
# --------------------------------------------------------------------------- #

CFG = LLMConfig(model="fake/model", api_key="sk-test-secret")


def reply(text: str, prompt: int = 10, completion: int = 5) -> dict:
    return {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}


class FakeCompletion:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def as_json(decision: Decision, **update) -> str:
    return decision.model_copy(update=update).model_dump_json()


def test_llm_decision_accepted_when_it_matches_the_rules():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    fake = FakeCompletion(reply(as_json(rules)))
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=fake)
    assert run.source == "llm" and run.fallback_reason is None and run.attempts == 1
    assert run.decision == rules
    assert (run.prompt_tokens, run.completion_tokens, run.model) == (10, 5, "fake/model")
    assert run.latency_s >= 0


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_llm_echoing_the_rules_passes_every_check_on_all_reference_cases(n):
    store = case(n)
    rules = arbitrate(store, CLAUSES)
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(as_json(rules))))
    assert run.source == "llm", run.violations


def test_llm_may_be_stricter_automatic_to_human_review():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    stricter = rules.model_copy(
        update={
            "decision": "undetermined",
            "route": "human_review",
            "eligible_amount_eur": None,
            "needs_human_review": True,
            "confidence": 0.7,
            "explanation": "Un element de la description merite une verification par un gestionnaire.",
            "citations": ["ev-form-description"],
            "reasoning": [Conclusion(kind="human_review", statement="Description a verifier.", citations=["ev-form-description"])],
        }
    )
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(stricter.model_dump_json())))
    assert run.source == "llm", run.violations
    assert run.decision.route == "human_review"


def test_llm_cannot_be_looser_than_the_rules():
    store = case(2)  # rules: undetermined / human_review (missing estimate)
    rules = arbitrate(store, CLAUSES)
    looser = rules.model_copy(
        update={
            "decision": "covered",
            "route": "automatic",
            "eligible_amount_eur": 3700.0,
            "needs_human_review": False,
            "confidence": 0.95,
            "citations": ["C-01", "ev-form-incident-date"],
            "reasoning": [Conclusion(kind="covered", statement="Couvert.", citations=["C-01", "ev-form-incident-date"])],
        }
    )
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(looser.model_dump_json())))
    assert run.source == "rules" and run.fallback_reason == "llm_decision_rejected"
    assert any(v.startswith("guardrail") for v in run.violations)
    # The model's "covered" also cites C-01, which is not applicable on this claim, so the validator
    # flags it as well and citation_invalid is added. Everything else must be the rule engine's decision.
    assert ErrorState.citation_invalid in run.decision.error_states
    assert run.decision.model_dump(exclude={"error_states"}) == rules.model_dump(exclude={"error_states"})


def test_llm_cannot_invent_a_fraud_review():
    store = case(2)
    rules = arbitrate(store, CLAUSES)
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(as_json(rules, route="fraud_review"))))
    assert run.source == "rules" and any("fraud_review" in v for v in run.violations)


def test_llm_cannot_change_an_automatic_payout():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(as_json(rules, eligible_amount_eur=9999.0))))
    assert run.source == "rules" and any("amount" in v for v in run.violations)
    assert run.decision.eligible_amount_eur == 1550.0


def test_invented_citation_is_rejected_with_citation_invalid():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    bad = rules.model_copy(
        update={
            "citations": [*rules.citations, "ev-made-up"],
            "reasoning": [Conclusion(kind="covered", statement="Couvert.", citations=[*rules.citations, "ev-made-up"])],
        }
    )
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(bad.model_dump_json())))
    assert run.source == "rules" and run.fallback_reason == "llm_decision_rejected"
    assert any("ev-made-up" in v for v in run.violations)
    assert ErrorState.citation_invalid in run.decision.error_states
    assert run.decision.route == rules.route and run.decision.citations == rules.citations


def test_non_applicable_clause_citation_is_rejected():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    cites = [*rules.citations, "C-02"]  # C-02 exists in the contract but does not apply to this claim
    bad = rules.model_copy(update={"citations": cites, "reasoning": [Conclusion(kind="covered", statement="Couvert.", citations=cites)]})
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(bad.model_dump_json())))
    assert run.source == "rules" and ErrorState.citation_invalid in run.decision.error_states


def test_accusatory_wording_is_rejected():
    store = case(3)
    rules = arbitrate(store, CLAUSES)
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(as_json(rules, explanation="Fraude probable de l'assure."))))
    assert run.source == "rules" and any(v.startswith("wording") for v in run.violations)


def test_facts_are_copied_from_the_rules_not_the_model():
    store = case(3)
    rules = arbitrate(store, CLAUSES)
    tampered = as_json(rules, claim_id="OTHER", fraud_score=0.0, fraud_signals=[])
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(tampered)))
    assert run.source == "llm"
    assert run.decision.claim_id == rules.claim_id
    assert run.decision.fraud_score == rules.fraud_score and run.decision.fraud_signals == rules.fraud_signals


def test_invalid_json_is_retried_twice_then_accepted():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    fake = FakeCompletion(reply("not json at all"), reply('{"decision": "maybe"}'), reply(as_json(rules)))
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=fake)
    assert run.source == "llm" and run.attempts == 3 and len(fake.calls) == 3
    assert run.prompt_tokens == 30 and run.completion_tokens == 15  # usage accumulated over attempts
    assert len(fake.calls[2]["messages"]) == len(fake.calls[0]["messages"]) + 4  # error feedback shown to the model


def test_invalid_json_three_times_falls_back_to_the_rules():
    store = case(1)
    fake = FakeCompletion(reply("nope"), reply("nope"), reply("nope"))
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=fake)
    assert run.source == "rules" and run.fallback_reason == "invalid_output_after_retries" and run.attempts == 3
    assert run.decision == arbitrate(store, CLAUSES)


def test_json_in_a_markdown_fence_is_accepted():
    store = case(1)
    rules = arbitrate(store, CLAUSES)
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(reply(f"```json\n{rules.model_dump_json()}\n```")))
    assert run.source == "llm"


def test_provider_errors_never_crash_the_pipeline_or_leak_details():
    store = case(1)
    run = llm_arbitrate(store, CLAUSES, config=CFG, completion=FakeCompletion(RuntimeError("401 key sk-test-secret rejected")))
    assert run.source == "rules" and run.fallback_reason == "llm_error:RuntimeError" and run.attempts == 1
    assert "sk-test-secret" not in repr(run)
    assert run.decision == arbitrate(store, CLAUSES)


def test_not_configured_means_rules_only_and_no_call(monkeypatch):
    monkeypatch.setattr(LLMConfig, "from_env", classmethod(lambda cls, *a, **k: None))
    fake = FakeCompletion()
    run = llm_arbitrate(case(1), CLAUSES, completion=fake)
    assert run.source == "rules" and run.fallback_reason == "llm_not_configured" and fake.calls == []


def test_prompt_contains_only_store_clauses_and_schema():
    store = case(1)
    system, user = build_messages(store, CLAUSES)
    assert system["role"] == "system" and user["role"] == "user"
    payload = json.loads(user["content"])
    assert set(payload) == {"store", "clauses", "allowed_citation_ids", "output_schema"}
    assert payload["store"] == json.loads(store.model_dump_json())
    assert [c["clause_id"] for c in payload["clauses"]] == [c.clause_id for c in CLAUSES]
    assert payload["output_schema"] == Decision.model_json_schema()
    assert set(payload["allowed_citation_ids"]) == store.ids() | set(store.clause_ids)
    text = user["content"]
    assert "claim.json" not in text and "/mnt" not in text and "uploads" not in text


def test_litellm_is_called_with_the_expected_arguments(monkeypatch):
    seen: dict = {}

    class StubLiteLLM:
        @staticmethod
        def completion(**kwargs):
            seen.update(kwargs)
            return reply(as_json(arbitrate(case(1), CLAUSES)))

        @staticmethod
        def completion_cost(completion_response):
            return 0.0012

    monkeypatch.setitem(sys.modules, "litellm", StubLiteLLM)
    cfg = LLMConfig(model="gemini/some-model", api_key="sk-test-secret", api_base="http://localhost:11434", timeout_s=30)
    run = llm_arbitrate(case(1), CLAUSES, config=cfg)
    assert run.source == "llm" and run.cost_usd == pytest.approx(0.0012)
    assert seen["model"] == "gemini/some-model" and seen["api_key"] == "sk-test-secret"
    assert seen["api_base"] == "http://localhost:11434" and seen["timeout"] == 30
    assert seen["temperature"] == 0 and seen["num_retries"] == 0
    assert seen["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in seen["messages"]] == ["system", "user"]


def test_json_mode_can_be_switched_off(monkeypatch):
    fake = FakeCompletion(reply(as_json(arbitrate(case(1), CLAUSES))))
    llm_arbitrate(case(1), CLAUSES, config=LLMConfig(model="ollama/x", json_mode=False), completion=fake)
    assert "response_format" not in fake.calls[0] and "api_key" not in fake.calls[0]


def test_config_from_env_mapping():
    assert LLMConfig.from_env({}) is None
    assert LLMConfig.from_env({"LLM_MODEL": "   "}) is None
    cfg = LLMConfig.from_env({"LLM_MODEL": "groq/x", "LLM_API_KEY": "sk-secret", "LLM_TIMEOUT_S": "12", "LLM_JSON_MODE": "0"})
    assert cfg == LLMConfig(model="groq/x", api_key="sk-secret", timeout_s=12.0, json_mode=False)
    assert "sk-secret" not in repr(cfg) and "sk-secret" not in str(cfg)
    assert LLMConfig.from_env({"LLM_MODEL": "ollama/x", "LLM_TIMEOUT_S": "abc"}).timeout_s == 60.0
    assert LLMConfig.from_env({"LLM_MODEL": "ollama/x"}).api_key is None


def test_importing_the_wrapper_does_not_import_litellm():
    code = "import sys, vericlaim.llm_arbiter; sys.exit(1 if 'litellm' in sys.modules else 0)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr