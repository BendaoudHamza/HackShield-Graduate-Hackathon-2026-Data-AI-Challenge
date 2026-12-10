# vericlaim.llm

> Status: implemented and tested (`tests/test_llm_client.py`, offline + 1 opt-in live test).

## Purpose

The only gateway to language models. It wraps LiteLLM (provider: OpenRouter) and adds structured output, timeouts, retries with output repair, cost tracking, secret redaction and a deterministic fallback.

## Inputs/Outputs

- **Inputs**: chat messages (`[{"role": ..., "content": ...}]`), a Pydantic response model, and optionally a fallback function.
- **Outputs**:
  - `structured()` returns `(output, LLMUsage, attempts)` or raises a typed error.
  - `structured_or_fallback()` returns an `LLMResult`: `output`, `used_fallback`, `attempts`, `usage`, `latency_ms`, `fallback_reason`.

| File | Content |
|---|---|
| `client.py` | `LLMClient`, `LLMResult` |
| `errors.py` | `LLMError` → `LLMUnavailableError`, `LLMCallError`, `LLMOutputError`; `redact()` |

## How it works

```python
client = LLMClient()                                    # settings from the root .env
result = await client.structured_or_fallback(
    messages, Decision, fallback=lambda: rule_based_decision(store),
)
```

1. **Availability**: if `LLM_ENABLED=false` or `LLM_API_KEY` is empty, it raises `LLMUnavailableError` without any network call.
2. **Request**: a system message carrying the response model's JSON Schema is prepended. The call is `litellm.acompletion(model, api_key, api_base, timeout, temperature=0, response_format=json_schema, drop_params=True)`. `drop_params` removes parameters that a model does not support.
3. **Timeout**: `asyncio.wait_for(..., LLM_TIMEOUT_S)` wraps each attempt, on top of LiteLLM's own timeout.
4. **Parsing**: the output is parsed as JSON (Markdown code fences are tolerated) and validated with `response_model.model_validate`.
5. **Retries**: up to `1 + LLM_MAX_RETRIES` attempts, with exponential backoff (0.5 s, 1 s, …).
   - Retried: timeouts, network errors, HTTP 429/5xx, invalid output.
   - After an invalid output, the next attempt includes the model's answer and the validation errors, so the model can **repair** it.
   - Not retried: HTTP 400/401/402/403/404/422. Retrying cannot fix them.
6. **Usage**: tokens are read from `response.usage`. The cost comes from `litellm.completion_cost`, or 0.0 if the price is unknown. Usage is summed over attempts and attached to the current trace step (`tracing.record_llm_usage`).
7. **Fallback** (`structured_or_fallback`): on any `LLMError`, the caller's fallback runs (sync or async). Its output is validated against the same model, and the trace step is marked `used_fallback` with the reason.

## Design choices

- **One wrapper for every agent**: cost, tracing, retries and redaction behave the same everywhere.
- **Schema in both `response_format` and the prompt**: models that ignore `json_schema` still get the instructions.
- **Repair prompt instead of blind retry**: telling the model what was wrong fixes most invalid outputs in one more attempt.
- **Fallback chosen by the caller**: each agent knows its own deterministic rule. The client only decides *when* to use it.
- **Dependency injection** (`completion_fn`, `cost_fn`, `sleep_fn`): tests run offline and instantly, without mocking libraries.
- `num_retries=0` is passed to LiteLLM, so retries are counted in one place only.

## Error handling

| Error | When | `attempts` |
|---|---|---|
| `LLMUnavailableError` | disabled or no key | n/a (no call) |
| `LLMCallError` | non-retryable HTTP error, or transient errors on every attempt | yes |
| `LLMOutputError` | output still invalid after all attempts | yes |

Error messages pass through `redact()`, which removes the API key, before being raised, logged or stored. Prompts and outputs are never logged.

## How to run/test

```powershell
cd backend
pytest tests/test_llm_client.py -v                 # offline, scripted fake provider
$env:VERICLAIM_LIVE_LLM = "1"; pytest -m live -v   # real OpenRouter call (needs LLM_API_KEY)
Remove-Item Env:VERICLAIM_LIVE_LLM
```

## Limitations

- The cost is an estimate from LiteLLM's pricing table. It is 0.0 for models missing from the table.
- No streaming and no response caching: each call is billed.
- `json_schema` response format support depends on the model. Validation and repair cover models without it.
