# API reference

Base URL (local): `http://127.0.0.1:8000`. Interactive docs: `/docs` (Swagger) and `/redoc`.

## `GET /health`

Liveness/readiness probe. It **never** returns secrets or filesystem paths.

Response `200`:

```json
{
  "status": "ok",
  "version": "0.1.0",
  "llm": { "enabled": true, "configured": false, "model": "openrouter/openai/gpt-4o-mini" },
  "resources": { "data_dir": true, "contract": true, "schema": true, "yolo_weights": false }
}
```

| Field | Meaning |
|---|---|
| `status` | `ok` if data dir, contract and schema are present, else `degraded` |
| `llm.enabled` | value of `LLM_ENABLED` |
| `llm.configured` | `true` if enabled **and** an API key is set (the key itself is never returned) |
| `llm.model` | LiteLLM model identifier |
| `resources.*` | presence of each required file (YOLO weights are optional) |

## Claim endpoints *(planned)*

Endpoints to submit a claim, get its result, list claims and read a claim trace are added with the orchestrator and documented here.

## CORS

Allowed origins come from `CORS_ORIGINS` (default: the Vite dev server on port 5173).
