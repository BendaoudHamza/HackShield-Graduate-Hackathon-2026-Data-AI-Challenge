"""SQLite persistence, reviewer audit trail, and cross-claim dhash duplicate store."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.config import get_vericlaim_db_path
from backend.schemas import DecisionResult, EvidenceStore
from backend.utils import is_live_letter_source

_REPO_ROOT = Path(__file__).resolve().parent.parent

REVIEW_ACTIONS: dict[str, str] = {
    "approve_covered": "approved",
    "reject_not_covered": "rejected",
    "escalate_siu": "escalated_siu",
    "request_documents": "pending_review",
}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    submitted_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    claim_json TEXT NOT NULL,
    evidence_store_json TEXT,
    decision_json TEXT NOT NULL,
    decision TEXT NOT NULL,
    route TEXT NOT NULL,
    fraud_score REAL NOT NULL,
    error_state TEXT,
    review_status TEXT NOT NULL,
    reviewer_notes TEXT,
    reviewed_at TEXT,
    latency_ms REAL,
    mode TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS image_hashes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    dhash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_image_hashes_claim_id ON image_hashes(claim_id);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_events_claim_id ON audit_events(claim_id);
"""


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def hamming_distance_hex(hash_a: str, hash_b: str) -> int:
    """Compute bit-level Hamming distance between two hex dhash strings."""
    a = int(hash_a.strip(), 16)
    b = int(hash_b.strip(), 16)
    return (a ^ b).bit_count()


def _format_claim_record(
    row: sqlite3.Row,
    events: list[sqlite3.Row],
) -> dict[str, Any]:
    return {
        "claim_id": row["claim_id"],
        "submitted_at": row["submitted_at"],
        "updated_at": row["updated_at"],
        "claim": json.loads(row["claim_json"]),
        "evidence_store": (
            json.loads(row["evidence_store_json"])
            if row["evidence_store_json"]
            else None
        ),
        "decision": json.loads(row["decision_json"]),
        "review_status": row["review_status"],
        "reviewer_notes": row["reviewer_notes"],
        "reviewed_at": row["reviewed_at"],
        "latency_ms": row["latency_ms"],
        "mode": row["mode"],
        "audit_events": [
            {
                "id": ev["id"],
                "timestamp": ev["timestamp"],
                "actor": ev["actor"],
                "action": ev["action"],
                "details": json.loads(ev["details_json"]),
            }
            for ev in events
        ],
    }


