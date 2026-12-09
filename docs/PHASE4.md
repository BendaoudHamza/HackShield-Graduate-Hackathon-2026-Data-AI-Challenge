# Phase 4 verification and integration

## Run locally

From the repository root, use the existing local `.env` with `POSTGRES_PASSWORD`. The optional backend-only `GEMINI_API_KEY`, `GEMINI_MODEL` and `GEMINI_EMBEDDING_MODEL` enable the existing provider. Keep the file local.

```sh
docker compose up --build -d --wait
docker compose ps
curl -fsS http://localhost:8000/health
```

The API applies Alembic revision 0006 on startup. PostgreSQL with pgvector persists jobs, checkpoints, timelines, fingerprint records, assessments and decisions. The worker waits for both the API and the private arbiter. The arbiter has a read-only root filesystem, no network interface to other services, no provider credentials, and one private Unix socket volume. It receives the validated decision packet as JSON. The worker rechecks the returned decision before committing it.

To reproduce the benchmark, use a **fresh Compose project and unused local port**. The evaluation runner uploads the original policies, claim forms and referenced attachments, and the worker seals each claim. Reusing those claim IDs in an existing processed database returns HTTP 409.

```sh
API_PORT=18040 docker compose -p claimshield-eval up --build -d --wait
.venv/bin/python backend/evaluation/pipeline_smoke.py --url http://localhost:18040
```

For an offline run, use `--env-file /dev/null` plus a disposable `POSTGRES_PASSWORD` and omit provider environment variables. Install the host dependencies with `python -m venv .venv` followed by `.venv/bin/pip install -r backend/requirements-test.txt`. To run pytest, set `TEST_DATABASE_URL` and `DATABASE_URL` to a **dedicated test database** with pgvector and a role permitted to create disposable test databases. Migrate with `.venv/bin/alembic -c backend/alembic.ini upgrade head` and run `.venv/bin/python -m pytest -q`. Use the CI migration sequence only against disposable data.

## Frontend handoff

The existing server-only Next.js setting is `BACKEND_URL`. The teammate's live `listClaims()` currently returns an empty array. It can now fetch `GET /api/v1/claims` with `cache: "no-store"` and use the returned `ClaimSummary[]` directly. Each row has `claim_id`, `origin: "live"` and a label. Pagination uses `limit` (default 100, maximum 500) and the last received ID as `after`. `GET /api/v1/claims/{id}` returns the ID and domain. Frontend implementation stays with its owner.

1. Index the applicable policy with the Phase 2 multipart policy endpoint. Create the claim, then send all attachments with the repeated `files` field. Include the actual JSON claim declaration as an attachment. Claim creation alone supplies an ID and domain.
2. `POST /api/v1/claims/{id}/process` returns `job_id`, `status`, `claim_id` and `events_url`. Repeated calls return the original job. The first enqueue freezes attachment membership. A previously published external snapshot is immutable and cannot start an attachment-based job.
3. Subscribe to the returned URL through a same-origin streaming proxy. Named SSE events require `addEventListener(stage, handler)`. Stages are `queued`, `attachment_validation`, `classified`, `extraction` (one per completed attachment), `evidence_validated`, `policy_assessed`, `risk_assessed`, `support_audited`, `arbitrated`, and `completed`. Also handle `retry_queued` and the named `error` event. A server error event has a JSON data payload. A browser transport failure can reconnect with `Last-Event-ID`. Close the EventSource on a terminal event. Reconnecting after completion returns the remaining events and ends.
4. Render `progress` as a percentage. Durations are milliseconds. The completion duration measures the worker attempt. Concurrent extraction durations overlap. Each attachment result includes attempts, modality, diagnostic codes and status. Policy and risk events expose logical API call counters.
5. On completion, fetch `GET /api/v1/claims/{id}/decision` and `/evidence`. Resolve each decision citation against the returned claim-scoped evidence. `/fraud` and `/graph` provide the detailed investigation view. The legacy snapshot route exposes the extraction checkpoint. The post-decision evidence route includes the cited policy clauses. Before completion, the evidence route may already have a checkpoint.
6. A pending decision returns 404 with `decision_pending`. Failure returns 409 with `processing_failed`. Show the timeline diagnostic. `POST .../process?retry=true` requeues a failed job with the same manifest and reuses a committed extraction checkpoint. An unreadable file can produce a completed human-review decision. Additional evidence or a changed attachment set needs a new intake until claim revisions are implemented.

