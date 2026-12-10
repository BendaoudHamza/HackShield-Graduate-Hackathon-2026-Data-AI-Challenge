# vericlaim.tracing

> Status: implemented and tested (`tests/test_tracing.py`).

## Purpose

Make every claim run observable. The trace shows which steps ran, how long each took, how many attempts it needed, how many tokens it used and what it cost, whether the fallback was used, and which error states were raised.

## Inputs/Outputs

- **Inputs**: steps opened by the orchestrator and agents, plus LLM usage reported by `llm/`.
- **Output**: a `vericlaim.schemas.ClaimTrace` (steps + `duration_ms`, `total_cost_usd`, `total_tokens`, `used_fallback`, `error_states`). It is stored with the claim and exposed by the API.

## How it works

```python
tracer = Tracer(claim_id="CLM-SYN-001")
with tracer.step("agent.image") as step:      # latency measured with time.perf_counter
    ...                                        # LLM usage attached automatically
    step.set_error("low_quality", "no detection above threshold")
trace = tracer.finish()
```

| `StepRecorder` method | Effect |
|---|---|
| `mark_fallback(reason)` | `used_fallback=True` plus message |
| `set_error(state, message)` | attaches an error state; the step stays `ok` (handled error) |
| `skip(message)` | status `skipped` |
| `set_attempts(n)` / `add_usage(u)` | normally called by `record_llm_usage()` |

Exceptions escaping the `with` block are recorded and **re-raised**: `TimeoutError` gives status `timeout`, any other exception gives `failed` with `Type: message`.

The active step lives in a `ContextVar`. `record_llm_usage()` adds usage to it from anywhere (the LLM client), without passing the tracer around. Each `asyncio` task has its own context, so agents running in parallel never mix their usage.

## Design choices

- **Context manager + ContextVar**: agents need no tracing code beyond one `with`. Parallel specialists stay isolated.
- **Handled vs unhandled errors**: `set_error` records a business error state on a step that completed. An exception means the step itself failed.
- **Short messages** (whitespace collapsed, at most 300 characters): traces stay small. Callers pass messages that are already redacted (the LLM client does it).
- **Injectable clock**: tests check exact latencies.
- Local and dependency-free. The `ClaimTrace` JSON could later be exported to Langfuse.

## Error handling

The tracer never hides an exception: it records it and re-raises. `record_llm_usage` outside a step is a silent no-op, so agents can also be used without a tracer.

## How to run/test

```powershell
cd backend
pytest tests/test_tracing.py -v
```

## Limitations

- In-process only, with no distributed tracing.
- Latency is wall-clock time and includes network time.
- `duration_ms` covers the whole run. Step latencies overlap for parallel steps, so they do not add up to it.
