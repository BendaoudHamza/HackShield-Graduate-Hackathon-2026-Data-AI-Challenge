"""The general conditions: splitting a Markdown contract into clauses, and storing each version once."""

from __future__ import annotations

import pytest

from conftest import DATASET, needs_postgres
from vericlaim.clauses import parse_contract

CONTRACT = DATASET / "contracts" / "auto-policy-synthetic.md"


def test_the_synthetic_contract_has_five_clauses_with_their_exact_text():
    """C-01 to C-05, in order, with the titles of the headings and the paragraphs under them, word for word."""
    title, clauses = parse_contract(CONTRACT.read_text(encoding="utf-8"))
    assert title == "Synthetic Auto Policy"
    assert [c.clause_id for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert clauses[0].title == "Collision damage"
    assert clauses[2].text == ("The claimant must provide a description of the incident and reasonable evidence of "
                               "the damage. Missing evidence does not prove fraud; it requires human review.")
    assert clauses[4].title == "Deductible"


def test_a_clause_keeps_every_paragraph_until_the_next_heading():
    """Two paragraphs under one heading stay in the same clause, separated by a blank line."""
    _, clauses = parse_contract("# Policy\n\n## Clause C-01 - Theft\n\nFirst part.\n\nSecond part.\n\n"
                                "## Clause C-02 - Glass\n\nGlass text.\n")
    assert clauses[0].text == "First part.\n\nSecond part."
    assert clauses[1].text == "Glass text."


def test_a_contract_without_clauses_is_refused():
    """A file with no '## Clause <id> - <title>' heading is not a contract."""
    with pytest.raises(ValueError, match="no clause"):
        parse_contract("# Notes\n\nNothing here.\n")


def test_a_repeated_clause_id_is_refused():
    """Two clauses with the same id would make a citation ambiguous."""
    with pytest.raises(ValueError, match="C-01"):
        parse_contract("## Clause C-01 - A\n\nOne.\n\n## Clause C-01 - B\n\nTwo.\n")


def test_a_clause_without_text_is_refused():
    """A heading with nothing under it cannot be quoted."""
    with pytest.raises(ValueError, match="C-02"):
        parse_contract("## Clause C-01 - A\n\nOne.\n\n## Clause C-02 - B\n\n")


@needs_postgres
def test_version_1_is_loaded_with_the_dataset_and_only_once(loaded):
    """vericlaim-load stores the synthetic contract as version 1; loading again does not add a version 2."""
    from conftest import query
    from vericlaim.config import get_settings
    from vericlaim.db import new_session
    from vericlaim.store import load_dataset

    with new_session() as session:
        load_dataset(session, get_settings())
    assert query("select version, title, source_name from contract_versions") == [
        (1, "Synthetic Auto Policy", "auto-policy-synthetic.md")]
    rows = query("select clause_id, title from clauses where version = 1 order by position")
    assert rows == [("C-01", "Collision damage"), ("C-02", "Mechanical failure"), ("C-03", "Evidence requirement"),
                    ("C-04", "Fraud review"), ("C-05", "Deductible")]
