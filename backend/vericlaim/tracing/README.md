# vericlaim.tracing

> Status: skeleton (to be implemented).

## Purpose

Make every claim run observable: which steps ran, in which order, how long they took, how many tokens they used, what they cost and which error states they raised.

## Inputs/Outputs

- **Input**: step start/end events emitted by the orchestrator and `llm/`.
- **Output**: a `ClaimTrace` (list of steps with `name`, `status`, `latency_ms`, `tokens`, `cost_usd`, `used_fallback`, `error_state`) plus totals. It is stored with the claim and exposed by the API.

## How it works

The orchestrator wraps each step in a context manager that measures time with `time.perf_counter()`. LLM usage is attached to the current step.

## Design choices

Local, in-process tracing with no external dependency. The trace format can later be exported to Langfuse (an optional service of the kit).

## Error handling

Tracing never raises into the pipeline. A tracing failure is logged and ignored.

## How to run/test

`pytest tests/tracing`.

## Limitations

No distributed tracing. Latency is wall-clock time and includes network time for LLM calls.
