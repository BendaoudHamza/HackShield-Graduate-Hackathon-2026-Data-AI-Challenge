# Error states

Errors are **explicit, typed and observable**: each one is recorded in the claim trace and returned by the API. They are never silently swallowed. Each record has a `state`, a `source` (agent or step) and a short message.

| State | Raised by | Trigger | Resulting route |
|---|---|---|---|
| `invalid_input` | intake | missing required field, unreadable or unsupported file, schema violation | rejected (HTTP 422) or `human_review` when partially usable |
| `low_quality` | image / document agents | image too small or blurry, no detection above threshold, empty text | evidence marked low confidence; `human_review` if the evidence was required |
| `extraction_failed` | any specialist, orchestrator | timeout, exception, invalid structured output after retries and fallback, duplicate evidence id | no automatic payment (`human_review`) |
| `citation_invalid` | citation validator | arbiter cites an `evidence_id` absent from the store, lists a clause it does not cite, or gives a wrong amount, still wrong after 2 regenerations | `human_review` |
| `needs_human_review` | intake, guardrails | unknown policy, no attachment; a guardrail rerouted the claim (missing evidence, ambiguity, low confidence, pipeline error, LLM/rules disagreement) | `human_review` |

Separate business route: **`fraud_review`**, chosen by a guardrail when the fraud score is above the threshold. It takes priority over `automatic`.

## Principles

- Retries are only for transient errors (timeouts, HTTP 5xx, invalid JSON). Business errors are not retried.
- A failed specialist never stops the others: each agent runs in its own guarded step (timeout, exception caught), and a neutral fallback replaces its output.
- An `invalid_input` or `extraction_failed` raised before the arbiter blocks any automatic payment (guardrail `human_review_pipeline_error`).
- A storage failure never changes a decision: the API returns the result with `stored: false`.
- Precedence when several states apply: `invalid_input` > `fraud_review` > `citation_invalid` > `needs_human_review` > `automatic`.
