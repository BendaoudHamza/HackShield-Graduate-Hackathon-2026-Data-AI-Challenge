"""Local persistence: SQLite-backed caches for deterministic heavy work.

All state lives under the gitignored ``var/`` directory. Cache keys are supplied by the
caller and derived from file content, so replacing a file invalidates its entry without
extra bookkeeping.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from vericlaim.agents.image_agent_photo import Detection
from vericlaim.contracts.decision import ClaimDecision

_SCHEMA = """
CREATE TABLE IF NOT EXISTS image_detections (
    cache_key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)
"""

_SCHEMA_RUNS = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decision TEXT NOT NULL,
    route TEXT NOT NULL,
    fraud_score REAL NOT NULL,
    payload TEXT NOT NULL)
"""


def append_jsonl(path: Path, payload: dict) -> None:
    """Append one JSON line to ``path``, creating parent directories."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


class RunStore:
    """SQLite-backed run history for processed claims."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(self.path))
        self._connection.execute(_SCHEMA_RUNS)
        self._connection.commit()

    def record(self, decision: ClaimDecision) -> str:
        """Store one decision and return its generated run identifier."""
        run_id = uuid.uuid4().hex
        self._connection.execute(
            "INSERT INTO runs (run_id, claim_id, decision, route, fraud_score, "
            "payload) VALUES (?, ?, ?, ?, ?, ?)",
            (
                run_id,
                decision.claim_id,
                decision.decision.value,
                decision.route.value,
                decision.fraud_score,
                decision.model_dump_json(),
            ),
        )
        self._connection.commit()
        return run_id

    def count(self) -> int:
        row = self._connection.execute("SELECT COUNT(*) FROM runs").fetchone()
        return int(row[0]) if row else 0

    def list_runs(self, limit: int = 50) -> list[dict]:
        """Stored decisions, newest first, with their creation time."""
        rows = self._connection.execute(
            "SELECT payload, created_at FROM runs ORDER BY rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
        results: list[dict] = []
        for payload, created_at in rows:
            data = json.loads(payload)
            data["created_at"] = created_at
            results.append(data)
        return results

    def get(self, run_id: str) -> dict | None:
        """Stored decision payload for ``run_id``, or ``None`` when unknown."""
        row = self._connection.execute(
            "SELECT payload FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "RunStore":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


class ImageCache:
    """Content-hash keyed cache of detector results."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(self.path))
        self._connection.execute(_SCHEMA)
        self._connection.commit()

    def get(self, key: str) -> list[Detection] | None:
        """Cached detections for ``key``, or ``None`` on a miss."""
        row = self._connection.execute(
            "SELECT payload FROM image_detections WHERE cache_key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return None
        return [Detection.model_validate(item) for item in json.loads(row[0])]

    def put(self, key: str, detections: list[Detection]) -> None:
        """Store detections for ``key``, replacing any previous entry."""
        payload = json.dumps(
            [item.model_dump(mode="json") for item in detections]
        )
        self._connection.execute(
            "INSERT OR REPLACE INTO image_detections (cache_key, payload) "
            "VALUES (?, ?)",
            (key, payload),
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "ImageCache":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
