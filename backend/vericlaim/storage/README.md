# vericlaim.storage

> Status: **implemented and tested** (`tests/test_storage.py`).

## Purpose

Persist every pipeline run (EvidenceStore, decision, letter, errors, trace) so results can be listed, reloaded and audited.

## Inputs/Outputs

- `ClaimRepository(db_path)`: opens or creates the database (`DB_PATH`, default `var/vericlaim.db`).
- `save(result)` → `StoredRun` (index row)
- `latest(claim_id)` → `ClaimResult | None`: last run of a claim
- `get_run(run_id)` → `ClaimResult | None`
- `list_latest(limit=100)` → `list[StoredRun]`: last run of each claim, most recent first
- `history(claim_id)` → `list[StoredRun]`: every run of a claim, most recent first
- `StorageError`: raised on any database failure

## How it works

One table, `claim_runs`, with one row per run:

| Column | Content |
|---|---|
| `run_id` | auto-increment key |
| `claim_id`, `trace_id` (unique), `created_at` | identification |
| `coverage_decision`, `route`, `fraud_risk`, `fraud_score`, `eligible_amount_eur`, `error_states` | index columns used for listing |
| `payload` | the full `ClaimResult` as JSON |

- An index on `(claim_id, run_id)` makes "last run of a claim" cheap.
- The layout version is stored in `PRAGMA user_version` (`SCHEMA_VERSION = 1`).
- A new short-lived connection is opened per operation. It commits on success and rolls back on error, so one repository can be shared by API workers.

## Design choices

- **Standard-library `sqlite3`**: no server, no ORM, and it fits a one-machine demo. The database file is git-ignored (`var/`, `*.db`).
- **Full payload as JSON**: reading back gives exactly the `ClaimResult` that was produced (lossless round trip, tested). The columns are only an index.
- **Append-only runs**: re-running a claim keeps the history; the API shows the last run.
- **Unique `trace_id`**: the same run cannot be stored twice.

## Error handling

Every `sqlite3` error becomes a `StorageError` with a short message. The API logs it and still returns the result (`stored: false`). **A storage error never changes a decision.** Read endpoints answer `503` when the database is unavailable.

## How to run/test

```powershell
cd backend
python -m vericlaim.orchestrator --save       # store the 5 dataset runs
pytest tests/test_storage.py -v               # uses a temporary database
```

## Limitations

- Single writer at a time (SQLite lock, 10 s timeout).
- No migration framework: the layout is versioned by hand with `user_version`.
- Uploaded files are kept in `var/uploads/` and never cleaned up automatically.
