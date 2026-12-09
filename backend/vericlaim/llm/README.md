# vericlaim.llm

> Status: skeleton (to be implemented).

## Purpose

The only gateway to language models. It wraps LiteLLM (provider: OpenRouter) and adds structured output, timeouts, retries, cost tracking and a deterministic fallback.

## Inputs/Outputs

- **Input**: messages plus a Pydantic response model.
- **Output**: a validated instance of that model, plus `usage` (prompt/completion tokens, cost in USD, latency, model, `used_fallback`).

## How it works

- `litellm.acompletion` with `LLM_MODEL`, `LLM_BASE_URL`, `LLM_TIMEOUT_S` and `LLM_MAX_RETRIES` from `config.py`.
- The JSON output is parsed and validated with Pydantic. Invalid output triggers a retry.
- Cost comes from `litellm.completion_cost` and is reported to `tracing`.
- If `LLM_ENABLED=false`, the key is missing or every retry fails, the caller's **deterministic fallback** runs instead.

## Design choices

- One wrapper, so cost, tracing and error handling behave the same for every agent.
- With the fallback, the full pipeline (and CI tests) runs offline and for free.

## Error handling

Timeouts, HTTP errors and invalid JSON trigger bounded retries, then the fallback. The API key is a `SecretStr` and is never logged.

## How to run/test

`pytest tests/llm` (mocked, no network). Live test: set `LLM_API_KEY` in `.env`.

## Limitations

Cost estimates depend on LiteLLM's pricing table for OpenRouter models.
