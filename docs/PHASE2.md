# Insurance policy intelligence

Phase 2 adds a policy coverage assessment to a claim with a published EvidenceStore. It runs independently of fraud scoring and final arbitration. The original snapshot stays immutable. Every assessment with a resolved policy returns a derived EvidenceStore containing the policy schedule, retrieved clauses and any investigator assumptions used in that run.

## Local setup and integration

Start the stack from the repository root with `docker compose up --build -d`. The API applies Alembic revision 0003 to the local PostgreSQL database. Use the Phase 1 environment configuration. Compose defaults GEMINI_EMBEDDING_MODEL to `gemini-embedding-2`; set it to an empty value for keyword-only operation. Live embedding requests use GEMINI_API_KEY on the backend. Generation and embedding models are independently configurable.

With the test requirements installed, run this reproducible walkthrough against the local API:

```sh
.venv/bin/python backend/evaluation/policy_smoke.py --url http://localhost:8000
```

It uploads the first official schedule and Markdown contract, publishes fixtures/policy-collision.json, runs five retrieval queries and evaluates the mock collision. Replaying the same inputs reuses the indexed clauses and immutable snapshot. The smoke script writes synthetic records to its target. Use a dedicated database for evaluation.

| HTTP operation | Inputs | Behavior |
| --- | --- | --- |
| POST /api/v1/policies | Multipart field `schedule` containing JSON and file field `contract` | Returns policy ID, clause count, creation flag, embedded count and embedding request count. Same policy ID with changed file, source name or schedule returns 409. |
| GET /api/v1/claims/{id}/clauses | Optional `query` and `k` (1–50) | Defaults to the claim observations. Returns exact clause text, relative relevance scores, source locators, retrieval mode, request count and an enriched store. |
| GET /api/v1/claims/{id}/coverage | Published evidence with an unambiguous form policy_id | Returns eligibility, routing, cited reasons, missing inputs and financial breakdown. An unresolved applicable policy goes to review. An empty store cannot support an assessment. |
| POST /api/v1/claims/{id}/simulate | JSON object containing selected overrides | Runs the same rules on an in-memory scenario. Returns assumptions and a derived evidence view. |

Contract inputs are UTF-8 Markdown/TXT or text-layer PDFs with separate clause headings such as `## Clause C-01 - Collision damage` or `C-01: Collision damage`. Markdown/TXT references identify lines, PDF references include start and end pages and extracted line numbers. Outer line separators are omitted. Internal body text is preserved. A PDF citation refers to extracted text, and OCR-only pages require upstream OCR. Duplicate IDs and unidentified contracts are rejected.

The schedule accepts the fields in data/synthetic-dataset/policies.json and optional `limit_eur`, defined here as the maximum payable amount after deductible. A policy ID identifies an immutable schedule/contract binding. For a revision, ingest a new schedule ID and explicitly bind future claims to it. Automatic endorsement selection is outside this release.

## Producer handoff

The claim's form evidence supplies policy_id, incident_date, incident_type, incident_description and optionally estimated_amount_eur. Image evidence supplies vehicle_damage with damage_type and severity. Document evidence supplies repair_amount_eur; a legacy document amount_eur is also accepted. Each observation needs a source locator and positive confidence. Identical observations may agree. Invalid, missing or conflicting amounts prevent an automatic settlement. The simulator keeps the declared estimate in force when changing the verified repair amount.

For example, after the walkthrough:

```sh
curl -fsS http://localhost:8000/api/v1/claims/CS-POLICY-DEMO/coverage
curl -fsS -H 'Content-Type: application/json' -d '{"deductible_eur":1000}' \
  http://localhost:8000/api/v1/claims/CS-POLICY-DEMO/simulate
```

The first response pays 1550 EUR on a verified 1850 EUR estimate. The scenario pays 850 EUR. Omitted overrides retain the underlying facts. Null removes a selected date, type, deductible or verified amount for the scenario. A completeness assumption can resolve an ambiguous completeness status; explicit inconsistencies or missing required observations still require review. Decimal values in the intermediate calculation serialize as decimal strings to preserve cents. Missing results serialize as null.

## Retrieval and rule boundaries

The LangChain PolicyRetriever ranks clauses within the evidence-bound contract version. It combines policy-local BM25 normalized by its highest score with pgvector cosine similarity at equal weights. Scores are relative ranking signals. With an unavailable provider, a missing index or a mismatched embedding model, it uses BM25. Each embedding request has a timeout. Reposting identical inputs resumes missing embeddings after a temporary failure. Schedules referencing identical source bytes and filename share the clause index. A transaction-scoped PostgreSQL advisory lock serializes indexers of the same source; an immutable schedule binding selects the applicable index.

Cited clause IDs, exact text and source locators are checked against stored records. The derived store includes the immutable policy version on each clause. Reviewed rule bindings use a digest of the complete normalized five-clause synthetic policy, including its preamble. An added endorsement, missing clause or changed wording triggers review. The rules check inclusive effective dates, collision coverage, description, observed damage, consistency and a verified repair amount. Mechanical exclusion requires evidence that the failure occurred without a collision. Other products, ambiguous language or unsupported incident types require review. The current consistency status is an upstream input. The engine does not independently establish accident causation.

Payable EUR equals the verified repair amount minus deductible, floored at zero and capped by the optional payout limit. Arithmetic uses Python Decimal. Coverage review may cite C-04 for contradictory evidence. Fraud scores never change eligibility in this engine.

## Verification and measured results

Run `python -m pytest -q -s` with TEST_DATABASE_URL pointing to a migrated, dedicated pgvector database. For the four official development claims the test uses mock form, damage and estimate observations and checks coverage outcomes independently of the final fraud route. No inference path reads expected-results.json.

| Run | Observed result |
| --- | --- |
| Full suite, PostgreSQL 16 and pgvector | 50 passed, including teammate extractor tests |
| Migration | Downgrade to base and upgrade to 0003 passed; Alembic reported no schema drift |
| Offline coverage on four public schedules and claims | 4/4 expected outcomes; mean 10.50 ms, nearest-rank p95 18.45 ms; zero embedding requests |
| Offline clause retrieval | 5/5 expected clauses ranked first on five English queries |
| Live Gemini hybrid retrieval, local Compose API | 5/5 ranked first; mean 450.2 ms, nearest-rank p95 501.4 ms across five queries |
| Live cold ingest and coverage | 2526.2 ms to index five clauses, 441.6 ms for one covered claim, 1550 EUR payable |
| Live provider usage | 11 embedding calls: five to index, five for search and one for coverage. Zero generation calls. The final run used 11 calls; two earlier verification runs also used 11 each (33 total). Billed cost and tokens were not measured. |

Offline timing uses FastAPI TestClient and includes PostgreSQL I/O. Live timing includes local HTTP and provider round trips. With four or five observations, nearest-rank p95 is the slowest observation. These are public development examples with mock extraction and intentionally targeted queries. They do not estimate held-out retrieval quality, extraction accuracy or production latency.
