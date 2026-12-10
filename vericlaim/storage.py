"""SQLite case database (var/vericlaim.sqlite3, git-ignored).

Every dossier is persisted with everything needed to reopen it later:
  cases   : form values (input_json), searchable summary columns, full result (EvidenceStore,
            specialist outputs, verification, decision, letter) in result_json
  files   : every uploaded piece (photos, devis, constat, contrat, carte grise, identite, audio) as a BLOB
            with its role, size and sha256
  reports : the generated PDF "dossier de decision" as a BLOB
  events  : every pipeline stage (a failure leaves an exploitable state)
  reviews : human reviews, appended (they never overwrite the machine output)
Set VERICLAIM_DB_STORE_FILES=off to keep only paths + hashes (no BLOB copies)."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .config import STATE_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (claim_id TEXT PRIMARY KEY, created REAL, updated REAL, status TEXT,
  route TEXT, decision TEXT, input_json TEXT, result_json TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id TEXT, ts REAL, stage TEXT,
  status TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id TEXT, ts REAL, reviewer TEXT,
  action TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id TEXT, kind TEXT, role TEXT, view TEXT,
  filename TEXT, size INTEGER, sha256 TEXT, stored_path TEXT, content BLOB, created REAL);
CREATE INDEX IF NOT EXISTS files_claim ON files(claim_id);
CREATE INDEX IF NOT EXISTS files_sha ON files(sha256);
CREATE TABLE IF NOT EXISTS reports (claim_id TEXT PRIMARY KEY, created REAL, size INTEGER, content BLOB);
"""
# Columns copied out of result_json so the dossier list and dashboard can filter/sort in SQL
# without parsing every JSON blob. The JSON stays the source of truth.
SUMMARY_COLS = {"source": "TEXT", "policy_id": "TEXT", "incident_date": "TEXT", "incident_type": "TEXT",
                "declared_amount": "REAL", "verification_score": "REAL", "verification_status": "TEXT",
                "fraud_score": "REAL", "eligible_amount": "REAL"}
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf",
        ".txt": "text/plain", ".md": "text/plain", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".webm": "audio/webm",
        ".flac": "audio/flac", ".svg": "image/svg+xml"}


