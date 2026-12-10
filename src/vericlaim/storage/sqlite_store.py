"""SQLite persistence layer for claim adjudication results and human review decisions."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vericlaim.config import get_settings
from vericlaim.schemas.decision import HumanReviewRecord, PipelineResult
from vericlaim.vision.hashing import hamming_distance_hex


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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS claim_image_hashes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    claim_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    phash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_claim_image_hashes_sha "
                "ON claim_image_hashes(sha256)"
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

    def find_similar_images(
        self,
        sha256: str,
        phash: str,
        *,
        exclude_claim_id: str,
        max_hamming: int = 6,
    ) -> list[dict[str, Any]]:
        """Find prior claims containing exact SHA-256 or close perceptual pHash matches."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT claim_id, evidence_id, sha256, phash
                FROM claim_image_hashes
                WHERE claim_id != ?
                """,
                (exclude_claim_id,),
            ).fetchall()

        matches: list[dict[str, Any]] = []
        seen_claims: set[str] = set()
        for row in rows:
            prior_cid = str(row["claim_id"])
            if prior_cid in seen_claims:
                continue
            exact = bool(sha256) and str(row["sha256"]) == sha256
            dist = (
                hamming_distance_hex(phash, str(row["phash"])) if (phash and row["phash"]) else 64
            )
            if exact or dist <= max_hamming:
                seen_claims.add(prior_cid)
                matches.append(
                    {
                        "claim_id": prior_cid,
                        "evidence_id": str(row["evidence_id"]),
                        "exact_sha256": exact,
                        "hamming_distance": 0 if exact else dist,
                    }
                )
        matches.sort(key=lambda item: int(item["hamming_distance"]))
        return matches

    def record_image_hashes(
        self,
        claim_id: str,
        hashes: list[tuple[str, str, str]],
    ) -> None:
        """Persist (evidence_id, sha256, phash) tuples idempotently for duplicate reuse auditing."""
        if not hashes:
            return
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM claim_image_hashes WHERE claim_id = ?", (claim_id,))
            conn.executemany(
                """
                INSERT INTO claim_image_hashes (claim_id, evidence_id, sha256, phash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [(claim_id, ev_id, sha, ph, now) for ev_id, sha, ph in hashes],
            )
            conn.commit()
