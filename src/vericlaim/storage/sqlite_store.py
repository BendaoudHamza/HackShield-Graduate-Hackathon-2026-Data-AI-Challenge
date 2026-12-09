"""SQLite persistence layer for claim adjudication results and human review decisions."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from vericlaim.config import get_settings
from vericlaim.schemas.decision import HumanReviewRecord, PipelineResult


class SQLiteClaimStore:
    """Lightweight SQLite store for pipeline runs and human review overrides."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_settings().sqlite_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS claim_runs (
                    claim_id TEXT PRIMARY KEY,
                    decision TEXT NOT NULL,
                    route TEXT NOT NULL,
                    fraud_score REAL NOT NULL,
                    fraud_risk TEXT NOT NULL,
                    needs_human_review INTEGER NOT NULL,
                    review_status TEXT NOT NULL,
                    reviewer_decision TEXT,
                    reviewer_notes TEXT,
                    result_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_result(self, result: PipelineResult) -> None:
        """Upsert an evaluated PipelineResult into SQLite."""
        d = result.decision
        review_status = "pending" if d.needs_human_review else "auto_closed"
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO claim_runs (
                    claim_id, decision, route, fraud_score, fraud_risk,
                    needs_human_review, review_status, reviewer_decision,
                    reviewer_notes, result_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
                ON CONFLICT(claim_id) DO UPDATE SET
                    decision = excluded.decision,
                    route = excluded.route,
                    fraud_score = excluded.fraud_score,
                    fraud_risk = excluded.fraud_risk,
                    needs_human_review = excluded.needs_human_review,
                    review_status = excluded.review_status,
                    result_json = excluded.result_json,
                    updated_at = excluded.updated_at
                """,
                (
                    result.claim_id,
                    d.decision.value,
                    d.route.value,
                    d.fraud_score,
                    d.fraud_risk.value,
                    1 if d.needs_human_review else 0,
                    review_status,
                    result.model_dump_json(),
                    now,
                ),
            )
            conn.commit()

    def get_result(self, claim_id: str) -> PipelineResult | None:
        """Fetch a persisted PipelineResult by claim_id."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT result_json FROM claim_runs WHERE claim_id = ?",
                (claim_id,),
            ).fetchone()
        if row is None:
            return None
        return PipelineResult.model_validate_json(row["result_json"])

    def list_records(self, *, only_review_queue: bool = False) -> list[HumanReviewRecord]:
        """List stored claim runs or filter to items requiring human review."""
        query = (
            "SELECT claim_id, route, decision, fraud_score, fraud_risk, "
            "review_status, reviewer_decision, reviewer_notes, result_json "
            "FROM claim_runs"
        )
        if only_review_queue:
            query += " WHERE needs_human_review = 1"
        query += " ORDER BY updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query).fetchall()

        records: list[HumanReviewRecord] = []
        for row in rows:
            records.append(
                HumanReviewRecord(
                    claim_id=row["claim_id"],
                    route=row["route"],
                    decision=row["decision"],
                    fraud_score=float(row["fraud_score"]),
                    fraud_risk=row["fraud_risk"],
                    status=row["review_status"],
                    reviewer_decision=row["reviewer_decision"],
                    reviewer_notes=row["reviewer_notes"],
                    payload=json.loads(row["result_json"]),
                )
            )
        return records

    def submit_human_review(
        self,
        claim_id: str,
        *,
        reviewer_decision: str,
        reviewer_notes: str = "",
    ) -> bool:
        """Record a human reviewer's final decision for an escalated claim."""
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE claim_runs
                SET review_status = 'reviewed',
                    reviewer_decision = ?,
                    reviewer_notes = ?,
                    updated_at = ?
                WHERE claim_id = ?
                """,
                (reviewer_decision, reviewer_notes, now, claim_id),
            )
            conn.commit()
            return cur.rowcount > 0
