import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.schemas.portal import PortalAttachment, PortalDecision, ReviewClaim

_SCHEMA = """
CREATE TABLE IF NOT EXISTS portal_claims (
    claim_id TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decision TEXT,
    reason TEXT
);
CREATE TABLE IF NOT EXISTS portal_attachments (
    claim_id TEXT NOT NULL REFERENCES portal_claims(claim_id),
    number INTEGER NOT NULL,
    name TEXT NOT NULL,
    content BLOB NOT NULL,
    PRIMARY KEY (claim_id, number)
);
"""


class PortalClaims:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "portal.sqlite3"
        with closing(self._connect()) as connection:
            connection.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _read(row: sqlite3.Row) -> ReviewClaim:
        claim = ReviewClaim.model_validate_json(row["data"])
        if row["decision"] is None:
            return claim
        return ReviewClaim.model_validate({
            **claim.model_dump(),
            "status": "decided",
            "decided_at": row["decided_at"],
            "decision": row["decision"],
            "reason": row["reason"],
        })

    def create(self, claim: ReviewClaim, files: list[tuple[PortalAttachment, bytes]]) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO portal_claims (claim_id, data, created_at) VALUES (?, ?, ?)",
                (claim.claim_id, claim.model_dump_json(), claim.created_at.isoformat()),
            )
            connection.executemany(
                "INSERT INTO portal_attachments VALUES (?, ?, ?, ?)",
                [(claim.claim_id, file.id, file.name, content) for file, content in files],
            )

    def get(self, claim_id: str) -> ReviewClaim | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM portal_claims WHERE claim_id = ?", (claim_id,),
            ).fetchone()
        return self._read(row) if row else None

    def list(self) -> list[ReviewClaim]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM portal_claims ORDER BY decided_at IS NOT NULL, created_at DESC",
            ).fetchall()
        return [self._read(row) for row in rows]

    def decide(self, claim_id: str, decision: PortalDecision) -> ReviewClaim | None:
        with closing(self._connect()) as connection, connection:
            update = connection.execute(
                "UPDATE portal_claims SET decided_at = ?, decision = ?, reason = ? "
                "WHERE claim_id = ? AND decision IS NULL",
                (datetime.now(timezone.utc).isoformat(), decision.decision, decision.reason, claim_id),
            )
            if update.rowcount != 1:
                return None
            row = connection.execute(
                "SELECT * FROM portal_claims WHERE claim_id = ?", (claim_id,),
            ).fetchone()
            return self._read(row)

    def attachment(self, claim_id: str, number: int) -> tuple[str, bytes] | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT name, content FROM portal_attachments WHERE claim_id = ? AND number = ?",
                (claim_id, number),
            ).fetchone()
        return (row["name"], row["content"]) if row else None
