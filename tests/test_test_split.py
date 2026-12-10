import json
from collections import Counter
from pathlib import Path

import pytest

from eval.make_test_split import main

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "data" / "synthetic-dataset"


def _load(d: Path, name: str) -> list[dict]:
    return json.loads((d / name).read_text())


@pytest.fixture(scope="module")
def split(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("split")
    main(out)
    return out


def _snapshot(d: Path) -> dict[str, bytes]:
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def test_deterministic(split, tmp_path):
    main(tmp_path)
    assert _snapshot(tmp_path) == _snapshot(split)


def test_ids_policies_expected(split):
    claims = _load(split, "claims.json")
    ids = [c["claim_id"] for c in claims]
    assert len(ids) == 16 and len(set(ids)) == 16
    policy_ids = {p["policy_id"] for p in _load(split, "policies.json")}
    expected_ids = {e["claim_id"] for e in _load(split, "expected-results.json")}
    assert all(c["policy_id"] in policy_ids for c in claims)
    assert set(ids) == expected_ids


def test_attachments_exist(split):
    for c in _load(split, "claims.json"):
        for a in c["attachments"]:
            assert (split / a).is_file(), a


def test_citations_valid(split):
    for e in _load(split, "expected-results.json"):
        assert set(e["required_citations"]) <= {"C-01", "C-02", "C-03", "C-04", "C-05"}


def test_category_counts(split):
    counts = Counter(e["category"] for e in _load(split, "expected-results.json"))
    assert counts == {"clean_covered": 4, "missing_evidence": 3, "contradictions": 4,
                      "excluded": 2, "hard_negatives": 3}


def test_eligible_amount(split):
    claims = {c["claim_id"]: c for c in _load(split, "claims.json")}
    policies = {p["policy_id"]: p for p in _load(split, "policies.json")}
    for e in _load(split, "expected-results.json"):
        if e["category"] in ("clean_covered", "hard_negatives"):
            c = claims[e["claim_id"]]
            want = max(c["estimated_amount_eur"] - policies[c["policy_id"]]["deductible_eur"], 0)
            assert e["expected_eligible_amount_eur"] == want


def test_no_overlap_with_dev(split):
    for name, key in (("claims.json", "claim_id"), ("policies.json", "policy_id")):
        dev = {r[key] for r in _load(DEV, name)}
        test = {r[key] for r in _load(split, name)}
        assert not dev & test


def test_committed_split_is_current(split):
    # The checked-in data/test-split/ must match what the script generates.
    assert _snapshot(ROOT / "data" / "test-split") == _snapshot(split)
