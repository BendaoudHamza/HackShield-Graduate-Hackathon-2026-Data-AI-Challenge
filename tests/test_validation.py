import asyncio
import json
from pathlib import Path

import pytest

from vericlaim.orchestrator import process_claim


DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic-dataset"


@pytest.mark.parametrize("field,value", [
    ("policy.deductible_eur", None),
    ("claim.attachments", None),
    ("claim.attachments", [42]),
    ("claim.estimated_amount_eur", -10),
    ("claim.incident", None),
    ("incident.date", "2026-02-30"),
    ("incident.type", "theft"),
    ("policy.effective_to", "2025-01-01"),
])
def test_invalid_input_goes_to_review_before_extraction(field, value, monkeypatch):
    monkeypatch.setenv("VERICLAIM_MOCK", "1")
    claim = json.loads((DATA / "claims.json").read_text())[0]
    policy = json.loads((DATA / "policies.json").read_text())[0]
    section, key = field.split(".")
    record = {"claim": claim, "policy": policy, "incident": claim["incident"]}[section]
    if key == "deductible_eur":
        del record[key]
    else:
        record[key] = value

    result = asyncio.run(process_claim(claim, policy, DATA))

    assert result.status == "invalid_input"
    assert result.decision.route == "human_review"
    assert result.decision.decision == "undetermined"
    assert result.decision.eligible_amount_eur is None
    assert result.errors and result.evidence_store["evidences"] == []
