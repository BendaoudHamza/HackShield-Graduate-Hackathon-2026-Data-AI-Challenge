# Error states

Errors are **explicit, typed and observable**: each one is recorded in the claim trace and returned by the API. They are never silently swallowed. *(Implemented with the orchestrator.)*

| State | Raised by | Trigger | Resulting route |
|---|---|---|---|
| `invalid_input` | intake | missing required field, unreadable or unsupported file, schema violation | rejected (HTTP 422) or `human_review` when partially usable |
| `low_quality` | image / document agents | image too small or blurry, no detection above threshold, empty text | evidence marked low confidence; `human_review` if the evidence was required |
| `extraction_failed` | any specialist | timeout, exception, invalid structured output after retries and fallback | `human_review` if the evidence was required |
| `citation_invalid` | citation validator | arbiter cites an `evidence_id` absent from the store, lists a clause it does not cite, or gives a wrong amount, still wrong after 2 regenerations | `human_review` |
| `needs_human_review` | guardrails | missing mandatory evidence, `consistency.status` ≠ `consistent`, low confidence | `human_review` |

Separate business route: **`fraud_review`**, chosen by a guardrail when the fraud score is above the threshold. It takes priority over `automatic`.

## Principles

- Retries are only for transient errors (timeouts, HTTP 5xx, invalid JSON). Business errors are not retried.
- A failed specialist never stops the others (`asyncio.gather(..., return_exceptions=True)`).
- Precedence when several states apply: `invalid_input` > `fraud_review` > `citation_invalid` > `needs_human_review` > `automatic`.
