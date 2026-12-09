# Development and verification

For the claim creation, file upload and evidence walkthrough, see [Run Phase 1 locally](PHASE1.md).

For policy indexing, coverage, simulation and measured retrieval results, see [Insurance policy intelligence](PHASE2.md).

For investigation graph integration and explainable risk, see [Phase 3](PHASE3.md) and its [work log](PHASE3_WORK_LOG.md).

## Start from the repository root

1. Run `cp .env.example .env` on first setup. Set POSTGRES_PASSWORD to a local alphanumeric password.
2. Run `docker compose up --build -d`. The API waits for a healthy pgvector database and applies Alembic migrations before serving on localhost:8000.
3. Run `curl -fsS -H 'Content-Type: application/json' --data-binary @fixtures/evidence-store.json http://localhost:8000/v1/evidence-stores`. Retrieve it with `curl -fsS http://localhost:8000/v1/evidence-stores/CS-MOCK-01`. Reposting identical JSON is safe.
4. For host tests create a venv, activate it, run `pip install -r backend/requirements-test.txt` and `python -m pytest`. For database tests set TEST_DATABASE_URL to a dedicated migrated PostgreSQL database. CI provisions one and exercises the migration in both directions.
5. For live AI set GEMINI_API_KEY and GEMINI_MODEL in .env and run `docker compose run --rm api python -m claimshield.provider`. Optionally set GEMINI_FALLBACK_MODEL. Discovery checks generation capability against the account catalog before use.

## Delivery order and gates

| Milestone | Backend work | Parallel teammate work | Integration gate |
| --- | --- | --- | --- |
| Foundation | Snapshot API, migrations, citation checks, provider and mocks | Prototype UI and adapters against fixtures | Round-trip the same snapshot, reject invalid citations |
| First decision | Parallel coordinator, clause retrieval, deterministic coverage, deductible and blind arbiter | Form and estimate extraction, evidence detail UI | Covered collision with citations, repeat with raw files inaccessible |
| Investigation | Contradictions, explainable risk, completeness, confidence and historical search | Image/audio adapters, review queue | Missing estimate, conflicting dates and excluded loss route correctly |
| Review | Simulator, evidence graph, counterfactuals, chat, letter, override and audit trail | Reviewer actions and letter view | Override is revision-checked and traceable to supporting evidence |
| Evaluation | Telemetry, fallback, prompt-injection tests, ablations | End-to-end demo and UI testing | Run four public cases, withheld cases and perturbations |

Ablate contract retrieval, cross-modal signals and history individually on identical inputs. Report routing accuracy, false positives, citation existence and support, field exact match, stage failures, mean/p95 latency and estimated cost. Record sample size, model configuration and dataset split. Keep costs unknown when token prices or usage are unavailable.
