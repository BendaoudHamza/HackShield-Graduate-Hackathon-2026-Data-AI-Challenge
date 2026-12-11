"""Step 2: contract RAG, citation support check, contradiction matrix."""
import pytest

from vericlaim.arbiter import decide
from vericlaim.contract import Clause, ClauseIndex
from vericlaim.pipeline import process_claim
from vericlaim.retrieval import build_query, retrieve
from vericlaim.schemas import Decision

REQUIRED = {"CLM-SYN-001": {"C-01", "C-05"}, "CLM-SYN-002": {"C-03"},
            "CLM-SYN-003": {"C-01", "C-04"}, "CLM-SYN-004": {"C-02"}}


def run(cid, env, **kw):
    return process_claim(env["claims"][cid], env["policies"], env["clauses"], env["ds"], **kw)


@pytest.mark.parametrize("cid", sorted(REQUIRED))
def test_retrieval_finds_required_clauses(cid, env):
    d, store = run(cid, env)
    assert REQUIRED[cid] <= store.clause_ids()
    assert REQUIRED[cid] <= set(d.citations)
    assert all(h.score > 0 for h in store.clauses)


def test_retrieval_is_deterministic(env):
    _, store = run("CLM-SYN-001", env)
    assert retrieve(store, env["clauses"]) == retrieve(store, env["clauses"]) == store.clauses
    assert "deductible" in build_query(store)


def test_clause_not_retrieved_cannot_be_cited(env):
    """Contract without C-05: the arbiter wants it, nothing backs it -> rejected, never invented."""
    partial = ClauseIndex([c for c in env["clauses"].all() if c.clause_id != "C-05"])
    d, _ = process_claim(env["claims"]["CLM-SYN-001"], env["policies"], partial, env["ds"])
    assert d.status == "citation_invalid" and d.route == "human_review" and "C-05" in d.errors[0]


def test_citation_that_does_not_support_conclusion_is_rejected(env):
    """Arbiter cites only existing clauses but ones that do not back a fraud review -> rejected."""
    def sloppy(store, clauses):
        d = decide(store, clauses)
        d.citations = [c for c in d.citations if c != "C-04"]  # drop the fraud-review clause
        return d

    d, _ = run("CLM-SYN-003", env, arbiter=sloppy)
    assert d.status == "citation_invalid" and "ne soutiennent pas" in d.errors[0]


def test_all_citations_valid_and_supported_rate(env):
    for cid in REQUIRED:
        d, store = run(cid, env)
        assert d.status != "citation_invalid"
        assert set(d.citations) <= store.ids() | store.clause_ids()


def cells(store):
    return {(c.pair, c.check): c.status for c in store.matrix}


def test_matrix_case3_two_conflicts(env):
    _, store = run("CLM-SYN-003", env)
    m = cells(store)
    assert m[("form x estimate", "date")] == "CONFLICT" and m[("form x estimate", "amount")] == "CONFLICT"
    assert sum(s == "CONFLICT" for s in m.values()) == 2


def test_matrix_case2_unknown_when_estimate_missing(env):
    _, store = run("CLM-SYN-002", env)
    m = cells(store)
    assert m[("form x estimate", "date")] == "UNKNOWN" and m[("form x estimate", "amount")] == "UNKNOWN"


def test_matrix_case1_clean_and_case4_excluded(env):
    _, s1 = run("CLM-SYN-001", env)
    assert all(c.status in {"OK", "UNKNOWN"} for c in s1.matrix) and not any(c.status == "CONFLICT" for c in s1.matrix)
    _, s4 = run("CLM-SYN-004", env)
    assert cells(s4)[("form x policy", "coverage")] == "EXCLUDED"


def test_decision_still_roundtrips(env):
    d, _ = run("CLM-SYN-001", env)
    assert Decision.model_validate_json(d.model_dump_json()) == d
