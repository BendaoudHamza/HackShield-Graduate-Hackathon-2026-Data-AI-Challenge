# Run Phase 1 locally

From the repository root, copy `.env.example` to `.env` on first setup and set `POSTGRES_PASSWORD` to a local alphanumeric password. Docker Compose builds the Python 3.12 API, starts PostgreSQL 16 with pgvector, and applies migrations before serving requests.

```sh
docker compose up --build -d
curl -fsS http://localhost:8000/health
```

The API reference is at http://localhost:8000/docs. Set API_PORT in .env to choose another host port. Store only synthetic development data in this local service. The named database volume persists between restarts. Use `docker compose down` to stop it.

## Create a claim, upload files and retrieve evidence

```sh
base=http://localhost:8000
curl -fsS -H 'Content-Type: application/json' \
  -d '{"claim_id":"CS-PHASE1","domain":"auto"}' "$base/api/v1/claims"
curl -fsS -F 'files=@data/sample-claim/claim.json;type=application/json' \
  -F 'files=@data/sample-claim/repair-estimate.txt;type=text/plain' \
  "$base/api/v1/claims/CS-PHASE1/attachments"
curl -fsS -H 'Content-Type: application/json' --data-binary @fixtures/phase1-store.json \
  "$base/v1/evidence-stores"
curl -fsS "$base/api/v1/claims/CS-PHASE1/evidence"
```

The snapshot in this walkthrough is mock analyst output supplied independently of the uploaded files. Uploading does not invoke extraction. Claim creation returns 201, or 200 for a repeated caller-supplied ID. Sending an empty JSON object generates an ID. Before publication, evidence retrieval returns 404 with detail `evidence_pending` for a known claim or `claim_missing` for an unknown ID. Snapshot replay and conflict behavior follows docs/INTERFACES.md.

Use multipart field `files` once per file. Uploading submits a new batch and returns an ordered array of metadata with opaque asset IDs. The database transaction saves the whole batch together. Each file is limited to 8 MiB, the entire request to 32 MiB. The local service accepts JSON, PDF, plain text estimates, JPEG, PNG, WebP, SVG, WAV, MP3, MP4 audio, Ogg audio and WebM audio using the declared MIME type. MIME is a routing hint. Extractors must independently validate the contents. Raw bytes reside in the attachments table and are absent from evidence responses.

## Adapter handoff

Import AgentRequest, ExtractionAgent, AgentResult and extract_for_request from claimshield.agents. A request carries claim_id, asset_id, source_type and source_ref (the original attachment name). In backend adapters, use claimshield.db.load_attachment(session, claim_id, asset_id) to read the scoped bytes. The coordinator awaits each invocation in its claim context and validates the result's source type and locator. Locators may append a fragment such as #page=1.

Use fixtures/phase1-agent.json as the v1 partial vision result. errors contains contract error-code strings. Unknown usage and cost are null. Validate using AgentResult.model_validate_json. Convert result observations to portable evidence using model_dump(mode="json") before assembling the store. The legacy import paths and fixtures documented in docs/INTERFACES.md remain available. Decision.validate_citations(store) checks scope, referenced evidence, clauses and signal IDs. Substantive support and coverage rules belong to the decision phase.

## Tests and live model configuration

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-test.txt
python -m pytest -q
```

Use Python 3.12 or newer. Database tests require a dedicated, migrated PostgreSQL database with pgvector. Set DATABASE_URL and TEST_DATABASE_URL in the test shell to its SQLAlchemy URL using the postgresql+psycopg driver, then run:

```sh
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini check
python -m pytest -q
```

CI supplies the database and tests both migration directions. Without TEST_DATABASE_URL, pytest reports the database cases as skipped.

For live structured interpretation, set GEMINI_API_KEY and GEMINI_MODEL in the local .env. Optionally set GEMINI_FALLBACK_MODEL for catalog selection. Run `docker compose run --rm api python -m claimshield.provider` to verify availability for that account. Use structured_workflow with an explicit Pydantic output schema for a LangChain call. A failed catalog check stops provider setup. The offline HTTP flow requires no model credentials.
