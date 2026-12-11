from vericlaim.letter import draft_letter
from vericlaim.pipeline import process_claim


def letter(cid, env):
    d, store = process_claim(env["claims"][cid], env["policies"], env["clauses"], env["ds"])
    return draft_letter(d, store, env["clauses"]), d


def customer_part(text):
    return text.split("---")[0]


def test_covered_letter_has_amount_and_clauses(env):
    t, _ = letter("CLM-SYN-001", env)
    assert "1550 EUR" in t and "C-01" in t and "C-05" in t and "PROJET" in t


def test_fraud_review_letter_never_accuses(env):
    t, _ = letter("CLM-SYN-003", env)
    assert "fraud" not in customer_part(t).lower()
    assert "Aucune decision defavorable" in t
    assert "indice de tri, jamais une preuve" in t  # internal note carries the caveat


def test_human_review_letter_lists_missing_items(env):
    t, _ = letter("CLM-SYN-002", env)
    assert "ev-missing-estimate" in t


def test_not_covered_letter_cites_exclusion(env):
    t, _ = letter("CLM-SYN-004", env)
    assert "C-02" in t and "contester" in t
