# Phase 6 security and operations

## Running locally

Set POSTGRES_PASSWORD in the ignored .env. Configure INVESTIGATOR_GRANTS_JSON using the token generation instructions in [Phase 5](PHASE5.md#local-setup). Use a unique high-entropy bearer token for each identity. An optional expires_at is an ISO 8601 timestamp with a time zone. The service now requires valid grants on all business routes, including the older integration API. Missing configuration returns 503. An invalid or expired bearer returns 401. A claim outside a grant returns 404. An authenticated caller without the required role or global scope receives 403.

Run the following from the repository root. Compose binds the API to loopback, migrates PostgreSQL and enables pgvector. The read-only arbiter has no IP network, database credentials or attachment volume. The API talks to PostgreSQL and the worker communicates with the arbiter via a Unix socket.

```sh
docker compose up --build -d --wait
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/ready
```

Health reports API liveness. Readiness checks database connectivity, migration revision 0008 and the vector extension. Readiness does not measure worker lag or Gemini availability. Leave Gemini credentials unset for offline processing. Configure actual account-specific rates in MODEL_PRICING_JSON to enable estimates. Each model name maps to decimal input_per_million and output_per_million USD rates.

## Endpoint access

| Operation | Required grant |
| --- | --- |
| Health, readiness and API schema | Public, no claim data |
| Single-claim reads, chat, letters, history, simulations | Access to the requested claim |
| Queue and analytics | Filtered to the investigator's claims |
| Claim collection, fraud report and historical graph | Global scope, since responses may reference other claims |
| Legacy intake, evidence import, indexing and job submission | Global scope and reviewer permission |
| Review and reprocess with new evidence | Reviewer permission on the claim and matching decision version |

Uploads are checked before storage. The request stream is bounded at 32 MiB and each file at 8 MiB. The intake checks paths, MIME, known extensions, PDF structure, JSON shape, image format and pixel count, audio signatures and text encoding. SVG accepts a limited static vocabulary. This is format validation. Compressed audio receives additional validation during extraction. The implementation includes no antivirus service or general-purpose document sandbox.

The provider supplies a system instruction treating documents as data, validates typed responses and validates vector dimensions. Investigation chat restricts answers to cited server-authored content. Uploaded prose cannot authorize a review or change a grant. API logs contain the route template, method, status, duration and a server-generated trace ID. Pipeline events correlate claim and job IDs. Provider prompts, tokens used as credentials, request bodies and raw exception messages are excluded from application telemetry. Audit and evidence tables intentionally contain claim information and require access controls on the database and backups.

## Gemini faults and recovery

Each logical discovery, embedding or generation operation allows three attempts for transient transport errors, throttling and selected server errors. Retries use exponential bounds with jitter. Two exhausted calls open the process-local circuit for the affected model and operation for 30 seconds. Schema failures go directly to the caller's fallback. Extractor processes have independent breakers and hard deadlines. Worker retries can reuse an extraction checkpoint. The provider counts each physical attempt even when the same logical operation is retried. A process interruption can leave a started attempt with unknown usage.

Existing transaction and advisory locks serialize duplicate jobs. Decision publication and automated history commit together. A failure rolls back that publication, retains the last committed extraction checkpoint, records an error and allows explicit retry of the same job. A worker crash before its batch checkpoint can repeat unfinished batch work. External model calls cannot participate in the PostgreSQL transaction.

## Analytics and frontend integration

Call GET /api/v1/analytics through a trusted server handler using the signed-in investigator's credential. Supply ?claim_id=CLM-SYN-001 for a single claim. Forward the X-Trace-ID response header for support. Handle 401, 403 and 503 explicitly in the live client. Keep bearer tokens and model keys out of client bundles. The existing frontend fetch layer needs Developer B to wire server-side authentication. The measured synthetic [response fixture](../fixtures/phase6/analytics.json) and the Analytics schema in /openapi.json supply the full field types.

| Fields | Interpretation |
| --- | --- |
| processed_claims, decision_distribution, route_rates, fraud_risk_distribution | Latest automated recommendation per claim. Route rates use processed claims as denominator. Unassessed is a distinct risk band. |
| daily_first_completions | Number of unique claims reaching their first automated decision per database calendar day (UTC in Compose). |
| completed_runs, failed_runs, average_processing_ms, p95_processing_ms | Persisted job completions and error events. Latency spans worker execution through completion. p95 uses nearest rank. |
| review_workload | Open claims by priority after applying the latest reviewer action. |
| agent_stats | Extraction receipts by modality, durations, retries, checkpoint hits and status counts. Partial and skipped receipts have their own buckets. |
| model_usage | By agent or API route, model and operation. Contains durations, attempts, retries, failures, circuit skips, unfinished attempts, reported token subtotals, reporting counts and cost coverage. Policy indexing can be global. |
| estimated_processing_usd, processing_unpriced_calls | Job-attributed estimate only. Decimal amounts serialize as strings. Unpriced attempts, legacy records and incomplete accounting can make the total null. A known subtotal of zero can coexist with an unknown total. |
| fallback_events, fraud_cache_hits | Recorded policy keyword, incomplete semantic, chat and letter fallbacks plus worker fraud-assessment cache hits. |

Store and display missing costs as unknown. Provider-reported token counts are separate from estimated USD. Discovery calls carry no generation charge. A scoped dashboard excludes global policy indexing. Rates are based on persistent records, with no retrospective model-usage estimates for earlier phases. The dashboard currently aggregates in application memory and has no windowing or retention policy. Telemetry is best-effort during database outages.

## Verification workflow

Run the suite against a dedicated migrated PostgreSQL database using TEST_DATABASE_URL as described in [the development plan](DEVELOPMENT_PLAN.md). Use a fresh local stack and a synthetic global-reviewer credential for each benchmark. The benchmark submits claims, creates review history and runs the policy and fraud development and held-out cases. Source CLAIMSHIELD_EVAL_TOKEN from a private environment. From the root run:

```sh
python -m pytest -q
PYTHONPATH=backend python backend/evaluation/operations_smoke.py --url http://localhost:8000 --output /tmp/phase6.json
```

For migration checks on an empty disposable database, run Alembic upgrade head, downgrade base, upgrade head and check with backend/alembic.ini. For recovery, take a custom-format pg_dump, restore with pg_restore --exit-on-error into a newly created database, then check the revision and decision, audit and invocation tables. The recovery drill restored revision 0008, five decision versions, thirteen investigation events and thirty-eight invocation rows. The source and restore counts matched.

## Dependency and history audit

Gitleaks scanned all locally reachable refs with redacted output. The initial scan covered 38 commits and reported no findings. This scope excludes ignored local files, remote-only refs and provider-side logs. pip-audit found 42 advisories against the installed Pillow 12.3.0. The backend now requires Pillow 13.x. pip check passed and rescans of the resolved host environment and the Python packages in the built API image reported no known vulnerabilities. The scans cover reported package advisories, not OS packages or deployment configuration.

The frontend lockfile audit reported five affected packages: two critical (vitest, tinypool), one high (postcss) and two moderate (next, @vitest/mocker). A separate runtime-only audit reported one high and one moderate. npm proposed coordinated major upgrades to Next and Vitest. Developer B owns those dependencies and should update the lockfile and rerun the UI tests, typecheck, lint and both npm audits. These findings remain open.

## Measured results

190 backend tests passed against PostgreSQL in 21.47 seconds. All 21 frontend tests, TypeScript and ESLint passed. Alembic upgraded, downgraded and upgraded the disposable database, then reported no model drift. Both fresh Compose projects started successfully. Docker inspection confirmed network mode none and a read-only root filesystem on the arbiter. Ordered content digests matched between the source and restored decision versions and investigation events.

| Official four-claim benchmark | Offline | Gemini available |
| --- | ---: | ---: |
| Correct decisions and routes (of 4) | 4 | 4 |
| End-to-end mean (ms) | 1095.0 | 2049.7 |
| End-to-end p95 (ms) | 1546.4 | 2304.0 |
| Worker mean (ms) | 670.4 | 1746.2 |
| Worker p95 (ms) | 726.3 | 1982.6 |
| Valid decision citations | 42/42 | 42/42 |
| Successful extractions | 10/10 | 10/10 |
| Review rate | 50% | 50% |
| Correct top-ranked policy clauses | 5/5 | 5/5 |
| Job-attributed embedding requests | 0 | 8 |
| Estimated job-attributed model cost | $0 | Unknown |

The approved collision paid €1,550. The second claim required human review, the third required fraud review and the fourth was excluded. The stale review returned 409 and preserved the original recommendation. Stored benchmark files include per-claim timings, English/French/Arabic investigation and letter results, plus policy and fraud observations. In the provider run the eight job embeddings lacked input token counts. Policy indexing used five further embeddings. Across four chats and four letters, generation reported 8,359 input and 2,232 output tokens. The benchmark snapshot was taken after the investigation smoke test and before the policy and fraud benchmarks.

Phase 5 end-to-end means were 1,095.6 ms offline and 1,983.7 ms with Gemini. The first Phase 6 offline run overlapping the regression suite measured 2,464.4 ms. The table gives the subsequent isolated offline measurement. Client latencies include polling and worker scheduling, while the worker column excludes that wait. The live mean increased 66.0 ms. Four short runs per configuration and variable provider latency cannot establish a stable performance trend.

### Held-out fraud discrepancy

| Mode | TP | FN | FP | TN | Abstentions / 12 | Precision | Recall | F1 | False-positive rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Provider available | 4 | 1 | 0 | 6 | 1 | 1.0 | 0.80 | 0.8889 | 0.0 |
| Offline | 3 | 1 | 0 | 6 | 2 | 1.0 | 0.75 | 0.8571 | 0.0 |

The existing evaluator excludes abstentions from its confusion matrix. In visual-opposition, an embedding and a structured comparison supplied a supported visual contradiction online. Offline the engine abstained. No other held-out case changed classification. Below-absolute-cutoff remained a false negative and no-comparable-facts remained unassessed. Development F1 was 1.0 in both modes, with one provider abstention and four offline. The Phase 3 and later offline results are reproducible with the existing rules, weights and labels. The small synthetic sets cannot establish operational fraud-detection accuracy.

[Offline measurements](evaluation/phase6-offline.json) · [Provider measurements](evaluation/phase6-provider.json)

## Implementation locations

- Access, intake and diagnostics are in claimshield/investigation/access.py, investigation/chat.py, api.py, intake.py, uploads.py, http.py and policy/api.py under backend.
- Provider and worker changes are in claimshield/provider.py, reliability.py, telemetry.py, fraud/api.py, fraud/semantic.py and pipeline/{adapter,extract,jobs,worker}.py.
- Reporting and persistence are in claimshield/operations.py, claimshield/db.py and migrations/versions/0008_operations.py, with configuration in compose.yaml, .env.example and backend/requirements.txt.
- Regression and benchmark changes are in backend/tests/{conftest,test_api,test_intake,test_pipeline,test_operations}.py and backend/evaluation/{pipeline_smoke,policy_smoke,fraud_benchmark,operations_smoke}.py.
- The work log, this guide, both benchmark reports and fixtures/phase6/analytics.json document the handoff. Developer B's live claim list currently returns an empty array; its global investigator view can call GET /api/v1/claims. Scoped investigators can use the filtered review queue.
