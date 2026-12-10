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

## Claim endpoints

Responses never contain secrets, local paths or raw documents. The exact schemas are in `/docs`.

### `GET /cases`

Claims shipped in `data/` that can be run directly.

```json
[
  { "claim_id": "CLM-SYN-001", "source": "synthetic", "incident_type": "collision", "description": "Lateral impact while parking." },
  { "claim_id": "CLM-DEMO-001", "source": "sample", "incident_type": null, "description": "Choc lateral gauche lors d'une manoeuvre de stationnement." }
]
```

### `POST /cases/{claim_id}/run`

Runs the pipeline on one dataset claim (`CLM-SYN-001`…`004` or `CLM-DEMO-001`), stores the run and returns a `ClaimRunResponse`. Unknown id: `404`.

```json
{
  "stored": true,
  "run_id": 1,
  "summary": {
    "claim_id": "CLM-SYN-001",
    "decision": "covered",
    "route": "automatic",
    "fraud_score": 0.0,
    "fraud_risk": "low",
    "fraud_signals": [],
    "eligible_amount_eur": 1550.0,
    "citations": ["ev-form-incident-date", "ev-policy-coverage", "ev-policy-period", "ev-contract-c-01",
                  "ev-pdf-estimate-amount", "ev-policy-deductible", "ev-contract-c-05", "C-01", "C-05"],
    "clause_ids": ["C-01", "C-05"],
    "confidence": 0.95,
    "needs_human_review": false,
    "explanation": "The collision occurred within the policy period and collision damage is covered. The eligible amount is the repair estimate minus the deductible: 1550 EUR.",
    "error_states": [],
    "trace_id": "tr-3f2a9c1b7d4e"
  },
  "result": { "claim_id": "CLM-SYN-001", "evidence_store": { "...": "..." }, "decision": { "...": "..." },
              "letter": { "...": "..." }, "errors": [], "trace": { "...": "..." },
              "contradictions": [], "fraud_signals": [], "arbiter_method": "rules",
              "rule_decision": { "...": "..." }, "guardrails_applied": [], "letter_method": "template" }
}
```

| `summary` field | Meaning |
|---|---|
| `decision` | `covered`, `not_covered` or `undetermined` |
| `route` | `automatic`, `human_review` or `fraud_review` |
| `fraud_score`, `fraud_risk`, `fraud_signals` | noisy-OR score, level and readable signals (never proof of fraud) |
| `citations` | cited evidence ids, then the contract clauses |
| `needs_human_review` | `true` for any route other than `automatic` |
| `error_states` | explicit error states of the run (see [error-states.md](error-states.md)) |
| `trace_id` | id of the trace returned by `/claims/{id}/trace` |

### `POST /claims`

Submits a new claim. Multipart form:

| Field | Required | Content |
|---|---|---|
| `claim` | yes | claim JSON, sample format (embedded `policy`) or synthetic format (`policy_id`) |
| `files` | no | attachments, at most 10 files of 10 MiB each |
| `format` | no | `auto` (default), `sample` or `synthetic` |

Attachment paths in the claim are matched **by file name** with the uploaded files. A listed file that is not uploaded is reported as `invalid_input`, and the claim is not paid automatically.

```powershell
curl.exe -X POST http://127.0.0.1:8000/claims `
  -F "claim=<data/sample-claim/claim.json" `
  -F "files=@data/sample-claim/repair-estimate.txt" `
  -F "files=@data/sample-claim/damage-left-side.svg"
```

Responses: `200` with a `ClaimRunResponse`; `422` when the JSON is invalid, or when the claim is rejected at intake (the body is then a `ClaimRunResponse` with `summary.error_states = ["invalid_input"]`); `413` when there are too many files or a file is too large.

### Stored results

| Method | Path | Returns |
|---|---|---|
| GET | `/claims?limit=100` | last run of each claim (`StoredRun` rows: ids, decision, route, risk, amount, error states, time) |
| GET | `/claims/{claim_id}` | full `ClaimResult` of the last run |
| GET | `/claims/{claim_id}/summary` | `DecisionSummary` |
| GET | `/claims/{claim_id}/evidence-store` | EvidenceStore conforming to `contracts/evidence-store.schema.json` |
| GET | `/claims/{claim_id}/trace` | `ClaimTrace`: steps with status, latency, attempts, fallback, tokens, cost, error state |
| GET | `/claims/{claim_id}/letter` | `Letter` (French) |
| GET | `/claims/{claim_id}/runs` | every run of the claim, most recent first |

Unknown claim: `404`. Database unavailable: `503`. If the database fails while a claim is processed, the result is still returned with `stored: false`.

## Reference endpoints

Read-only data used by the frontend (`api/reference.py`).

| Method | Path | Returns |
|---|---|---|
| GET | `/policies` | `PolicyInfo` list from `data/synthetic-dataset/policies.json`: policy id, product, coverages, deductible, validity period |
| GET | `/evaluation/reports` | `ReportInfo` list of the JSON reports in `results/` (blind reports from `results/blind/` are named `blind-eval-…`): split, mode, fault, case count, decision / routing accuracy, exact match, unsafe payments |
| GET | `/evaluation/reports/{name}` | full evaluation report (`config`, `metrics`, `outcomes`) |

A report name must match `^(blind-)?eval-[a-z0-9_-]+$`; anything else, or a missing report, gives `404`. No file path is accepted or returned.

## CORS

Allowed origins come from `CORS_ORIGINS` (default: the Vite dev server on port 5173).
