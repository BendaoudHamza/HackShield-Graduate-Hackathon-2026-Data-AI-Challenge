"""Citation validator: fake citations are rejected, regenerations counted, review forced."""

from collections.abc import Callable

import pytest

from vericlaim.arbiter import decide
from vericlaim.config import SYNTHETIC_CLAIMS
from vericlaim.contract import load_contract
from vericlaim.models import Clause, Decision, EvidenceStore
from vericlaim.orchestrator import run_claim
from vericlaim.validator import MAX_REGENERATIONS, check_citations, validate_decision

FAKE = "ev-does-not-exist"


@pytest.fixture(scope="module")
def store() -> EvidenceStore:
    return run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", out_root=None).store


@pytest.fixture(scope="module")
def clauses() -> dict[str, Clause]:
    return load_contract().as_dict()


def _with_citation(extra: str) -> Callable[[EvidenceStore, dict[str, Clause]], Decision]:
    def arbiter(store: EvidenceStore, clauses: dict[str, Clause]) -> Decision:
        d = decide(store, clauses)
        return d.model_copy(update={"citations": [*d.citations, extra]})

    return arbiter


def test_fake_citation_is_rejected(store: EvidenceStore, clauses: dict[str, Clause]) -> None:
    bad = _with_citation(FAKE)(store, clauses)
    report = check_citations(bad, store, set(clauses))
    assert not report.valid
    assert report.unknown_evidence == [FAKE]


def test_unknown_clause_is_rejected(store: EvidenceStore, clauses: dict[str, Clause]) -> None:
    report = check_citations(_with_citation("C-99")(store, clauses), store, set(clauses))
    assert report.unknown_clauses == ["C-99"]


def test_missing_required_clause_is_rejected(store: EvidenceStore, clauses: dict[str, Clause]) -> None:
    d = decide(store, clauses)
    stripped = d.model_copy(update={"citations": [c for c in d.citations if c != "C-05"]})
    assert check_citations(stripped, store, set(clauses)).missing_required == ["C-05"]


def test_persistent_fake_citation_forces_human_review(
    store: EvidenceStore, clauses: dict[str, Clause]
) -> None:
    outcome = validate_decision(store, clauses, arbiter=_with_citation(FAKE))
    assert outcome.regenerations == MAX_REGENERATIONS
    assert outcome.forced_review
    d = outcome.decision
    assert (d.decision, d.route, d.rule_fired) == ("undetermined", "human_review", "citation_invalid")
    assert "citation_invalid" in d.error_states
    assert FAKE not in d.citations
    assert check_citations(d, store, set(clauses)).valid  # the forced decision itself is valid
    assert sum(not r.valid for r in outcome.reports) == MAX_REGENERATIONS + 1


def test_regeneration_can_fix_the_draft(store: EvidenceStore, clauses: dict[str, Clause]) -> None:
    calls = {"n": 0}

    def flaky(s: EvidenceStore, c: dict[str, Clause]) -> Decision:
        calls["n"] += 1
        return _with_citation(FAKE)(s, c) if calls["n"] == 1 else decide(s, c)

    outcome = validate_decision(store, clauses, arbiter=flaky)
    assert outcome.regenerations == 1
    assert not outcome.forced_review
    assert outcome.decision.route == "automatic"
    assert outcome.decision.eligible_amount_eur == 1550


def test_valid_draft_needs_no_regeneration(store: EvidenceStore, clauses: dict[str, Clause]) -> None:
    outcome = validate_decision(store, clauses, draft=decide(store, clauses))
    assert outcome.regenerations == 0 and not outcome.forced_review


def _boom(*_args: object, **_kwargs: object) -> Decision:
    raise RuntimeError("simulated bug")


def test_arbiter_crash_is_not_hidden_by_a_regeneration(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed arbiter ends in its own human-review fallback; the validator must not re-decide."""
    import vericlaim.orchestrator as orchestrator

    monkeypatch.setattr(orchestrator, "decide", _boom)
    res = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", out_root=None)
    d = res.decision
    assert (d.decision, d.route, d.rule_fired) == ("undetermined", "human_review", "arbiter_failed")
    assert "simulated bug" in d.explanation
    assert "needs_human_review" in d.error_states
    assert res.trace["validation"]["regenerations"] == 0
    assert res.trace["validation"]["reports"][-1]["valid"]


def test_validator_crash_strips_citations_and_routes_to_review(monkeypatch: pytest.MonkeyPatch) -> None:
    import vericlaim.orchestrator as orchestrator

    monkeypatch.setattr(orchestrator, "validate_decision", _boom)
    d = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", out_root=None).decision
    assert (d.route, d.rule_fired, d.citations) == ("human_review", "citation_invalid", [])
    assert "citation_invalid" in d.error_states