[Recorded frontend processing response, timeline and decision](../fixtures/phase4/processing.json)

## Processing and review rules

- Python classifies by accepted upload MIME type. The specialist parses and validates the actual bytes. Form, document and vision adapters run concurrently in separate killable processes with claim-scoped input and source checks. The team-owned adapter implementations are used directly. The original Phase 4 run preceded audio integration. The merged worker invokes AudioAgent for audio uploads and GeminiDamageDetector for usable raster photos. The limits default to three concurrent processes per worker, 15 seconds per attempt and one retry for transient failures. Configure them through `PIPELINE_LIMITS_JSON`. Database reads and existing provider calls have separate lifetimes.
- A claim row lock seals intake. A unique job per claim, a PostgreSQL session advisory lock per running job, and one decision per claim serialize processing. A restarted worker can reclaim an interrupted job. Extraction retries preserve IDs. If a worker dies before the checkpoint, the extraction stage is repeated. Timeline entries persist across attempts.
- The PostgreSQL fingerprint adapter implements the vision producer's existing lookup and add protocol. It consumes the actual SHA-256 and dHash formats and validates native matches against earlier scoped observations. Image reuse creates an explainable graph link. Reuse alone contributes zero fraud points. Exact-hash matching also works for SVGs.
- For organizer illustrations, the policy service binds the producer's caption and SHA-256 to the same asset and an independently read, trusted catalog of sample SVGs. A positive caption can support the damage requirement. A negative caption, an unknown digest or absent labels leave this requirement open. This is documentary support. Raster quality and fingerprints alone supply no severity or localization. The merged detector can supply cited damage observations for usable raster photos. Processing an arbitrary real collision may therefore require an inspection.
- Before arbitration, the audit checks claim ownership, manifest provenance, uniqueness, checkpoint equality, persisted fraud findings, exact clause text/version/location, schedule values, deterministic coverage and Decimal compensation. The intake receipt cites the observed extraction inventory, including empty or unsuccessful intake. Internal typed EvidenceStore extensions retain the coverage calculation, cited requirements, risk status and reliability issues alongside the portable core.
- Elevated or high risk takes precedence and routes an undetermined claim for fraud review. Next, an unresolved coverage assessment, missing required evidence, partial or skipped extraction, contradiction or incomplete risk assessment routes to human review. Automatic coverage or exclusion requires supported policy findings and sufficient evidence. Only a covered decision releases eligible compensation. The formula floors the verified repair amount less the deductible at zero, then applies any policy limit.
- Completeness is the fraction of applicable evidence requirements with support. An exclusion can be verified without damage inspection or a repair quote. Confidence starts at completeness and is multiplied by 0.75 for each of unreliable extraction, unresolved consistency, incomplete risk assessment and undetermined coverage, with an additional factor of 0.75 for fraud review. These are documented heuristics. Display unassessed decision risk as null. The organizer's portable fraud score requires a numeric field and can contain zero in an unassessed snapshot.
- Counterfactuals request independently verifiable records or corrections. Examples include obtaining an estimate, reconciling contradictory descriptions and checking the cited vehicle identifiers. The reviewer can see the cited observations and the existing investigation recommendations.

## Implementation and verification log

