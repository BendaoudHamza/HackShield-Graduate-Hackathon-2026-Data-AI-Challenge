# vericlaim.orchestrator

> Status: skeleton (to be implemented).

## Purpose

Deterministic Python pipeline that runs the agents, builds the EvidenceStore, applies guardrails and produces the final result with its trace.

## Inputs/Outputs

- **Input**: a claim (files + form).
- **Output**: `ClaimResult` = EvidenceStore + decision + route + letter + error states + trace id.

## How it works

```text
intake -> classifier -> [form | document | image | contract]  (asyncio.gather, per-agent timeout)
                     -> fraud + consistency
                     -> blind arbiter -> citation validator (max 2 regenerations)
                     -> deterministic guardrails -> writer
```

- `asyncio.wait_for` per agent (timeout), bounded retries with backoff for transient errors.
- **Citation validator**: every cited `evidence_id` must exist in the store. Otherwise the arbiter regenerates (max 2 attempts), then the claim is routed to `human_review` with state `citation_invalid`.
- **Guardrails** (code, not LLM): missing mandatory evidence -> `human_review`; high fraud score -> `fraud_review`.

## Design choices

Hand-written control flow instead of an agent framework. It is reproducible, unit-testable and every branch is visible in the trace.

## Error handling

Produces the states `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid` and `needs_human_review`. See [docs/error-states.md](../../../docs/error-states.md).

## How to run/test

`pytest tests/orchestrator` and the 4 reference cases (added with this module).

## Limitations

Single process, in-memory execution. No distributed queue.
