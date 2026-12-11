"""The document test set (doc_testset.py) after spec 004 added optional facts to its builders: the seed-7 documents
keep their committed answers, and come out byte for byte the same on every run.
"""

from __future__ import annotations

import json
from datetime import date

from conftest import REPO
from vericlaim import doc_testset


def test_seed_7_keeps_its_committed_answers_and_the_same_bytes():
    """AC11."""
    first, second = doc_testset.build_cases(7), doc_testset.build_cases(7)
    committed = json.loads((REPO / "data" / "test-documents" / "generated" / "truth.json").read_text(encoding="utf-8"))
    assert {c.name: c.truth for c in first if c.name in committed} == {n: v["truth"] for n, v in committed.items()}
    assert [c.name for c, d in zip(first, second, strict=True) if c.content != d.content] == []


def test_an_estimate_can_fix_the_facts_of_a_claim():
    import random

    _, truth = doc_testset.french_estimate(random.Random(1), zone="avant droit", doc_date=date(2026, 11, 20),
                                           incident=date(2026, 11, 17), total_incl_tax=1850.0, plate="AB-123-CD",
                                           currency="USD")
    assert (truth["damage_zone"], truth["document_date"], truth["incident_date"], truth["total_incl_tax"],
            truth["vehicle_plate"], truth["currency"]) == ("avant droit", "2026-11-20", "2026-11-17", 1850.0,
                                                           "AB-123-CD", "USD")
    assert round(truth["total_excl_tax"] + truth["vat"], 2) == 1850.0
