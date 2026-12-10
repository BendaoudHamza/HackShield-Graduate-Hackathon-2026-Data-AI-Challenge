# Architecture

> Living document. Sections describe the target design. Parts not implemented yet are marked *(planned)*.

## Overview

```text
            +------------------------- FastAPI (api/) ---------------------------+
 upload --> | intake -> classifier -> +-- form ------+                           |
            |                         +-- document --+-> EvidenceStore -----+    |
            |                         +-- image -----+   (evidences)        |    |
            |                         +-- contract --+   (RAG clauses)      v    |
            |                                    consistency -> fraud -> blind arbiter
            |                                                               |    |
            |                             citation validator (<=2 regen) <--+    |
            |                             deterministic guardrails               |
            |                             writer -> letter                       |
            +--------------------------------------------------------------------+
                   |  llm/ (LiteLLM -> OpenRouter, fallback)    tracing/  storage/ (SQLite)
```

## Components

| Package | Responsibility |
|---|---|
| `schemas` | Pydantic models, conformance to `contracts/evidence-store.schema.json` *(implemented)* |
| `agents` | 10 single-purpose agents (see `backend/vericlaim/agents/README.md`) *(intake, classifier, form, document, contract, consistency, fraud implemented)* |
| `orchestrator` | deterministic asyncio pipeline, timeouts, retries, error states, guardrails |
| `rag` | clause-level chunks, BM25 + bge embeddings (RRF), reranker *(implemented)* |
| `llm` | LiteLLM client, structured output, cost tracking, deterministic fallback *(implemented)* |
| `storage` | SQLite persistence |
| `tracing` | per-claim steps, latency, tokens, cost *(implemented)* |
| `api` | FastAPI app (`/health` implemented) |

## Key invariants

1. **The blind arbiter reads only the EvidenceStore**, never raw files.
2. Every decision statement cites an `evidence_id` that exists. The citation validator enforces it (max 2 regenerations, then `human_review`).
3. **Guardrails are code, not prompts**: missing evidence -> `human_review`; high fraud risk -> `fraud_review`.
4. The pipeline runs end-to-end **without an LLM**, thanks to deterministic fallbacks.
5. Secrets live only in the local `.env`.

## Data flow of one claim *(planned)*

1. `POST` a claim -> `intake` validates (else `invalid_input`).
2. `classifier` assigns each file to a specialist.
3. Specialists run concurrently (`asyncio.gather`, per-agent timeout) and append evidences.
4. `consistency` detects contradictions, then `fraud` turns them (plus its own signals) into a noisy-OR score; a suspicious claim triggers the fraud-review clause query (C-04).
5. The arbiter proposes decision + route + citations. The validator checks them. Guardrails may override the route.
6. `writer` drafts the letter. The trace and result are stored and returned.

## Configuration

`backend/vericlaim/config.py` reads the root `.env` (template: `.env.example`). Relative paths are resolved against the repository root.

See also the organizers' target architecture: [../ARCHITECTURE.md](../ARCHITECTURE.md).
