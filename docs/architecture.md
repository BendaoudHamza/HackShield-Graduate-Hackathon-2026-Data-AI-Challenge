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
| `agents` | 10 single-purpose agents (see `backend/vericlaim/agents/README.md`) *(implemented; the image agent needs the YOLO weights)* |
| `evaluation` | perturbation generator, runner with fault injection, metrics, reports *(implemented)* |
| `orchestrator` | deterministic asyncio pipeline, timeouts, error states, summary, command line *(implemented)* |
| `rag` | clause-level chunks, BM25 + bge embeddings (RRF), reranker *(implemented)* |
| `llm` | LiteLLM client, structured output, cost tracking, deterministic fallback *(implemented)* |
| `storage` | SQLite persistence of every run *(implemented)* |
| `tracing` | per-claim steps, latency, tokens, cost *(implemented)* |
| `api` | FastAPI app: `/health`, dataset cases, claim submission, stored results, policies and evaluation reports *(implemented)* |
| `frontend/` | React + Vite + TypeScript + Tailwind UI (AXA design system): dashboard, new claim, claim detail with cited evidences, evaluation; display only *(implemented)* |

For the jury, the 10 agents group into 5 roles:

| Role | Agents |
|---|---|
| Intake | intake, classifier, form |
| Documents and contract | document, contract (RAG) |
| Image | image (YOLOv8-seg) |
| Fraud | consistency, fraud |
| Arbitration | blind arbiter (+ citation validator, guardrails), writer |

## Key invariants

1. **The blind arbiter reads only the EvidenceStore**, never raw files.
2. Every decision statement cites an `evidence_id` that exists. The citation validator enforces it (max 2 regenerations, then `human_review`).
3. **Guardrails are code, not prompts**: missing evidence -> `human_review`; high fraud risk -> `fraud_review`.
4. The pipeline runs end-to-end **without an LLM**, thanks to deterministic fallbacks.
5. Secrets live only in the local `.env`.

## Data flow of one claim

1. `POST /claims` (or `POST /cases/{id}/run`) -> `intake` validates (else `invalid_input`, no decision).
2. `classifier` assigns each file a role and emits absence evidences (no estimate, no photo).
3. `form`, `document` and `image` run concurrently (`asyncio.gather`, per-agent timeout) and return evidences.
4. `consistency` detects contradictions, then `fraud` turns them (plus its own signals) into a noisy-OR score.
5. `contract` retrieves the clauses for the claim, its findings and its analysis (C-04 only for suspicious claims).
6. The orchestrator merges every output into the EvidenceStore and checks it against the official JSON Schema.
7. The blind arbiter proposes decision + route + citations; the validator checks them (max 2 regenerations). Guardrails may override the route.
8. `writer` drafts the letter. The result and its trace are stored in SQLite and returned.
9. The frontend shows the stored `ClaimResult` (`GET /claims/{id}`): each decision statement with its evidence chips, the EvidenceStore, per-agent status, fraud signals, letter and trace.

Every step is recorded in the trace. A failing agent becomes an explicit error and never stops the others. Details: [backend/vericlaim/orchestrator/README.md](../backend/vericlaim/orchestrator/README.md).

## Configuration

`backend/vericlaim/config.py` reads the root `.env` (template: `.env.example`). Relative paths are resolved against the repository root.

See also the organizers' target architecture: [../ARCHITECTURE.md](../ARCHITECTURE.md).