class CaseStore:
    def __init__(self, path: Path | str = STATE_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)
            have = {r[1] for r in c.execute("PRAGMA table_info(cases)")}
            for col, typ in SUMMARY_COLS.items():  # migrate databases created by v1-v4
                if col not in have:
                    c.execute(f"ALTER TABLE cases ADD COLUMN {col} {typ}")
            if "phash" not in {r[1] for r in c.execute("PRAGMA table_info(files)")}:
                c.execute("ALTER TABLE files ADD COLUMN phash TEXT")
        self.store_blobs = os.environ.get("VERICLAIM_DB_STORE_FILES", "on").lower() != "off"

    def _conn(self):
        # One short-lived connection per call: sqlite3 connections cannot be shared between the
        # web server's threads. timeout=10 waits for a concurrent writer instead of failing.
        return sqlite3.connect(self.path, timeout=10)

    def event(self, claim_id: str, stage: str, status: str, detail: Any = None) -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO events(claim_id, ts, stage, status, detail) VALUES (?,?,?,?,?)",
                      (claim_id, time.time(), stage, status, json.dumps(detail, default=str)[:20000]))

    def save(self, claim_id: str, status: str, claim: dict, result: dict | None, base_dir: Path | str | None = None) -> None:
        now = time.time()
        res = result or {}
        dec = res.get("decision") or {}
        inc = claim.get("incident") or {}
        ver = res.get("verification") or {}
        summary = {"source": claim.get("reported_by") or ("demo" if str(claim_id).startswith("CLM-SYN") else "cli"),
                   "policy_id": claim.get("policy_id"), "incident_date": inc.get("date"), "incident_type": inc.get("type"),
                   "declared_amount": _num(claim.get("estimated_amount_eur")), "verification_score": _num(ver.get("score")),
                   "verification_status": ver.get("status"), "fraud_score": _num(dec.get("fraud_score")),
                   "eligible_amount": _num(dec.get("eligible_amount_eur"))}
        with self._lock, self._conn() as c:
            c.execute(f"""INSERT INTO cases(claim_id, created, updated, status, route, decision, input_json, result_json,
                         {", ".join(summary)}) VALUES (?,?,?,?,?,?,?,?,{",".join("?" * len(summary))})
                         ON CONFLICT(claim_id) DO UPDATE SET updated=excluded.updated,
                         status=excluded.status, route=excluded.route, decision=excluded.decision,
                         input_json=excluded.input_json, result_json=excluded.result_json,
                         {", ".join(f"{k}=excluded.{k}" for k in summary)}""",
                      (claim_id, now, now, status, dec.get("route"), dec.get("decision"),
                       json.dumps(claim, default=str), json.dumps(result, default=str) if result else None,
                       *summary.values()))
            if base_dir is not None:
                self._save_files(c, claim_id, claim, Path(base_dir), now)
            pdf = res.get("report_pdf")
            if pdf and Path(pdf).is_file():
                data = Path(pdf).read_bytes()
                c.execute("INSERT OR REPLACE INTO reports(claim_id, created, size, content) VALUES (?,?,?,?)",
                          (claim_id, now, len(data), sqlite3.Binary(data)))

    def _save_files(self, c, claim_id: str, claim: dict, base: Path, now: float) -> None:
        c.execute("DELETE FROM files WHERE claim_id=?", (claim_id,))  # a re-run replaces the set of pieces
        for a in claim.get("attachments") or []:
            a = a if isinstance(a, dict) else {"path": str(a)}
            p = Path(a.get("path", ""))
            p = p if p.is_absolute() else base / p
            if not p.is_file():
                c.execute("INSERT INTO files(claim_id, kind, role, view, filename, size, sha256, stored_path, content, created)"
                          " VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (claim_id, a.get("type"), a.get("role"), a.get("view"), p.name, 0, None, str(p), None, now))
                continue
            # The file bytes are copied INTO the database: the upload folder can be cleaned
            # and the dossier can still be reopened and audited later, exactly as received.
            # sha256 proves the piece was not modified; phash feeds the reused-photo check.
            data = p.read_bytes()
            ph = None
            if a.get("type") == "image":
                from .duplicates import dhash
                ph = dhash(p)
            c.execute("INSERT INTO files(claim_id, kind, role, view, filename, size, sha256, stored_path, content, created, phash)"
                      " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (claim_id, a.get("type"), a.get("role"), a.get("view"), p.name, len(data),
                       hashlib.sha256(data).hexdigest(), str(p), sqlite3.Binary(data) if self.store_blobs else None, now, ph))

    # ------------------------------------------------------------------ dossier browser
    def list(self, q: str = "", limit: int = 200) -> list[dict]:
        sql = """SELECT c.claim_id, c.created, c.updated, c.status, c.route, c.decision, c.source, c.policy_id,
                        c.incident_date, c.incident_type, c.declared_amount, c.verification_score, c.verification_status,
                        c.fraud_score, c.eligible_amount,
                        (SELECT COUNT(*) FROM files f WHERE f.claim_id=c.claim_id),
                        (SELECT COUNT(*) FROM reports r WHERE r.claim_id=c.claim_id),
                        (SELECT COUNT(*) FROM reviews v WHERE v.claim_id=c.claim_id)
                 FROM cases c"""
        args: list = []
        if q:
            # Parameters (?) and never string formatting: the search box is user input.
            sql += " WHERE c.claim_id LIKE ? OR c.policy_id LIKE ? OR c.route LIKE ? OR c.verification_status LIKE ?"
            args = [f"%{q}%"] * 4
        sql += " ORDER BY c.updated DESC LIMIT ?"
        args.append(int(limit))
        keys = ["claim_id", "created", "updated", "status", "route", "decision", "source", "policy_id", "incident_date",
                "incident_type", "declared_amount", "verification_score", "verification_status", "fraud_score",
                "eligible_amount", "n_files", "has_report", "n_reviews"]
        with self._conn() as c:
            rows = c.execute(sql, args).fetchall()
        return [dict(zip(keys, r)) | {"has_report": bool(r[16])} for r in rows]

    def files(self, claim_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT id, kind, role, view, filename, size, sha256, content IS NOT NULL FROM files "
                             "WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()
        return [{"id": r[0], "kind": r[1], "role": r[2], "view": r[3], "filename": r[4], "size": r[5], "sha256": r[6],
                 "stored": bool(r[7])} for r in rows]

    def file_content(self, claim_id: str, file_id: int) -> tuple[str, bytes] | None:
        with self._conn() as c:
            r = c.execute("SELECT filename, content, stored_path FROM files WHERE claim_id=? AND id=?",
                          (claim_id, int(file_id))).fetchone()
        if not r:
            return None
        if r[1] is not None:
            return r[0], bytes(r[1])
        p = Path(r[2] or "")
        return (r[0], p.read_bytes()) if p.is_file() else None

    def image_fingerprints(self, exclude_claim: str) -> list[dict]:
        """Photos of the other WEB dossiers (demo / evaluation dossiers share pictures on purpose)."""
        with self._conn() as c:
            rows = c.execute("""SELECT f.claim_id, f.filename, f.sha256, f.phash, k.policy_id, k.incident_date FROM files f JOIN cases k
                                ON k.claim_id = f.claim_id WHERE f.kind='image' AND f.sha256 IS NOT NULL
                                AND f.claim_id != ? AND k.source = 'web'""", (exclude_claim,)).fetchall()
        return [{"claim_id": r[0], "filename": r[1], "sha256": r[2], "phash": r[3], "policy_id": r[4],
                 "incident_date": r[5]} for r in rows]

    def dashboard(self) -> dict:
        """Aggregates for the 'Dossiers enregistres' dashboard."""
        with self._conn() as c:
            q = lambda sql, *a: c.execute(sql, a).fetchall()  # noqa: E731
            tot = q("""SELECT COUNT(*), COALESCE(SUM(declared_amount),0), COALESCE(SUM(eligible_amount),0),
                       AVG(verification_score), AVG(fraud_score) FROM cases""")[0]
            by_route = q("SELECT COALESCE(route,'?'), COUNT(*) FROM cases GROUP BY 1 ORDER BY 2 DESC")
            by_dec = q("SELECT COALESCE(decision,status), COUNT(*) FROM cases GROUP BY 1 ORDER BY 2 DESC")
            by_ver = q("SELECT COALESCE(verification_status,'-'), COUNT(*) FROM cases GROUP BY 1 ORDER BY 2 DESC")
            by_src = q("SELECT COALESCE(source,'?'), COUNT(*) FROM cases GROUP BY 1 ORDER BY 2 DESC")
            fraud = [r[0] for r in q("SELECT fraud_score FROM cases WHERE fraud_score IS NOT NULL")]
            per_day = q("SELECT date(created,'unixepoch','localtime'), COUNT(*) FROM cases GROUP BY 1 ORDER BY 1 DESC LIMIT 14")
            reused = q("SELECT COUNT(DISTINCT claim_id) FROM cases WHERE result_json LIKE '%photo_reused%'")[0][0]
            reviewed = q("SELECT COUNT(DISTINCT claim_id) FROM reviews")[0][0]
        bins = [0] * 10
        for f in fraud:
            bins[min(int(f * 10), 9)] += 1
        return {"total": tot[0], "declared_total": round(tot[1], 2), "eligible_total": round(tot[2], 2),
                "avg_verification": None if tot[3] is None else round(tot[3], 1),
                "avg_fraud": None if tot[4] is None else round(tot[4], 3),
                "by_route": by_route, "by_decision": by_dec, "by_verification": by_ver, "by_source": by_src,
                "fraud_hist": bins, "per_day": per_day[::-1], "reused_photo_dossiers": reused, "reviewed": reviewed}

    def report(self, claim_id: str) -> bytes | None:
        with self._conn() as c:
            r = c.execute("SELECT content FROM reports WHERE claim_id=?", (claim_id,)).fetchone()
        return bytes(r[0]) if r and r[0] is not None else None

    def save_report(self, claim_id: str, data: bytes) -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT OR REPLACE INTO reports(claim_id, created, size, content) VALUES (?,?,?,?)",
                      (claim_id, time.time(), len(data), sqlite3.Binary(data)))

    def stats(self) -> dict:
        with self._conn() as c:
            n = c.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
            by = dict(c.execute("SELECT COALESCE(route,'?'), COUNT(*) FROM cases GROUP BY route").fetchall())
            nf, sz = c.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM files").fetchone()
            nr = c.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
        return {"dossiers": n, "by_route": by, "files": nf, "files_bytes": sz, "reports": nr, "db": str(self.path)}

    def get(self, claim_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT claim_id, status, route, decision, result_json, updated FROM cases WHERE claim_id=?",
                            (claim_id,)).fetchone()
            if not row:
                return None
            ev = c.execute("SELECT ts, stage, status, detail FROM events WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()
            rv = c.execute("SELECT ts, reviewer, action, note FROM reviews WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()
        return {"claim_id": row[0], "status": row[1], "route": row[2], "decision": row[3],
                "result": json.loads(row[4]) if row[4] else None, "updated": row[5],
                "events": [{"ts": t, "stage": s, "status": st, "detail": json.loads(d)} for t, s, st, d in ev],
                "reviews": [{"ts": t, "reviewer": r, "action": a, "note": n} for t, r, a, n in rv]}

    def queue(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("""SELECT claim_id, status, route, decision, updated FROM cases
                                WHERE route IN ('human_review','fraud_review') OR status != 'done'
                                ORDER BY updated DESC""").fetchall()
            reviewed = {r[0] for r in c.execute("SELECT DISTINCT claim_id FROM reviews").fetchall()}
        return [{"claim_id": r[0], "status": r[1], "route": r[2], "decision": r[3], "updated": r[4],
                 "reviewed": r[0] in reviewed} for r in rows]

    def review(self, claim_id: str, reviewer: str, action: str, note: str) -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO reviews(claim_id, ts, reviewer, action, note) VALUES (?,?,?,?,?)",
                      (claim_id, time.time(), reviewer, action, note))


def _num(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None
