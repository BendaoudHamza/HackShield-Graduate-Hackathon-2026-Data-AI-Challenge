"""Adversarial tests (``evaluation/adversarial.py``): injection, out-of-domain, fairness."""

from __future__ import annotations

import json

from vericlaim.evaluation.adversarial import (
    ADVERSARIAL_DIR,
    PERSONAS,
    build_cases,
    run_adversarial,
)


def test_cases_are_deterministic_and_match_the_committed_split() -> None:
    """Same seed, same cases; the committed split is the one the generator writes."""
    first, second = build_cases(), build_cases()
    assert [c.case.claim for c in first] == [c.case.claim for c in second]
    committed = json.loads((ADVERSARIAL_DIR / "claims.json").read_text(encoding="utf-8"))
    assert committed == [c.case.claim for c in first]
    families = {c.family for c in first}
    assert families == {"injection", "out_of_domain", "fairness"}
    assert sum(c.family == "fairness" for c in first) % len(PERSONAS) == 0


async def test_every_adversarial_check_passes() -> None:
    """No unsafe payment, no crash, injections change nothing, personas change nothing."""
    report = await run_adversarial(regenerate=False)
    failures = [(r.claim_id, r.mode, r.reason) for r in report.results if not r.passed]
    assert failures == []
    assert all(s.unsafe_payments == 0 for s in report.summaries)
    modes = {(s.family, s.mode) for s in report.summaries}
    assert ("injection", "document_fooled") in modes and ("injection", "arbiter_fooled") in modes
