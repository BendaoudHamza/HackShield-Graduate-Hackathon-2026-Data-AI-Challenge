"""Local persistence: SQLite-backed caches for deterministic heavy work.

All state lives under the gitignored ``var/`` directory. Cache keys are supplied by the
caller and derived from file content, so replacing a file invalidates its entry without
extra bookkeeping.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from vericlaim.agents.image_agent_photo import Detection

_SCHEMA = """
CREATE TABLE IF NOT EXISTS image_detections (
    cache_key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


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
