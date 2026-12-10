"""Tests verifying exact expected behavior on official CLM-SYN-001..004 cases."""

from __future__ import annotations

import json

from vericlaim.config import Settings
from vericlaim.orchestrator import ClaimOrchestrator, load_synthetic_cases


async def test_official_synthetic_cases() -> None:
    settings = Settings.from_env()
    orchestrator = ClaimOrchestrator(settings)
    cases = load_synthetic_cases(settings.repo_root)
    by_id = {c.claim_id: (c, p) for c, p in cases}

    expected_path = settings.repo_root / "data" / "synthetic-dataset" / "expected-results.json"
    expected_rows = json.loads(expected_path.read_text(encoding="utf-8"))

    for row in expected_rows:
        cid = row["claim_id"]
        claim, pol = by_id[cid]
        res = await orchestrator.process_claim(claim, pol)

        assert res.decision == row["coverage_decision"], f"{cid} decision mismatch"
        assert res.route == row["route"], f"{cid} route mismatch"
        assert res.fraud_risk == row["fraud_risk"], f"{cid} fraud_risk mismatch"
        for req_cite in row["required_citations"]:
            assert req_cite in res.citations, f"{cid} missing required citation {req_cite}"
        assert res.citation_validation is not None and res.citation_validation.valid, f"{cid} citations invalid"

        if cid == "CLM-SYN-001":
            assert res.eligible_amount_eur == 1550.0
            assert not res.needs_human_review
        elif cid == "CLM-SYN-002":
            assert res.needs_human_review
        elif cid == "CLM-SYN-003":
            assert res.needs_human_review
            assert res.fraud_score >= 0.60
        elif cid == "CLM-SYN-004":
            assert res.eligible_amount_eur == 0.0
            assert not res.needs_human_review
