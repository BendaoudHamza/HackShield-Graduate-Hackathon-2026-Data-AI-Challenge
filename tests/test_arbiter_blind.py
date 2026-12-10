"""Blindness tests: decisions must not depend on raw attachments."""

import shutil

import pytest
from support import build_store

from vericlaim.agents.consistency import audit_store
from vericlaim.config import Settings
from vericlaim.decision.arbiter import Arbiter
from vericlaim.decision.brief import ArbiterBrief, build_brief
from vericlaim.decision.rules import deterministic_proposal, evaluate_rules
from vericlaim.fraud.aggregator import assess_fraud
from vericlaim.ingest.loader import load_claim_folder
from vericlaim.llm import LLMClient, LLMUnavailable
from vericlaim.reasoning.citation_validator import CitationValidator
from vericlaim.reasoning.clauses import load_clause_registry


def _brief_for(claim_dir, synthetic_dir):
    folder = load_claim_folder(claim_dir)
    store = build_store(folder)
    registry = load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )
    audit = audit_store(store)
    fraud = assess_fraud(store, folder.policy)
    brief = build_brief(store, registry, folder.policy, audit, fraud)
    return store, registry, brief


def test_decision_survives_deletion_of_all_raw_files(
    tmp_path, sample_claim_dir, synthetic_dir
):
    claim_dir = tmp_path / "claim"
    shutil.copytree(sample_claim_dir, claim_dir)
    _store, _registry, brief = _brief_for(claim_dir, synthetic_dir)
    before = evaluate_rules(brief)

    for item in claim_dir.iterdir():
        if item.is_file():
            item.unlink()
    claim_dir.rmdir()

    restored = ArbiterBrief.model_validate_json(brief.model_dump_json())
    after = evaluate_rules(restored)

    assert after.decision == before.decision
    assert after.route == before.route
    assert after.citations == before.citations
    assert after.eligible_amount_eur == before.eligible_amount_eur


def test_deterministic_citations_pass_the_validator(
    sample_claim_dir, synthetic_dir
):
    store, registry, brief = _brief_for(sample_claim_dir, synthetic_dir)
    proposal = deterministic_proposal(brief)

    check = CitationValidator(store, registry).validate(
        proposal.citations,
        proposal.explanation,
        min_clauses=1,
    )

    assert check.valid, [issue.message for issue in check.issues]


def test_missing_provider_leaves_rules_in_charge(sample_claim_dir, synthetic_dir):
    store, registry, brief = _brief_for(sample_claim_dir, synthetic_dir)
    validator = CitationValidator(store, registry)
    arbiter = Arbiter(LLMClient(Settings(llm_api_key="", llm_model="")))

    with pytest.raises(LLMUnavailable):
        arbiter.propose(brief, validator)

    proposal = deterministic_proposal(brief)
    assert proposal.decision.value == "covered"
    assert proposal.eligible_amount_eur == 1550.0


def test_brief_carries_no_filesystem_paths(tmp_path, sample_claim_dir, synthetic_dir):
    claim_dir = tmp_path / "claim"
    shutil.copytree(sample_claim_dir, claim_dir)
    _store, _registry, brief = _brief_for(claim_dir, synthetic_dir)

    payload = brief.model_dump_json()

    assert str(claim_dir) not in payload
    assert str(sample_claim_dir) not in payload
