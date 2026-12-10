# backend/tests

> Status: smoke, schema, tracing and LLM client tests implemented (51 offline tests + 1 opt-in live test).

## Purpose

Automated pytest checks of the backend: configuration, API, and later each agent, the orchestrator and the 4 reference cases.

## Inputs/Outputs

- **Inputs**: the versioned repository data (`data/`, `contracts/`).
- **Outputs**: pass/fail report. Tests write nothing to the repository.

## How it works

| File | Checks |
|---|---|
| `test_smoke.py` | default paths exist, relative paths are resolved against the repo root, CORS parsing, `/health` returns 200, the API key never appears in the response or in `repr(settings)` |
| `test_schemas.py` | the real data files parse (sample claim, 4 synthetic claims + policies, expected EvidenceStore, expected results); our export equals the organizers' EvidenceStore and passes the JSON Schema; invalid values are rejected by **both** Pydantic and jsonschema; duplicate ids, unknown fields, uncited statements and incoherent decisions are rejected; vocabularies match the official schema; trace totals add up |
| `test_tracing.py` | step latency, `failed`/`timeout` capture with re-raise, fallback/error/skip fields, usage accumulation, message truncation, isolation of parallel steps (`asyncio.gather`) |
| `test_llm_client.py` | scripted fake provider: parsing, call parameters, code fences, repair retry, output error, transient retries, timeouts, non-retryable 401, key redaction, disabled/keyless behavior, sync and async fallbacks, usage attached to the trace; **live** OpenRouter test (opt-in) |

Live tests are marked `@pytest.mark.live` and skipped unless `VERICLAIM_LIVE_LLM=1`:

```powershell
$env:VERICLAIM_LIVE_LLM = "1"; pytest -m live -v; Remove-Item Env:VERICLAIM_LIVE_LLM
```

Tests build `Settings(_env_file=None, ...)`, so they **do not depend on the developer's local `.env`**.

## Design choices

- `fastapi.testclient.TestClient` (httpx) runs the app in-process, with no server.
- `pytest-asyncio` in `auto` mode for the async agents.
- LLM calls are mocked or use the deterministic fallback, so the suite is offline, free and reproducible.

## Error handling

A failing test prints the assertion detail (`-ra` summary is enabled in `pyproject.toml`).

## How to run/test

```powershell
cd backend
pytest                 # whole suite
pytest -k health -v    # one test by name
```

## Limitations

ML tests (YOLO, embeddings) are skipped when the `ml` extra or the weights are not installed.