1. Inspected the integration branch, organizer requirements, shared interfaces, previous benchmarks, adapter contracts, and open handoff items. Kept the organizer files, team contracts and teammate modules intact.
2. Added revision 0006, the persistent fingerprint index and support for native image-match pointers. Reused existing evidence snapshots, indexed policies and fraud assessments.
3. Wired actual extraction adapters into the worker, bounded concurrency and instrumented per-attachment failures. Added the claim list/detail API and sealed intake after processing starts.
4. Added authenticated clause and financial checks, deterministic decision projection and a second output check. Separated the Compose arbiter using a private Unix socket and disabled its network.
5. Added timeline replay, idempotency, recovery, measured frontend fixtures and integration tests. An early real-adapter run exposed a mismatch between the caption's fragment locator and the whole-file hash locator. Corrected the asset join and verified that an unknown digest fails closed.
6. Exercised all four official claims on clean local PostgreSQL through the HTTP API and SSE timeline. The evaluation tool reads expected labels only after inference. Verified independent replay of all four decisions with raw attachments physically unavailable. Tested duplicate requests, competing workers, missing and corrupted documents, missing audio, partial success, timeout/retry, cross-claim and fabricated citations, altered arithmetic, and failure recovery.
7. Ran the existing policy and fraud benchmarks without changing their definitions or historical reports. The offline policy benchmark ranked all five clauses first and calculated €1,550. Offline fraud development scored F1 1.0 on six assessed cases, with four abstentions. Held-out scored F1 0.8571 on ten assessed cases, with two abstentions, one false negative and zero false positives.

## Results and scope

The offline run matched all four decisions and routes. CLM-SYN-001 paid €1,550 after a €300 deductible. CLM-SYN-002 required human review for missing support. CLM-SYN-003 required fraud review. CLM-SYN-004 met the mechanical exclusion. All 42 decision citations resolved, all required clauses were present, and two claims required review. All ten real adapter calls succeeded across four forms, three illustrations and three estimate text files. Mean client latency from starting processing to terminal SSE was 1,031.2 ms. Nearest-rank p95 was 1,547.8 ms for four runs. The processing timer excludes uploads and policy indexing. There were zero model calls in the offline run.

The benchmarks cover a small local synthetic dataset. They do not establish production accuracy, loss calibration, p95 under load, OCR accuracy, or audio performance. No official claim contains audio. The current worker processes one claim at a time per worker, scans candidate fingerprints for raster near matches and retains each job's timeline as JSONB. External snapshots remain available for existing development consumers. Multi-user access control, claim revisions and production-scale retention are separate work.

[Per-claim offline measurements](evaluation/phase4-official.json)

The second clean run used the local Gemini configuration. PostgreSQL recorded hybrid retrieval on all four claims. It produced the same four decisions and amounts with 42 of 42 resolvable citations. Mean latency was 1,987.7 ms and nearest-rank p95 was 2,057.9 ms. The provider recorded five logical embedding calls during indexing, eight during processing and zero generation calls. No official attachment pair required a generated semantic contradiction verdict. These counters exclude transport retries, tokens and billing.

[Provider-configured measurements](evaluation/phase4-provider.json) · [Policy and fraud regression measurements](evaluation/phase4-regression.json)

### Regression and changed files

The full PostgreSQL-backed suite passed 128 tests. The existing frontend passed all 10 tests, TypeScript type checking and ESLint. On the disposable database, Alembic upgraded to head, downgraded to base, upgraded to head again and reported no schema drift.

| Area | Changed paths |
| --- | --- |
| Intake, jobs and timeline | `backend/claimshield/{api,intake,db}.py`, `backend/claimshield/pipeline/{__init__,api,jobs,worker}.py` |
| Extraction and fingerprints | `backend/claimshield/pipeline/{adapter,extract,fingerprints}.py`, `backend/claimshield/fraud/{api,history}.py` |
| Policy and arbitration | `backend/claimshield/policy/{api,coverage}.py`, `backend/claimshield/pipeline/{audit,blind,arbiter_service,replay}.py` |
| Deployment | `backend/migrations/versions/0006_processing.py`, `backend/Dockerfile`, `backend/.dockerignore`, `compose.yaml`, `.env.example` |
| Verification and handoff | `backend/tests/test_pipeline.py`, `backend/evaluation/pipeline_smoke.py`, `fixtures/phase4/processing.json`, `docs/evaluation/phase4-*.json`, `docs/PHASE4.md`, `docs/WORKLOG.md` |
