"""Evaluation harness: generator determinism, hidden split loads, perturbations, end-to-end evaluate."""

import hashlib
import json
from pathlib import Path

import pytest

from eval.evaluate import HIDDEN_DIR, load_baseline, run_evaluation
from eval.generate_hidden import SEED, VERSIONS, generate
from eval.perturb import KINDS, build_perturbations
from vericlaim.config import DATA_DIR
from vericlaim.intake import load_claim


def _tree(root: Path) -> dict[str, str]:
    """File hashes, line endings normalised (a Windows checkout may convert LF to CRLF)."""
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_generator_is_deterministic(tmp_path: Path) -> None:
    generate(tmp_path / "a", SEED)
    generate(tmp_path / "b", SEED)
    assert _tree(tmp_path / "a") == _tree(tmp_path / "b")


def test_frozen_hidden_split_matches_the_generator(tmp_path: Path) -> None:
    generate(tmp_path / "regen", SEED)
    frozen = {k: v for k, v in _tree(HIDDEN_DIR).items() if k != "README.md"}
    assert frozen == _tree(tmp_path / "regen")


def test_frozen_v2_split_matches_the_generator(tmp_path: Path) -> None:
    cfg = VERSIONS["v2"]
    generate(tmp_path / "v2", cfg["seed"], "v2")
    frozen = {k: v for k, v in _tree(cfg["out"]).items() if k != "README.md"}
    assert frozen == _tree(tmp_path / "v2")


def test_v2_uses_new_layout_families_and_its_own_ids() -> None:
    expected = json.loads((VERSIONS["v2"]["out"] / "expected.json").read_text(encoding="utf-8"))
    layouts = {e["ground_truth"]["estimate_layout"] for e in expected}
    assert {"table", "en_garage", "fr_letter"} <= layouts
    assert all(e["claim_id"].startswith("HV2-") for e in expected)


def test_different_seed_gives_a_different_split(tmp_path: Path) -> None:
    generate(tmp_path / "a", SEED)
    generate(tmp_path / "b", SEED + 1)
    assert _tree(tmp_path / "a") != _tree(tmp_path / "b")


HIDDEN_SPLITS = [VERSIONS["v1"]["out"], VERSIONS["v2"]["out"]]


@pytest.mark.parametrize("split", HIDDEN_SPLITS, ids=["v1", "v2"])
def test_every_hidden_claim_loads_through_intake(split: Path) -> None:
    expected = json.loads((split / "expected.json").read_text(encoding="utf-8"))
    assert len(expected) >= 60
    for e in expected:
        res = load_claim(split / "claims.json", claim_id=e["claim_id"])
        assert res.claim is not None, (e["claim_id"], res.errors)
        assert res.errors == [], (e["claim_id"], res.errors)
        assert all(a.exists and a.readable for a in res.claim.attachments), e["claim_id"]


@pytest.mark.parametrize("split", HIDDEN_SPLITS, ids=["v1", "v2"])
def test_expected_labels_are_well_formed(split: Path) -> None:
    for e in json.loads((split / "expected.json").read_text(encoding="utf-8")):
        assert e["decision"] == e["coverage_decision"] in {"covered", "not_covered", "undetermined"}
        assert e["route"] in {"automatic", "human_review", "fraud_review"}
        assert e["fraud_risk"] in {"low", "medium", "high", "unknown"}
        assert e["required_citations"] and all(c.startswith("C-0") for c in e["required_citations"])
        assert (e["eligible_amount_eur"] is not None) == (e["decision"] == "covered")


CLAIM_DATA = [DATA_DIR / "sample-claim", DATA_DIR / "synthetic-dataset", HIDDEN_DIR]


def test_perturbations_never_touch_originals(tmp_path: Path) -> None:
    before = [_tree(d) for d in CLAIM_DATA]
    cases = build_perturbations(tmp_path / "work", n_hidden=2)
    assert [_tree(d) for d in CLAIM_DATA] == before
    assert {c.kind for c in cases} == set(KINDS)
    assert all(c.claims_path.is_relative_to(tmp_path) for c in cases)


@pytest.fixture(scope="module")
def small_eval(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, Path]:
    out = tmp_path_factory.mktemp("eval-out")
    metrics = run_evaluation(
        out_dir=out, include_dev=False, hidden_limit=5, perturb_n_hidden=1, perturb_dev_ids=[], figures=True
    )
    return metrics, out


def test_baseline_v1_is_read_from_the_frozen_results() -> None:
    base = load_baseline()
    assert base is not None, "results/eval_v1/metrics.json must stay committed"
    assert base["decisions"]["n"] == 70
    assert base["decisions"]["all_fields_match"] == 0.9571
    assert base["decisions"]["mismatches"] == ["HID-007", "HID-012", "HID-027"]
    # v1-only extraction: 3 unusual-layout misses out of the v1 documents
    n = base["extraction"]["n_documents"]
    assert base["extraction"]["exact_match"]["amount"] == round((n - 3) / n, 4)


def test_evaluate_end_to_end_on_a_subset(small_eval: tuple[dict, Path]) -> None:
    metrics, out = small_eval
    assert set(metrics["decisions"]) == {"hidden_v1", "hidden_v2"}
    for name in ("hidden_v1", "hidden_v2"):
        assert metrics["decisions"][name]["n"] == 5
        assert metrics["decisions"][name]["invalid_citation_rate"] == 0
        assert metrics["extraction"][name]["n_documents"] <= 5
    assert metrics["primary_set"] == "hidden_v2"
    assert metrics["perturbations"]["n"] > 0
    assert metrics["perturbations"]["usable_rate"] == 1.0
    for name in ("metrics.json", "metrics.md"):
        assert (out / name).is_file()
    for fig in metrics["figures"]:
        assert (out / "figures" / fig).stat().st_size > 1000
    md = (out / "metrics.md").read_text(encoding="utf-8")
    assert "## Perturbations" in md and "## Fraud review" in md
    assert "## Before / after the extractor change" in md
    assert "not independent" in md and "independent number to report" in md
    assert "hidden v2 extraction per layout family" in md


def test_evaluation_metrics_are_json_serialisable(small_eval: tuple[dict, Path]) -> None:
    _, out = small_eval
    data = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    assert set(data["decisions"]["hidden_v2"]["route_confusion"]) == {
        "automatic",
        "human_review",
        "fraud_review",
    }
