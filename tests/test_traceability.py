"""Citation-support metric: real decisions pass; tampered citations are caught."""

import pytest

from vericlaim.config import SAMPLE_CLAIM, SYNTHETIC_CLAIMS
from vericlaim.orchestrator import run_claim
from vericlaim.traceability import check_support, rule_support


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_dev_decisions_are_supported(claim_id: str) -> None:
    res = run_claim(SYNTHETIC_CLAIMS, claim_id, out_root=None)
    check = check_support(res.decision, res.store)
    assert check.supported, (check.unsupported_citations, check.missing_required)


def test_sample_claim_supported() -> None:
    res = run_claim(SAMPLE_CLAIM, out_root=None)
    assert check_support(res.decision, res.store).supported


def test_irrelevant_citation_is_flagged() -> None:
    res = run_claim(SYNTHETIC_CLAIMS, "CLM-SYN-004", out_root=None)  # R2_excluded: type + coverage only
    d = res.decision.model_dump(mode="json")
    d["citations"] = [*d["citations"], "ev-pdf-estimate-amount"]
    check = check_support(d, res.store)
    assert not check.supported
    assert check.unsupported_citations == ["ev-pdf-estimate-amount"]


def test_missing_required_evidence_is_flagged() -> None:
    res = run_claim(SYNTHETIC_CLAIMS, "CLM-SYN-001", out_root=None)  # R7_covered
    d = res.decision.model_dump(mode="json")
    d["citations"] = [c for c in d["citations"] if c not in {"ev-policy-deductible", "C-05"}]
    check = check_support(d, res.store)
    assert not check.supported
    assert "ev-policy-deductible" in check.missing_required and "C-05" in check.missing_required


def test_covered_without_a_damaged_image_is_flagged() -> None:
    res = run_claim(SYNTHETIC_CLAIMS, "CLM-SYN-001", out_root=None)
    d = res.decision.model_dump(mode="json")
    d["citations"] = [c for c in d["citations"] if not c.startswith("ev-image-")]
    assert "a damaged image" in check_support(d, res.store).missing_required


def test_fraud_review_needs_every_signal_evidence() -> None:
    res = run_claim(SYNTHETIC_CLAIMS, "CLM-SYN-003", out_root=None)  # R5_fraud_review
    support = rule_support("R5_fraud_review", res.store)
    assert support is not None and support.required
    d = res.decision.model_dump(mode="json")
    dropped = sorted(support.required)[0]
    d["citations"] = [c for c in d["citations"] if c != dropped]
    assert dropped in check_support(d, res.store).missing_required


def test_fallback_decisions_are_not_judged() -> None:
    res = run_claim(SYNTHETIC_CLAIMS, "CLM-SYN-001", out_root=None)
    d = {**res.decision.model_dump(mode="json"), "rule_fired": "arbiter_failed", "citations": []}
    check = check_support(d, res.store)
    assert check.supported and "fallback" in check.note
