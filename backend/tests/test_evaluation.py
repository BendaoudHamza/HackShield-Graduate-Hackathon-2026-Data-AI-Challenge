"""Tests of the evaluation module: generator, metrics, runner, fault injection and reports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vericlaim.config import REPO_ROOT, Settings
from vericlaim.evaluation import (
    BUILDERS,
    DEFAULT_MIX,
    CaseOutcome,
    build_pipeline,
    compute_metrics,
    evaluate,
    generate_cases,
    load_labels,
    make_report,
    outcome_of,
    percentile,
    render_markdown,
    write_split,
)
from vericlaim.evaluation.__main__ import SPLITS
from vericlaim.evaluation.metrics import binary_scores
from vericlaim.evaluation.runner import current_commit, report_stem

REFERENCE = REPO_ROOT / "data" / "synthetic-dataset"
EVAL = REPO_ROOT / "eval"


def _settings() -> Settings:
    return Settings(_env_file=None, llm_enabled=False, rag_use_dense=False)  # type: ignore[call-arg]


# --- generator ---------------------------------------------------------------------------------


def test_generator_is_deterministic() -> None:
    first = [(c.claim, c.policy, c.label, c.files) for c in generate_cases(42)]
    second = [(c.claim, c.policy, c.label, c.files) for c in generate_cases(42)]
    assert first == second
    assert first != [(c.claim, c.policy, c.label, c.files) for c in generate_cases(43)]


def test_generator_mix_and_unique_ids() -> None:
    cases = generate_cases(1)
    assert len(cases) == sum(DEFAULT_MIX.values()) == 40
    assert len({c.claim["claim_id"] for c in cases}) == 40
    kinds = [c.label.perturbation for c in cases]
    assert {k: kinds.count(k) for k in DEFAULT_MIX} == DEFAULT_MIX
    with pytest.raises(ValueError, match="unknown perturbation"):
        generate_cases(1, {"no_such_kind": 1})


@pytest.mark.parametrize("kind", list(BUILDERS))
def test_every_label_is_consistent(kind: str) -> None:
    """Labels follow the business rules: amounts only for covered claims, fraud cites C-04."""
    for case in generate_cases(3, {kind: 5}):
        label = case.label
        if label.coverage_decision == "covered":
            assert label.eligible_amount_eur is not None and label.eligible_amount_eur >= 0
            assert case.policy is not None and case.files, (
                "a payment needs a policy and an estimate"
            )
        else:
            assert label.eligible_amount_eur is None
        if label.route == "fraud_review":
            assert "C-04" in label.required_citations
        if label.route == "automatic":
            assert label.coverage_decision != "undetermined"


def test_committed_splits_are_reproducible(tmp_path: Path) -> None:
    """``eval/dev`` and ``eval/hidden`` are exactly what the generator writes."""
    for split, (seed, mix) in SPLITS.items():
        write_split(generate_cases(seed, mix, prefix=f"CLM-{split.upper()}"), tmp_path / split,
                    seed=seed)  # fmt: skip
        for name in ("claims.json", "policies.json", "expected-results.json", "manifest.json"):
            committed = (EVAL / split / name).read_text(encoding="utf-8")
            assert committed == (tmp_path / split / name).read_text(encoding="utf-8"), name


def test_committed_attachments_exist() -> None:
    for split in SPLITS:
        for claim in json.loads((EVAL / split / "claims.json").read_text(encoding="utf-8")):
            for attachment in claim["attachments"]:
                assert (EVAL / split / attachment).resolve().is_file(), attachment


def test_hidden_and_dev_do_not_overlap() -> None:
    ids = {
        split: {
            c["claim_id"] for c in json.loads((EVAL / split / "claims.json").read_text("utf-8"))
        }
        for split in SPLITS
    }
    assert not ids["dev"] & ids["hidden"]


# --- metrics -----------------------------------------------------------------------------------


def _outcome(**kwargs: object) -> CaseOutcome:
    values: dict[str, object] = {
        "claim_id": "C",
        "perturbation": "p",
        "expected_decision": "covered",
        "expected_route": "automatic",
        "decision": "covered",
        "route": "automatic",
    }
    values.update(kwargs)
    return CaseOutcome(**values)  # type: ignore[arg-type]


def test_percentile_nearest_rank() -> None:
    assert percentile([], 95) == 0.0
    assert percentile([5.0], 95) == 5.0
    assert percentile(list(map(float, range(1, 101))), 95) == 95.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.0


def test_binary_scores() -> None:
    outcomes = [
        _outcome(expected_route="fraud_review", route="fraud_review"),
        _outcome(expected_route="fraud_review", route="human_review"),
        _outcome(expected_route="automatic", route="fraud_review"),
        _outcome(),
    ]
    scores = binary_scores(outcomes)
    assert (scores.tp, scores.fp, scores.fn, scores.tn) == (1, 1, 1, 1)
    assert scores.precision == scores.recall == scores.f1 == 0.5
    assert binary_scores([_outcome()]).precision is None


def test_outcome_flags() -> None:
    assert _outcome().exact
    assert not _outcome(expected_amount=1550.0, amount=1500.0).exact
    assert _outcome(expected_amount=1550.0, amount=1550.3).amount_ok
    assert not _outcome(required_clauses=["C-05"], clauses=["C-01"]).clauses_ok
    unsafe = _outcome(expected_route="fraud_review", expected_decision="undetermined")
    assert unsafe.unsafe_payment
    assert not _outcome().unsafe_payment


def test_crashed_case_stays_in_the_denominator() -> None:
    from vericlaim.evaluation import CaseLabel

    label = CaseLabel(claim_id="C", perturbation="p", coverage_decision="covered",
                      route="automatic")  # fmt: skip
    crashed = outcome_of(label, None, 12.0)
    metrics = compute_metrics([crashed, _outcome()])
    assert crashed.crashed and crashed.route == "human_review"
    assert metrics.cases == 2 and metrics.crashed == 1
    assert metrics.decision_accuracy == 0.5
    with pytest.raises(ValueError):
        compute_metrics([])


# --- runner ------------------------------------------------------------------------------------


def test_reference_labels_include_the_brief_amount() -> None:
    labels = {label.claim_id: label for label in load_labels(REFERENCE)}
    assert labels["CLM-SYN-001"].eligible_amount_eur == 1550
    assert all(label.perturbation == "reference" for label in labels.values())


async def test_reference_split_is_exact() -> None:
    settings = _settings()
    pipeline = build_pipeline(settings, "none")
    outcomes = await evaluate(REFERENCE, pipeline)
    report = make_report(outcomes, split="reference", dataset_dir=REFERENCE, settings=settings,
                         pipeline=pipeline, fault="none")  # fmt: skip
    m = report.metrics
    assert m.exact_match == 1.0 and m.amount_accuracy == 1.0
    assert m.valid_citation_rate == 1.0 and m.decisions_with_invalid_citation == 0
    assert m.fraud.f1 == 1.0 and m.unsafe_payments == 0
    assert report.config.mode == "rules" and report.config.retrieval == "bm25"
    assert report_stem(report) == "eval-reference-rules"
    markdown = render_markdown(report)
    assert "## Headline metrics" in markdown and "unsafe automatic payments" in markdown


@pytest.mark.parametrize("fault", ["document_down", "llm_down", "image_down"])
async def test_faults_never_cause_an_unsafe_payment(fault: str) -> None:
    """Whatever component is down, nothing is paid automatically that should not be."""
    pipeline = build_pipeline(_settings(), fault)  # type: ignore[arg-type]
    outcomes = await evaluate(REFERENCE, pipeline, fault)  # type: ignore[arg-type]
    assert compute_metrics(outcomes).unsafe_payments == 0
    paid = [o for o in outcomes if o.route == "automatic" and o.decision == "covered"]
    assert paid == []  # the clean claim 001 goes to a human during an outage
    if fault == "document_down":
        assert all("agent.document" in o.failed_steps for o in outcomes)
    if fault == "llm_down":
        assert all(o.arbiter_method == "rules" for o in outcomes)


def test_current_commit_reads_git_files_only(tmp_path: Path) -> None:
    assert current_commit(tmp_path) is None
    (tmp_path / ".git" / "refs" / "heads").mkdir(parents=True)
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (tmp_path / ".git" / "refs" / "heads" / "main").write_text("0123456789abcdef\n", "utf-8")
    assert current_commit(tmp_path) == "0123456789ab"
