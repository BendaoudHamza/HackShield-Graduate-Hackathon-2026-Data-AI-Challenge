"""SQLite repository of claim runs (standard-library ``sqlite3``, no server).

One row per pipeline run. The full :class:`ClaimResult` is stored as JSON; the columns used to
list and filter runs (claim id, decision, route, risk, amount, errors, time) are copied next to
it. A claim can be run several times: :meth:`ClaimRepository.latest` returns the last run.
A new connection is opened per operation, so one repository can be shared by API workers.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field

from vericlaim.schemas import (
    ClaimResult,
    CoverageDecision,
    ErrorState,
    FraudRisk,
    Route,
    StrictModel,
)

#: Version of the table layout, stored in ``PRAGMA user_version``.
SCHEMA_VERSION = 1

_DDL = """
CREATE TABLE IF NOT EXISTS claim_runs (
    run_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id            TEXT    NOT NULL,
    trace_id            TEXT    NOT NULL UNIQUE,
    created_at          TEXT    NOT NULL,
    coverage_decision   TEXT,
    route               TEXT    NOT NULL,
    fraud_risk          TEXT,
    fraud_score         REAL,
    eligible_amount_eur REAL,
    error_states        TEXT    NOT NULL,
    payload             TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_claim_runs_claim ON claim_runs (claim_id, run_id);
"""

_COLUMNS = (
    "run_id, claim_id, trace_id, created_at, coverage_decision, route, fraud_risk, "
    "fraud_score, eligible_amount_eur, error_states"
)


class StorageError(RuntimeError):
    """The database could not be read or written."""


class StoredRun(StrictModel):
    """Index row of one stored run (without the full payload)."""

    run_id: int
    claim_id: str
    trace_id: str
    created_at: datetime
    coverage_decision: CoverageDecision | None = None
    route: Route
    fraud_risk: FraudRisk | None = None
    fraud_score: float | None = None
    eligible_amount_eur: float | None = None
    error_states: list[ErrorState] = Field(default_factory=list)


def _row_to_run(row: sqlite3.Row) -> StoredRun:
    """Convert an index row into a :class:`StoredRun`."""
    data = dict(row)
    data["error_states"] = json.loads(data["error_states"])
    return StoredRun.model_validate(data)


class ClaimRepository:
    """Stores and reads :class:`ClaimResult` objects in one SQLite file.

    Args:
        db_path: Database file; its folder is created if needed.

    Raises:
        StorageError: The database cannot be created or opened.
    """

    def __init__(self, db_path: Path) -> None:
        """Open (and create if needed) the database."""
        self.db_path = Path(db_path)
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as conn:
                conn.executescript(_DDL)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except (OSError, sqlite3.Error) as exc:
            raise StorageError(f"cannot initialise the database: {exc}") from exc

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """A short-lived connection; commits on success, rolls back on error."""
        with closing(sqlite3.connect(self.db_path, timeout=10)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                yield conn

    def save(self, result: ClaimResult) -> StoredRun:
        """Insert one run and return its index row.

        Raises:
            StorageError: The write failed (the result itself is not affected).
        """
        decision = result.decision
        store = result.evidence_store
        states = list(dict.fromkeys(e.state for e in result.errors))
        values = (
            result.claim_id,
            result.trace.trace_id,
            datetime.now(UTC).isoformat(),
            decision.coverage_decision if decision else None,
            result.final_route,
            decision.fraud_risk if decision else None,
            store.fraud.score if store else None,
            decision.eligible_amount_eur if decision else None,
            json.dumps(states),
            result.model_dump_json(),
        )
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    "INSERT INTO claim_runs (claim_id, trace_id, created_at, coverage_decision, "
                    "route, fraud_risk, fraud_score, eligible_amount_eur, error_states, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    values,
                )
                row = conn.execute(
                    f"SELECT {_COLUMNS} FROM claim_runs WHERE run_id = ?", (cursor.lastrowid,)
                ).fetchone()
        except sqlite3.Error as exc:
            raise StorageError(f"cannot save claim {result.claim_id}: {exc}") from exc
        return _row_to_run(row)

    def latest(self, claim_id: str) -> ClaimResult | None:
        """The last stored result of ``claim_id``, or ``None``."""
        row = self._one(
            "SELECT payload FROM claim_runs WHERE claim_id = ? ORDER BY run_id DESC LIMIT 1",
            (claim_id,),
        )
        return ClaimResult.model_validate_json(row["payload"]) if row else None

    def get_run(self, run_id: int) -> ClaimResult | None:
        """The stored result of one run, or ``None``."""
        row = self._one("SELECT payload FROM claim_runs WHERE run_id = ?", (run_id,))
        return ClaimResult.model_validate_json(row["payload"]) if row else None

    def list_latest(self, limit: int = 100) -> list[StoredRun]:
        """Last run of each claim, most recent first."""
        return self._many(
            f"SELECT {_COLUMNS} FROM claim_runs WHERE run_id IN "
            "(SELECT MAX(run_id) FROM claim_runs GROUP BY claim_id) "
            "ORDER BY run_id DESC LIMIT ?",
            (limit,),
        )

    def history(self, claim_id: str) -> list[StoredRun]:
        """Every run of ``claim_id``, most recent first."""
        return self._many(
            f"SELECT {_COLUMNS} FROM claim_runs WHERE claim_id = ? ORDER BY run_id DESC",
            (claim_id,),
        )

    def _one(self, sql: str, params: tuple[object, ...]) -> sqlite3.Row | None:
        try:
            with self._connect() as conn:
                return conn.execute(sql, params).fetchone()
        except sqlite3.Error as exc:
            raise StorageError(f"cannot read the database: {exc}") from exc

    def _many(self, sql: str, params: tuple[object, ...]) -> list[StoredRun]:
        try:
            with self._connect() as conn:
                return [_row_to_run(r) for r in conn.execute(sql, params).fetchall()]
        except sqlite3.Error as exc:
            raise StorageError(f"cannot read the database: {exc}") from exc
