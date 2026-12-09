# vericlaim.storage

> Status: skeleton (to be implemented).

## Purpose

Persist claims, EvidenceStores, decisions, letters and traces so that results can be listed, reloaded and audited.

## Inputs/Outputs

- **Input**: `ClaimResult` objects.
- **Output**: rows in SQLite (`DB_PATH`, default `var/vericlaim.db`) and Pydantic objects when reading back.

## How it works

Standard-library `sqlite3`. JSON payloads are stored in TEXT columns, with indexed columns for `claim_id`, decision, route and timestamps. The schema is created on first use.

## Design choices

SQLite needs no server and fits a one-machine demo. The database file is git-ignored (`var/`, `*.db`).

## Error handling

Write failures are logged and reported in the trace. A storage error never changes a decision.

## How to run/test

`pytest tests/storage` (uses a temporary database).

## Limitations

Single writer. No migrations framework: the schema is versioned by hand.
