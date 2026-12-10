# vericlaim.api

> Status: **implemented and tested**: `/health` (`tests/test_smoke.py`), the claim endpoints (`tests/test_api_claims.py`) and the reference endpoints (`tests/test_api_reference.py`).

## Purpose

HTTP interface used by the React frontend and by the demo.

## Inputs/Outputs

| Method | Path | Description |
|---|---|---|
| GET | `/health` | status, version, LLM status (booleans + model name), presence of required resources |
| GET | `/cases` | claims available in `data/` (4 synthetic cases + the sample claim) |
| POST | `/cases/{claim_id}/run` | run the pipeline on one dataset claim, store and return the result |
| POST | `/claims` | submit a new claim (multipart: `claim` JSON + `files`), run, store and return |
| GET | `/claims` | last run of each claim |
| GET | `/claims/{claim_id}` | full result of the last run |
| GET | `/claims/{claim_id}/summary` | compact decision (`RESULTS_EXPECTATIONS.md` format) |
| GET | `/claims/{claim_id}/evidence-store` | EvidenceStore in the official format |
| GET | `/claims/{claim_id}/trace` | steps, latency, tokens, cost, errors |
| GET | `/claims/{claim_id}/letter` | letter to the policyholder |
| GET | `/claims/{claim_id}/runs` | every run of the claim |
| GET | `/policies` | known synthetic policies (form suggestions in the frontend) |
| GET | `/evaluation/reports` | index of the evaluation reports in `results/` (blind ones prefixed `blind-`) |
| GET | `/evaluation/reports/{name}` | one full evaluation report |
| GET | `/docs` | interactive OpenAPI documentation |

Full reference with examples: [docs/api.md](../../../docs/api.md).

## How it works

| File | Content |
|---|---|
| `main.py` | `create_app(settings=None, *, pipeline=None, repository=None)`, `/health`, module-level `app` for uvicorn |
| `services.py` | `Services`: the pipeline and the repository, created on first use |
| `claims.py` | the claim routes and their response models (`CaseInfo`, `ClaimRunResponse`) |
| `reference.py` | read-only routes for the frontend: policies and evaluation reports (`PolicyInfo`, `ReportInfo`); a report is chosen by name only (regex-checked), never by path |

- The pipeline (contract retriever, possibly dense models) is built on the **first claim**, and the database is opened on the **first read or write**. `/health` and app start stay fast and side-effect free.
- `POST /claims` stores the uploaded files flat in `var/uploads/<random id>/`. Attachment paths in the claim JSON are matched **by file name**. `format=auto` chooses `sample` when the claim embeds a `policy` object, otherwise `synthetic` (the `policy_id` is looked up in `policies.json`).

## Design choices

- An app factory, so tests can inject settings, a pipeline and a repository without touching the developer's `.env` or the repository folder.
- `/health` returns **booleans only** for resources and the key. Responses never contain secrets or absolute paths, because paths can reveal the local user name (tested).
- Status is `degraded` when a mandatory resource (data dir, contract, schema) is missing. Missing YOLO weights do not degrade the status because the image agent has a fallback.
- Uploaded file names are sanitized (directories removed, unusual characters replaced): a name cannot escape the upload folder.

## Error handling

| Condition | HTTP |
|---|---|
| claim JSON invalid or not an object | 422 |
| claim rejected at intake (`invalid_input`) | 422, body = `ClaimRunResponse` with the errors (the run is stored) |
| more than 10 files, or a file over 10 MiB | 413 |
| unknown case or claim | 404 |
| database unavailable on a read | 503 |
| database unavailable on a write | 200 with `stored: false` (the decision is unchanged) |

Unexpected errors return 500 without stack traces in the response body.

## How to run/test

```powershell
cd backend
uvicorn vericlaim.api.main:app --reload
curl.exe http://127.0.0.1:8000/health
curl.exe -X POST http://127.0.0.1:8000/cases/CLM-SYN-001/run
curl.exe http://127.0.0.1:8000/claims/CLM-SYN-001/summary
pytest tests/test_smoke.py tests/test_api_claims.py tests/test_api_reference.py
```

## Limitations

- No authentication: this is a local prototype only.
- Claims are processed inside the request (a few ms without LLM, a few seconds with it); there is no job queue.
