# Phase 3 implementation and verification log

## Starting point

The local shared branch started clean at `b8b28b3`. Its previous combined suite had 76 passing tests after the teammate's form and PDF changes. The 50-test result in the Phase 2 report predates that integration. This phase leaves the shared contract, official labels, original data, policy rules and teammate modules intact.

## Work performed, in order

| Step | Work and observed outcome |
| --- | --- |
| 1. Inspect the interfaces | Read AGENTS.md, docs/INTERFACES.md, the v1 observation types, extractor documentation and source, EvidenceStore validation, snapshot persistence, Gemini provider, policy retrieval, coverage services, migrations and tests. Confirmed the different meanings of incident_date and estimate_date. |
| 2. Implement deterministic consistency and scoring | Added normalized amount, date, identifier and body-part comparisons. Implemented versioned weights, group caps, null risk, evidence resolution and investigator actions. Added paired Gemini comparisons with literal source checks and an explicit failure state. The initial focused suite passed 16 tests. Local commit `4d3a058`. |
| 3. Add historical intelligence and persistence | Added revision 0004 for indexed snapshot facts, future publication sequence and a persisted assessment/graph bundle. Matched vehicle identifiers, estimate digests and producer-supplied image hashes. Required corroboration for a potential duplicate. Added claim-scoped graph nodes, edges, and GET endpoints. A disposable PostgreSQL/pgvector instance ran the migration round trip. The combined suite reached 96 passing tests. |
| 4. Freeze evaluation inputs | Authored 10 development and 12 held-out scenarios with separate histories, disjoint vehicle identifiers and explicit human-review labels. Stored the data before measuring model performance. Local commit `7781630` records the initial persistence, graph and evaluation scenarios. |
| 5. Integrate pgvector and producer references | Added revision 0005, using the existing Gemini embedding provider and pgvector for contextual narrative neighbors. Verified that similarity alone earns zero risk. Added resolution of scoped producer-reported duplicate image references and model/locator validation. Added typed React Flow responses, configurable partial weight overrides, sentinel handling for missing values and source-backed policy nodes. |
| 6. Run the live API and capture examples | Built a separate evaluation Compose API. Published synthetic histories followed by current observations. Measured cold fraud GETs, captured actual fraud and graph responses for the frontend, and reran the existing Phase 2 policy benchmark. The initial held-out run exposed a below-threshold false negative. Kept the labels, weights and threshold unchanged. |
| 7. Correct test isolation | A subsequent suite run against the populated benchmark database had four failures. Three Phase 2 tests expected fresh policy IDs and one new persistence assertion selected an unrelated report. Scoped the assertion to its claim and created a separate empty regression database. All 100 tests at that stage passed. Added two further regressions for missing identifiers and validating image-match references. |
| 8. Verify the official cases and current teammate interface | Exercised both real form and document adapters against all four official claim forms and the supplied estimate. Also tested the optional image and narrative checks with mock observations. A read-only remote inspection found a new teammate frontend commit `abf46d5`; the remote still contained no image fingerprint producer. Fetched the reference for inspection without integrating it. |
| 9. Repeat the evaluation | Rebuilt the API, reran both splits, and repeated the held-out split alone in a new database so even zero-weight narrative neighbors from development were absent. The final figures below use the development run and that isolated held-out run. The row-level output records status, latency and API usage for every case. |
| 10. Verify migrations and regressions | On the dedicated regression database, downgraded to 0003, inserted the organizer's original sample snapshot, upgraded to 0005, and compared the full JSON payload. It was preserved and its unknown publication order remained null. Alembic reported no schema drift. The full suite passed **102 tests in 2.27 s**. Offline, **80 passed and 22 database-dependent tests skipped**. |
| 11. Start the local application | Rebuilt the regular Compose stack and applied 0005. Verified HTTP health and the two new paths in /openapi.json. Only the isolated evaluation environment received benchmark records. Integration and regression changes are in local commit `19f6664`. |
| 12. Complete the handoff | Saved the benchmark CLI, row-level measurements, frontend fixtures, integration guide and this log. Verified that official assets and teammate-owned paths matched the starting revision. Cleaned up the disposable evaluation stack after verification. |

## Measured outcomes

Positive means that the synthetic case warrants investigation. The classifier is positive at the elevated or high band. An unassessed case is counted as an abstention and excluded from the confusion matrix. Both abstentions had negative review labels. Latencies cover all cases, including abstentions. They measure wall time for a cold HTTP GET after history and snapshot publication, including any provider calls.

| Split | Cases | TP | FP | TN | FN | Abstained | Precision | Recall | F1 | False-positive rate | Mean latency | p95 latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 10 | 5 | 0 | 4 | 0 | 1 | 1.000 | 1.000 | 1.000 | 0/4 | 1246.81 ms | 4968.32 ms |
| Held-out | 12 | 4 | 0 | 6 | 1 | 1 | 1.000 | 0.800 | 0.889 | 0/6 | 799.94 ms | 5326.74 ms |

