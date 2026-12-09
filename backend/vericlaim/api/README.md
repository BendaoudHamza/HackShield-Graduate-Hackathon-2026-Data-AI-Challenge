# vericlaim.api

> Status: `GET /health` implemented. Claim endpoints are added with the orchestrator.

## Purpose

HTTP interface used by the React frontend and by the demo.

## Inputs/Outputs

| Method | Path | Description |
|---|---|---|
| GET | `/health` | status, version, LLM status (booleans + model name), presence of required resources |
| GET | `/docs` | interactive OpenAPI documentation |

Full reference: [docs/api.md](../../../docs/api.md).

## How it works

`main.py` exposes `create_app(settings=None)`, a factory that builds the app (CORS from `CORS_ORIGINS`, routes), and a module-level `app` used by uvicorn. Tests build isolated apps with their own `Settings`.

## Design choices

- An app factory, so tests can inject settings without touching the developer's `.env`.
- `/health` returns **booleans only** for resources and the key. It never returns secrets or absolute paths, because paths can reveal the local user name.
- Status is `degraded` when a mandatory resource (data dir, contract, schema) is missing. Missing YOLO weights do not degrade the status because the image agent has a fallback.

## Error handling

Pydantic validation errors return 422. Unexpected errors return 500 without stack traces in the response body.

## How to run/test

```powershell
cd backend
uvicorn vericlaim.api.main:app --reload
curl.exe http://127.0.0.1:8000/health
pytest tests/test_smoke.py
```

## Limitations

No authentication: this is a local prototype only.
