"""Contract parsing, lookup and BM25 retrieval."""

from pathlib import Path

import pytest

from vericlaim.contract import Contract, ContractError, all_clause_ids, get_clause, load_contract, retrieve

EXPECTED_TITLES = {
    "C-01": "Collision damage",
    "C-02": "Mechanical failure",
    "C-03": "Evidence requirement",
    "C-04": "Fraud review",
    "C-05": "Deductible",
}


def test_exactly_five_clauses_with_titles() -> None:
    assert all_clause_ids() == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    for clause_id, title in EXPECTED_TITLES.items():
        assert get_clause(clause_id).title == title


def test_clause_text_is_parsed() -> None:
    assert get_clause("C-05").text.startswith("When a covered claim is accepted")
    assert "## Clause" not in get_clause("C-04").text


def test_unknown_clause_raises() -> None:
    with pytest.raises(KeyError):
        get_clause("C-99")
    assert not load_contract().has_clause("C-99")


def test_retrieve_mechanical_failure_ranks_c02_first() -> None:
    hits = retrieve("engine mechanical failure")
    assert hits[0].clause.clause_id == "C-02"
    assert len(hits) == 3


@pytest.mark.parametrize(
    ("query", "expected"),
    [("deductible subtracted from repair amount", "C-05"), ("missing evidence of the damage", "C-03")],
)
def test_retrieve_other_queries(query: str, expected: str) -> None:
    assert retrieve(query, k=1)[0].clause.clause_id == expected


def test_retrieve_empty_query() -> None:
    assert retrieve("the of and") == []


def test_clause_evidences() -> None:
    evs = load_contract().to_evidences()
    assert [e.evidence_id for e in evs] == [f"ev-contract-c-0{i}" for i in range(1, 6)]
    assert all(e.source_type == "contract" and e.confidence == 1.0 for e in evs)
    assert evs[1].claim.startswith("Clause C-02 (Mechanical failure): Mechanical failure without")
    assert "`" not in evs[1].claim
    assert evs[0].source_ref == "auto-policy-synthetic.md#C-01"


def test_contract_without_clauses_raises(tmp_path: Path) -> None:
    empty = tmp_path / "empty.md"
    empty.write_text("# Nothing here\n", encoding="utf-8")
    with pytest.raises(ContractError):
        Contract.load(empty)
