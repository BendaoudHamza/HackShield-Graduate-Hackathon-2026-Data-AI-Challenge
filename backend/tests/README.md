# backend/tests

> Status: smoke, schema, tracing, LLM client, RAG, input-agent, analysis-agent, decision, image, orchestrator, storage, claim API, reference API, evaluation and adversarial tests implemented (271 offline tests + 2 opt-in live tests).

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
| `test_rag.py` | clause chunking of the real contract, malformed contracts, tokenization and stemming, BM25 top hit for the 4 cases (C-01/C-01/C-01/C-02) and for finding queries (C-03/C-04/C-05), empty results for unrelated queries, hybrid retrieval across languages and reranking (fake models), evidences valid against the official schema, BM25 fallback when models cannot load; **live** test with the real bge models (opt-in) |
| `test_agents_input.py` | intake (4 cases + sample accepted; invalid claim rejected; missing file and unknown policy flagged), classifier (kinds, absence evidences, SVG not raster, unknown types), form (exact values, policy period, coverage normalization), document (regex on the real estimate, FR/EN number formats, grounded LLM extraction, **hallucinated amount rejected**, corrupted/empty/incomplete documents), contract (required clauses per case, no-hit error), and the merge of all outputs into a schema-valid store for the 4 cases |
| `test_agents_analysis.py` | consistency status, fraud risk and signal codes for the 4 cases; case 003 details (values, cited evidences, exact noisy-OR score, no accusatory wording); case 004 unrelated estimate not compared; C-04 triggered only for suspicious claims; schema-valid blocks; each rule in isolation (amount tolerance/minor/under-declared, declaration dates, images without damage, recent policy); noisy-OR and risk thresholds |
| `test_agents_decision.py` | the 4 cases give exactly the expected coverage, route, fraud risk and clauses (`expected-results.json`), 1550 EUR for case 001, every clause backed by a cited evidence; blind arbiter prompt (no paths, no raw text); citation validator (invented ids, unknown or uncited clauses, wrong amount); LLM arbiter with fakes (valid answer, regeneration, `citation_invalid` after 2 regenerations, rule fallback on LLM error); each guardrail, exclusion kept automatic, guardrails silent on the reference cases; template letters per route (no "fraude"), checked LLM rewrite |
| `test_orchestrator.py` | full pipeline on the 4 cases + sample (expected results, no error, schema-valid store); one trace step per stage; structured signals of case 003; **failure isolation**: crashing agent, timeout, broken image agent (no automatic payment), injected image evidences merged, duplicate ids; invalid claim, missing attachment, unknown policy, pipeline crash; `citation_invalid` end to end with a scripted LLM (3 attempts in the trace); `results/example-decision.json` format |
| `test_image_agent.py` | image agent (image workstream): SVG drawings are `low_quality`, missing weights give `extraction_failed` without inventing damage, one evidence per detection with the agreed ids and attributes, `-no-damage` evidence, threshold, quality checks, detector crash, unique ids; VehiDE codes translated to English (code kept in `source_class`); model loaded once per weights file; corrupt weights give `extraction_failed` |
| `test_evaluation.py` | generator determinism, mix and unique ids, label consistency per perturbation, committed splits reproducible, attachments exist, dev/hidden disjoint; percentile, precision/recall/F1, outcome flags, crashed cases kept; reference split exact; **every fault gives 0 unsafe payments**; commit read from `.git` files |
| `test_evaluation_photos.py` | real-photo evaluation: outcome rules (correct, missed, false alarm, rejected), committed photos match `labels.json`, report and counts with a fake detector (no weights needed) |
| `test_storage.py` | database and schema version created, lossless round trip, index columns, latest vs history of re-runs, unknown claims, duplicate trace refused, unusable path → `StorageError` |
| `test_api_claims.py` | `/cases`, running each case, every read endpoint after runs, 404s, upload of a claim with its files, upload without the estimate (review), synthetic-format upload, invalid JSON, rejected claim (422 + stored), too many files (413), file-name sanitizing, **storage failure does not change the decision** (`stored: false`, reads 503), no local path in responses |
| `test_api_reference.py` | `/policies` content; `/evaluation/reports` index (blind reports prefixed `blind-`, frozen 92.5 % exact match) and detail; unknown or path-like report names give 404; no local path in responses |

Live tests are marked `@pytest.mark.live` and skipped unless their variable is set:

```powershell
$env:VERICLAIM_LIVE_LLM = "1"; pytest -m live -v; Remove-Item Env:VERICLAIM_LIVE_LLM   # OpenRouter
$env:VERICLAIM_LIVE_ML = "1"; pytest -m live -v; Remove-Item Env:VERICLAIM_LIVE_ML     # bge models (ml extra)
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
