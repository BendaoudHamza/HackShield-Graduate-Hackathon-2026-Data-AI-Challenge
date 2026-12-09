"""Bounded, thread-safe run history that survives server restarts.

Every claim check produces a "run record" (the raw claim, the EvidenceStore, the decision and
any human review). Records live in memory for fast access and are mirrored to one JSON file
per run, so the review queue and "Recent checks" come back after a restart. Only the newest
``max_runs`` are kept; older files are deleted.
"""

from __future__ import annotations

from collections import OrderedDict
import json
import os
from pathlib import Path
import re
import threading
from typing import Any
import uuid

_RUN_ID_RE = re.compile(r"^[a-f0-9]{6,32}$")


class RunStore:
    def __init__(self, directory: Path | None, max_runs: int = 200) -> None:
        self.directory = directory
        self.max_runs = max_runs
        self._runs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._lock = threading.Lock()
        if directory is not None:
            directory.mkdir(parents=True, exist_ok=True)
            self._load()

    # ---------- persistence ----------

    def _path(self, run_id: str) -> Path:
        assert self.directory is not None
        return self.directory / f"{run_id}.json"

    def _load(self) -> None:
        assert self.directory is not None
        records: list[dict[str, Any]] = []
        for f in self.directory.glob("*.json"):
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue  # corrupt or half-written file: skip it
            if isinstance(rec, dict) and _RUN_ID_RE.match(str(rec.get("run_id", ""))):
                records.append(rec)
        records.sort(key=lambda r: str(r.get("timestamp", "")))
        for rec in records[-self.max_runs :]:
            self._runs[rec["run_id"]] = rec

    def _write(self, record: dict[str, Any]) -> None:
        if self.directory is None:
            return
        target = self._path(record["run_id"])
        tmp = target.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, target)
        except OSError:
            tmp.unlink(missing_ok=True)  # persistence is best-effort; memory copy stays valid

    def _delete(self, run_id: str) -> None:
        if self.directory is not None:
            self._path(run_id).unlink(missing_ok=True)

    # ---------- public API ----------

    def add(self, record: dict[str, Any]) -> None:
        with self._lock:
            self._runs[record["run_id"]] = record
            self._runs.move_to_end(record["run_id"])
            evicted: list[str] = []
            while len(self._runs) > self.max_runs:
                old_id, _ = self._runs.popitem(last=False)
                evicted.append(old_id)
            self._write(record)
            for old_id in evicted:
                self._delete(old_id)

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._runs.get(run_id)

    def update_review(self, run_id: str, disposition: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self._runs.get(run_id)
            if rec is None:
                return None
            rec["decision"]["human_review_disposition"] = disposition
            self._write(rec)
            return rec

    def newest_first(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(self._runs.values()))

    def __contains__(self, run_id: object) -> bool:
        with self._lock:
            return run_id in self._runs

    def __len__(self) -> int:
        with self._lock:
            return len(self._runs)


def summarize(record: dict[str, Any]) -> dict[str, Any]:
    """Small card-sized view of a run for lists (no EvidenceStore, no letter)."""
    d = record.get("decision", {})
    return {
        "run_id": record.get("run_id"),
        "timestamp": record.get("timestamp"),
        "claim_id": d.get("claim_id"),
        "source_claim_id": record.get("source_claim_id"),
        "perturbation": record.get("perturbation"),
        "decision": d.get("decision"),
        "route": d.get("route"),
        "fraud_score": d.get("fraud_score"),
        "eligible_amount_eur": d.get("eligible_amount_eur"),
        "needs_human_review": d.get("needs_human_review"),
        "reviewed": bool(d.get("human_review_disposition")),
    }