The held-out miss was a EUR 1550 declaration against a EUR 200 estimate. The EUR 1350 gap exceeded the relative threshold but fell below the EUR 1500 absolute threshold. A limited photograph also produced an insufficient semantic verdict; the independent matching amount comparison remained available. The missing-estimate case and a policy-ID-only case had no comparable evidence and abstained. These small, authored examples measure behavior on the specified scenarios. They cannot establish a production false-positive rate or probability of fraud.

**Provider usage for the reported metrics.** Development used three structured-generation invocations and two embedding requests. Held-out used two structured-generation invocations and one embedding request. Across all verification runs, the fraud benchmarks invoked structured generation 12 times and embeddings seven times. Two separate policy smoke runs used 11 embeddings each. Usage counts exclude catalog discovery and internal retries. Token counts and billed cost were not collected.

**Phase 2 regression.** In the final live policy smoke run, hybrid retrieval ranked the expected clause first on 5/5 queries. Mean retrieval time was 466.7 ms and nearest-rank p95 was 533.2 ms. Coverage returned EUR 1550 on the EUR 1850 estimate in 655.1 ms. The unchanged offline policy suite also passed all four public coverage cases.

**Official claim compatibility.** Form and document evidence yielded low for CLM-SYN-001, unassessed for CLM-SYN-002, high for CLM-SYN-003, and low for CLM-SYN-004. Missing repair evidence in the second case did not create a fraud indicator. The third case combined an amount discrepancy and a repair record predating the loss. In the fourth case, the earlier estimate alone remained below the elevated threshold. The tests verified the endpoint retained existing evidence IDs. Runtime inference does not use these IDs or expected-results.json to select outcomes.

The [per-case results](evaluation/phase3-synthetic.json), [scenario definitions](../fixtures/fraud/scenarios.json), [frontend response](../fixtures/fraud/example-fraud.json) and [graph](../fixtures/fraud/example-graph.json) are committed with the implementation.

## Reproduce

From the repository root, install the existing test requirements in a virtual environment. For the regression suite set DATABASE_URL and TEST_DATABASE_URL to the same **dedicated regression database** using the postgresql+psycopg driver. Keep it separate from a populated benchmark database.

```sh
. .venv/bin/activate
pip install -r backend/requirements-test.txt
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini check
python -m pytest -q -s
```

For the live metrics, use different, fresh Compose projects for each split. Use project names with no existing volumes. The normal local .env supplies credentials. The benchmark rejects an existing current snapshot so a cached GET cannot masquerade as a cold measurement.

```sh
API_PORT=18510 docker compose -p cs-fraud-dev-run up --build -d
python backend/evaluation/fraud_benchmark.py --url http://localhost:18510 --split development
API_PORT=18511 docker compose -p cs-fraud-held-run up --build -d
python backend/evaluation/fraud_benchmark.py --url http://localhost:18511 --split held_out
python backend/evaluation/policy_smoke.py --url http://localhost:18510
```

Wait for /health to succeed before running each benchmark. Pass `--example-dir` with a directory when running the development split to export the evidence, fraud and graph JSON examples. The measuring CLI is the only component that reads the synthetic review labels.

## Changed files

| Area | Files |
| --- | --- |
| Risk and consistency | backend/claimshield/fraud/rules.py, semantic.py |
| History and similarity | backend/claimshield/fraud/history.py, similarity.py |
| Graph and endpoints | backend/claimshield/fraud/graph.py, api.py, package initializer, backend/claimshield/api.py |
| Persistence and settings | backend/claimshield/db.py, backend/migrations/versions/0004_fraud.py, 0005_narrative_vectors.py, compose.yaml |
| Tests and measurement | backend/tests/test_fraud_rules.py, test_fraud_api.py, backend/evaluation/fraud_benchmark.py |
| Integration and results | fixtures/fraud/, docs/PHASE3.md, docs/PHASE3_WORK_LOG.md, docs/evaluation/phase3-synthetic.json, docs/DEVELOPMENT_PLAN.md |

## Shared branch integration after Phase 3

Fetched the shared team branch and merged the Next.js evidence viewer (abf46d5) and vision agent (8139df1) with the four Phase 3 commits. Merge e57ef74 completed without conflicts. A fresh PostgreSQL database passed the Alembic upgrade and drift check, and all 122 pytest cases passed. The frontend passed its 10 Vitest cases, ESLint, TypeScript check and Next.js production build.

The vision agent emits image_hash.value.sha256 and duplicate_image_match.value.matched_asset_id. The Phase 3 history reader currently consumes hash and evidence-ID references. The two test suites pass independently; connecting these producer fields to historical graph matches remains an integration item.
