"""Citation audit tooling (eval/citation_audit.py): clause parsing, fixed selection and the summary."""

from __future__ import annotations

import csv

from eval.citation_audit import COLUMNS, QUOTA, clauses, select, summarise


def test_contract_clauses_are_parsed():
    text = clauses()
    assert {"C-01", "C-02", "C-03", "C-04", "C-05"} <= set(text)
    assert text["C-04"].startswith("Fraud review:")


def test_selection_is_fixed_and_one_per_group():
    labels = [{"claim_id": f"X-{i:03d}", "scenario": f"s{i % 7}", "perturbation": None} for i in range(40)]
    a = select("dev", labels, {lab["claim_id"] for lab in labels})
    b = select("dev", labels, {lab["claim_id"] for lab in labels})
    assert a == b and len(a) == QUOTA["dev"]
    assert len({lab["scenario"] for lab in a}) == len(a)


def test_summary_counts_grades_and_disagreements(tmp_path):
    path = tmp_path / "sheet.csv"
    grades = [("yes", "yes"), ("partly", "yes"), ("no", "no"), ("", "yes")]
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for i, (a, b) in enumerate(grades, 1):
            w.writerow({"row": i, "claim_id": f"C-{i}", "support_A": a, "support_B": b})
    s = summarise(path)
    assert s["A"]["filled"] == 3 and s["B"]["filled"] == 4
    assert s["agreement"] == round(2 / 3, 4) and s["disagreements"] == ["2"]
