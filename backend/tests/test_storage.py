"""Tests of the SQLite repository (temporary database, real pipeline results)."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from vericlaim.config import REPO_ROOT, Settings
from vericlaim.orchestrator import Pipeline
from vericlaim.schemas import ClaimResult
from vericlaim.storage import SCHEMA_VERSION, ClaimRepository, StorageError

SYNTH = REPO_ROOT / "data" / "synthetic-dataset"


@pytest.fixture(scope="module")
def results() -> dict[str, ClaimResult]:
    """Results of the 4 reference cases (deterministic pipeline)."""
    settings = Settings(_env_file=None, llm_enabled=False, rag_use_dense=False)  # type: ignore[call-arg]
    pipeline = Pipeline(settings, image_agent=None)

    async def run_all() -> dict[str, ClaimResult]:
        cases = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
        return {c: await pipeline.run_synthetic(c, SYNTH) for c in cases}

    return asyncio.run(run_all())


@pytest.fixture
def repo(tmp_path: Path) -> ClaimRepository:
    return ClaimRepository(tmp_path / "nested" / "vericlaim.db")


def test_creates_database_and_schema_version(repo: ClaimRepository) -> None:
    assert repo.db_path.is_file()
    with sqlite3.connect(repo.db_path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_round_trip_is_lossless(repo: ClaimRepository, results: dict[str, ClaimResult]) -> None:
    """What is read back equals what was saved (decision, store, trace, letter)."""
    original = results["CLM-SYN-003"]
    row = repo.save(original)
    assert row.claim_id == "CLM-SYN-003" and row.route == "fraud_review"
    assert row.fraud_risk == "high" and row.fraud_score == original.evidence_store.fraud.score  # type: ignore[union-attr]
    assert repo.latest("CLM-SYN-003") == original
    assert repo.get_run(row.run_id) == original


def test_index_columns(repo: ClaimRepository, results: dict[str, ClaimResult]) -> None:
    row = repo.save(results["CLM-SYN-001"])
    assert (row.coverage_decision, row.route, row.eligible_amount_eur) == (
        "covered",
        "automatic",
        1550,
    )
    assert row.error_states == []


def test_latest_and_history(repo: ClaimRepository, results: dict[str, ClaimResult]) -> None:
    """Re-running a claim keeps every run; listing shows the last run of each claim."""
    for result in results.values():
        repo.save(result)
    rerun = results["CLM-SYN-002"].model_copy(
        update={"trace": results["CLM-SYN-002"].trace.model_copy(update={"trace_id": "tr-rerun"})}
    )
    repo.save(rerun)
    listed = repo.list_latest()
    assert len(listed) == 4
    assert listed[0].claim_id == "CLM-SYN-002" and listed[0].trace_id == "tr-rerun"
    history = repo.history("CLM-SYN-002")
    assert [r.trace_id for r in history][0] == "tr-rerun" and len(history) == 2
    assert repo.list_latest(limit=2)[1].claim_id != "CLM-SYN-002"


def test_unknown_claim(repo: ClaimRepository) -> None:
    assert repo.latest("CLM-NOPE") is None
    assert repo.get_run(999) is None
    assert repo.history("CLM-NOPE") == []


def test_same_trace_saved_twice_is_an_error(
    repo: ClaimRepository, results: dict[str, ClaimResult]
) -> None:
    """The trace id is unique: saving the same run twice is refused, not duplicated."""
    repo.save(results["CLM-SYN-004"])
    with pytest.raises(StorageError):
        repo.save(results["CLM-SYN-004"])


def test_unusable_path_raises_storage_error(tmp_path: Path) -> None:
    """A directory cannot be opened as a database file."""
    with pytest.raises(StorageError):
        ClaimRepository(tmp_path)