class VeriClaimStorage:
    """Thread-safe SQLite store for claims, audit events, and perceptual hashes."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is not None:
            candidate = Path(db_path)
            if not candidate.is_absolute():
                candidate = (_REPO_ROOT / candidate).resolve()
        else:
            candidate = get_vericlaim_db_path()
        candidate.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = candidate
        self._init_lock = threading.Lock()
        self._initialized = False

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 3000;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create SQLite schema tables and indexes if absent."""
        with self._init_lock:
            with self._connect() as conn:
                conn.executescript(_SCHEMA_SQL)
            self._initialized = True

    def _ensure_initialized(self) -> None:
        if self._initialized and self.db_path.is_file():
            return
        self.init_db()

    def _fetch_claim_in_conn(
        self,
        conn: sqlite3.Connection,
        claim_id: str,
    ) -> dict[str, Any] | None:
        row = conn.execute(
            "SELECT * FROM claims WHERE claim_id = ?",
            (claim_id,),
        ).fetchone()
        if row is None:
            return None
        events = conn.execute(
            "SELECT id, timestamp, actor, action, details_json "
            "FROM audit_events WHERE claim_id = ? ORDER BY id ASC",
            (claim_id,),
        ).fetchall()
        return _format_claim_record(row, events)

    def save_claim_run(
        self,
        claim: dict[str, Any],
        store: EvidenceStore | None,
        result: DecisionResult,
        *,
        mode: str | None = None,
    ) -> dict[str, Any]:
        """Persist a claim evaluation run and log a system audit event."""
        self._ensure_initialized()
        now = _utc_now_iso()
        resolved_mode = mode or (
            "live" if is_live_letter_source(result.letter_source) else "offline"
        )
        initial_review_status = (
            "pending_review" if result.needs_human_review else "auto_resolved"
        )
        claim_json_str = json.dumps(claim, ensure_ascii=False)
        store_json_str = (
            json.dumps(store.model_dump(exclude_none=True), ensure_ascii=False)
            if store is not None
            else None
        )
        decision_json_str = json.dumps(result.to_submission_dict(), ensure_ascii=False)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT submitted_at FROM claims WHERE claim_id = ?",
                (result.claim_id,),
            ).fetchone()
            submitted_at = existing["submitted_at"] if existing else now

            conn.execute(
                """
                INSERT INTO claims (
                    claim_id, submitted_at, updated_at, claim_json,
                    evidence_store_json, decision_json, decision, route,
                    fraud_score, error_state, review_status, reviewer_notes,
                    reviewed_at, latency_ms, mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
                ON CONFLICT(claim_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    claim_json = excluded.claim_json,
                    evidence_store_json = excluded.evidence_store_json,
                    decision_json = excluded.decision_json,
                    decision = excluded.decision,
                    route = excluded.route,
                    fraud_score = excluded.fraud_score,
                    error_state = excluded.error_state,
                    review_status = excluded.review_status,
                    reviewer_notes = NULL,
                    reviewed_at = NULL,
                    latency_ms = excluded.latency_ms,
                    mode = excluded.mode
                """,
                (
                    result.claim_id,
                    submitted_at,
                    now,
                    claim_json_str,
                    store_json_str,
                    decision_json_str,
                    result.decision,
                    result.route,
                    result.fraud_score,
                    result.error_state,
                    initial_review_status,
                    result.latency_ms,
                    resolved_mode,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events (claim_id, timestamp, actor, action, details_json)
                VALUES (?, ?, 'system', 'claim_evaluated', ?)
                """,
                (
                    result.claim_id,
                    now,
                    json.dumps(
                        {
                            "decision": result.decision,
                            "route": result.route,
                            "review_status": initial_review_status,
                            "fraud_score": result.fraud_score,
                            "error_state": result.error_state,
                            "mode": resolved_mode,
                            "latency_ms": result.latency_ms,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            record = self._fetch_claim_in_conn(conn, result.claim_id)

        assert record is not None
        return record

    def count_claims(self) -> int:
        """Return total number of persisted claims using a lightweight COUNT(*) query."""
        self._ensure_initialized()
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM claims").fetchone()
        return int(row["cnt"]) if row is not None else 0

    def list_claims(
        self,
        *,
        decision: str | None = None,
        review_status: str | None = None,
        route: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return persisted claim summaries ordered by updated_at DESC."""
        self._ensure_initialized()
        clauses: list[str] = []
        params: list[Any] = []
        if decision:
            clauses.append("decision = ?")
            params.append(decision)
        if review_status:
            clauses.append("review_status = ?")
            params.append(review_status)
        if route:
            clauses.append("route = ?")
            params.append(route)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT claim_id, submitted_at, updated_at, decision, route,
                   fraud_score, error_state, review_status, reviewer_notes,
                   reviewed_at, latency_ms, mode, decision_json, claim_json
            FROM claims {where}
            ORDER BY updated_at DESC, claim_id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            dec_payload = json.loads(row["decision_json"])
            claim_payload = json.loads(row["claim_json"])
            results.append(
                {
                    "claim_id": row["claim_id"],
                    "submitted_at": row["submitted_at"],
                    "updated_at": row["updated_at"],
                    "decision": row["decision"],
                    "route": row["route"],
                    "fraud_score": row["fraud_score"],
                    "eligible_amount_eur": dec_payload.get("eligible_amount_eur"),
                    "confidence": dec_payload.get("confidence"),
                    "error_state": row["error_state"],
                    "review_status": row["review_status"],
                    "reviewer_notes": row["reviewer_notes"],
                    "reviewed_at": row["reviewed_at"],
                    "latency_ms": row["latency_ms"],
                    "mode": row["mode"],
                    "policy_id": claim_payload.get("policy_id"),
                }
            )
        return results

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        """Fetch full persisted claim record and ordered audit events."""
        self._ensure_initialized()
        with self._connect() as conn:
            return self._fetch_claim_in_conn(conn, claim_id)

    def record_review_action(
        self,
        claim_id: str,
        action: str,
        reviewer_notes: str = "",
    ) -> dict[str, Any] | None:
        """Apply a human reviewer decision and append an audit event."""
        if action not in REVIEW_ACTIONS:
            raise ValueError(
                f"Unsupported review action '{action}'. "
                f"Expected one of {sorted(REVIEW_ACTIONS)}."
            )
        self._ensure_initialized()
        new_status = REVIEW_ACTIONS[action]
        now = _utc_now_iso()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT review_status FROM claims WHERE claim_id = ?",
                (claim_id,),
            ).fetchone()
            if existing is None:
                return None

            prev_status = existing["review_status"]
            conn.execute(
                """
                UPDATE claims
                SET review_status = ?, reviewer_notes = ?, reviewed_at = ?, updated_at = ?
                WHERE claim_id = ?
                """,
                (new_status, reviewer_notes, now, now, claim_id),
            )
            conn.execute(
                """
                INSERT INTO audit_events (claim_id, timestamp, actor, action, details_json)
                VALUES (?, ?, 'reviewer', ?, ?)
                """,
                (
                    claim_id,
                    now,
                    action,
                    json.dumps(
                        {
                            "previous_review_status": prev_status,
                            "review_status": new_status,
                            "reviewer_notes": reviewer_notes,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            return self._fetch_claim_in_conn(conn, claim_id)

    def save_image_hash(self, claim_id: str, source_ref: str, dhash: str) -> None:
        """Persist an image dhash for future cross-claim duplicate detection."""
        self._ensure_initialized()
        clean_hash = dhash.strip().lower()
        now = _utc_now_iso()
        with self._connect() as conn:
            exists = conn.execute(
                """
                SELECT 1 FROM image_hashes
                WHERE claim_id = ? AND source_ref = ? AND dhash = ?
                """,
                (claim_id, source_ref, clean_hash),
            ).fetchone()
            if exists is None:
                conn.execute(
                    """
                    INSERT INTO image_hashes (claim_id, source_ref, dhash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (claim_id, source_ref, clean_hash, now),
                )

    def find_duplicate_image_hashes(
        self,
        claim_id: str,
        dhash: str,
        max_hamming: int = 5,
    ) -> list[dict[str, Any]]:
        """Find prior image hashes from other claims within Hamming distance threshold."""
        self._ensure_initialized()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT claim_id, source_ref, dhash, created_at
                FROM image_hashes
                WHERE claim_id != ?
                """,
                (claim_id,),
            ).fetchall()

        matches: list[dict[str, Any]] = []
        for row in rows:
            try:
                dist = hamming_distance_hex(dhash, row["dhash"])
            except ValueError:
                continue
            if dist <= max_hamming:
                matches.append(
                    {
                        "claim_id": row["claim_id"],
                        "source_ref": row["source_ref"],
                        "dhash": row["dhash"],
                        "hamming_distance": dist,
                        "created_at": row["created_at"],
                    }
                )
        matches.sort(key=lambda item: (item["hamming_distance"], item["claim_id"]))
        return matches

    def queue_counts(self) -> dict[str, dict[str, int]]:
        """Aggregate claim counts by decision and review_status for /api/metrics."""
        self._ensure_initialized()
        with self._connect() as conn:
            dec_rows = conn.execute(
                "SELECT decision, COUNT(*) AS cnt FROM claims GROUP BY decision"
            ).fetchall()
            rev_rows = conn.execute(
                "SELECT review_status, COUNT(*) AS cnt FROM claims GROUP BY review_status"
            ).fetchall()
        return {
            "by_decision": {r["decision"]: int(r["cnt"]) for r in dec_rows},
            "by_review_status": {r["review_status"]: int(r["cnt"]) for r in rev_rows},
        }
