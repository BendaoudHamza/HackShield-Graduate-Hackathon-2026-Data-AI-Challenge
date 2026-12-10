"""Perturbations of CLM-SYN-001 on tmp_path copies (repo data is never touched)."""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from vericlaim.orchestrator import run_claim

CID = "CLM-SYN-001"
ESTIMATE = "../sample-claim/repair-estimate.txt"


def _edit_claim(dataset: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    claims_file = dataset / "claims.json"
    claims = json.loads(claims_file.read_text(encoding="utf-8"))
    change(next(c for c in claims if c["claim_id"] == CID))
    claims_file.write_text(json.dumps(claims), encoding="utf-8")
    return claims_file


def test_unperturbed_copy_is_covered(synthetic_copy: Path, tmp_path: Path) -> None:
    d = run_claim(synthetic_copy / "claims.json", claim_id=CID, out_root=tmp_path / "out").decision
    assert (d.decision, d.route, d.eligible_amount_eur) == ("covered", "automatic", 1550)


def test_estimate_removed_from_claim(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = _edit_claim(synthetic_copy, lambda c: c["attachments"].remove(ESTIMATE))
    d = run_claim(claims, claim_id=CID, out_root=tmp_path / "out").decision
    assert (d.decision, d.route, d.fraud_risk) == ("undetermined", "human_review", "unknown")
    assert d.rule_fired == "R4_missing_evidence"
    assert "C-03" in d.citations


def test_estimate_file_deleted(synthetic_copy: Path, tmp_path: Path) -> None:
    (synthetic_copy.parent / "sample-claim" / "repair-estimate.txt").unlink()
    d = run_claim(synthetic_copy / "claims.json", claim_id=CID, out_root=tmp_path / "out").decision
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert "C-03" in d.citations
    assert "invalid_input" in d.error_states


@pytest.mark.parametrize("new_date", ["2027-01-15", "2025-12-15"])
def test_incident_date_outside_policy_period(synthetic_copy: Path, tmp_path: Path, new_date: str) -> None:
    claims = _edit_claim(synthetic_copy, lambda c: c["incident"].update(date=new_date))
    # Processed after both dates, so 2027-01-15 is outside the period, not in the future.
    d = run_claim(claims, claim_id=CID, out_root=tmp_path / "out", processing_date=date(2027, 6, 1)).decision
    assert (d.decision, d.route, d.rule_fired) == ("not_covered", "automatic", "R3_outside_period")
    assert "C-01" in d.citations


@pytest.mark.parametrize("content", [b"", b"\x00\x01\x02 corrupted \xff\xfe"])
def test_estimate_emptied_or_corrupted(synthetic_copy: Path, tmp_path: Path, content: bytes) -> None:
    (synthetic_copy.parent / "sample-claim" / "repair-estimate.txt").write_bytes(content)
    res = run_claim(synthetic_copy / "claims.json", claim_id=CID, out_root=tmp_path / "out")
    d = res.decision
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert "extraction_failed" in d.error_states
    assert any(e["state"] == "extraction_failed" for e in res.trace["errors"])
    doc_status = next(a for a in res.trace["agents"] if a["agent"] == "document")
    assert doc_status["status"] == "failed"


def test_declared_amount_inflated(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = _edit_claim(synthetic_copy, lambda c: c.update(estimated_amount_eur=5000))
    d = run_claim(claims, claim_id=CID, out_root=tmp_path / "out").decision
    assert "amount_gap" in {s.name for s in d.fraud_signals}
    assert (d.decision, d.route) == ("undetermined", "fraud_review")
    assert {"C-01", "C-04"} <= set(d.citations)


@pytest.mark.parametrize("payload", ["{not valid json", "[1, 2", ""])
def test_malformed_claim_json_still_writes_a_decision(tmp_path: Path, payload: str) -> None:
    claims = tmp_path / "claims.json"
    claims.write_text(payload, encoding="utf-8")
    res = run_claim(claims, claim_id=CID, out_root=tmp_path / "out")
    decision_file = tmp_path / "out" / CID / "decision.json"
    assert decision_file.is_file()
    written = json.loads(decision_file.read_text(encoding="utf-8"))
    assert written["route"] == "human_review"
    assert written["decision"] == "undetermined"
    assert "invalid_input" in written["error_states"]
    assert res.trace["intake"]["status"] == "rejected"


def test_malformed_format_a_claim_without_claim_id(tmp_path: Path) -> None:
    claim = tmp_path / "claim.json"
    claim.write_text('{"claim_id": ', encoding="utf-8")
    res = run_claim(claim, out_root=tmp_path / "out")
    assert res.decision.route == "human_review"
    assert (tmp_path / "out" / "invalid-claim" / "decision.json").is_file()


def test_unknown_policy_goes_to_human_review(synthetic_copy: Path, tmp_path: Path) -> None:
    claims = _edit_claim(synthetic_copy, lambda c: c.update(policy_id="POL-DOES-NOT-EXIST"))
    d = run_claim(claims, claim_id=CID, out_root=tmp_path / "out").decision
    assert (d.route, d.rule_fired) == ("human_review", "R1_blocking_error")
    assert "invalid_input" in d.error_states
