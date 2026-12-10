# backend

> Status: end-to-end pipeline implemented and tested (agents, orchestrator, SQLite storage, API). Only the image agent (M6) is missing; its step is skipped until it is installed.

## Purpose

Python 3.11 package `vericlaim`: the whole claim-processing pipeline (agents, orchestrator, RAG, LLM client, storage, tracing) and its FastAPI HTTP interface.

## Inputs/Outputs

- **Inputs**: a claim file set (form JSON, documents, images), the insurance contract, the EvidenceStore JSON Schema, the root `.env` configuration.
- **Outputs**: an HTTP API (JSON), a validated EvidenceStore, a decision with citations, a draft letter, a per-claim trace, rows in SQLite.

## How it works

```text
backend/
  pyproject.toml        package metadata, dependencies, pytest + ruff config
  vericlaim/
    config.py           typed settings (pydantic-settings, reads ../.env)
    schemas/            Pydantic models shared by every module
    agents/             specialist agents + blind arbiter + writer
    orchestrator/       deterministic asyncio pipeline and error states
    rag/                clause-level hybrid retrieval over the contract
    llm/                LiteLLM -> OpenRouter client with fallback
    storage/            SQLite persistence
    tracing/            per-claim trace (steps, latency, tokens, cost)
    api/                FastAPI app
    evaluation/         perturbation generator, runner, metrics, reports
  tests/                pytest suite
```

Each sub-package has its own README.

## Design choices

- **One installable package** (`pip install -e`): imports are identical in tests, API, notebooks and `eval/`.
- **Light core, optional `ml` extra**: the API, tests and the deterministic fallback run without PyTorch. The heavy ML stack (YOLOv8, embeddings, reranker) is installed only when needed.
- **Paths resolved against the repository root** (see `config.py`): the backend can be started from any working directory.

## Error handling

Configuration errors (wrong type, negative timeout…) fail fast at startup with a Pydantic validation message. Missing optional resources (YOLO weights) do not block startup: `/health` reports them and the affected agent runs in degraded mode.

## How to run/test

```powershell
conda activate vericlaim
cd backend
pip install -e ".[dev]"          # add ,ml for the image/embedding agents: ".[dev,ml]"
pytest
python -m vericlaim.orchestrator          # run the 4 reference cases + the sample claim
uvicorn vericlaim.api.main:app --reload   # http://127.0.0.1:8000/health and /docs
ruff check .
```

## Limitations

- Supports Python 3.11 and 3.12 (`>=3.11,<3.13`), limited by the ML dependencies.
- Single-process deployment (SQLite, in-process asyncio). This fits a prototype, not production.
