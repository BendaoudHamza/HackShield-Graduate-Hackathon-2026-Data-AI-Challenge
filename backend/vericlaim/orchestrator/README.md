# vericlaim.orchestrator

> Status: **implemented and tested** (`tests/test_orchestrator.py`). The image step is skipped until the image agent (M6) is installed.

## Purpose

Deterministic Python pipeline that runs the agents of one claim, builds the EvidenceStore, lets the blind arbiter decide, applies the guardrails, writes the letter, and returns everything with its trace.

## Inputs/Outputs

| File | Content |
|---|---|
| `pipeline.py` | `Pipeline`, `merge_outputs`, `load_image_agent` |
| `summary.py` | `DecisionSummary`, `summarize(result)`: the format of `RESULTS_EXPECTATIONS.md` |
| `__main__.py` | command line (`python -m vericlaim.orchestrator`) |

- `Pipeline(settings=None, *, llm=None, retriever=None, image_agent="auto", agent_timeout_s=90)`
- `await pipeline.run(raw, fmt="sample" | "synthetic", source_dir=None, policies=())` → `ClaimResult`
- `await pipeline.run_synthetic(claim_id, dataset_dir=None)` / `await pipeline.run_sample(claim_dir=None)` → `ClaimResult`
- `summarize(result)` → `DecisionSummary`

`ClaimResult` contains the EvidenceStore, the final decision, the letter, the error records, the trace, plus the structured contradictions and fraud signals, the arbiter method (`llm` or `rules`), the rule-based reference decision, the guardrails that fired and the letter method.

## How it works

```text
agent.intake -> agent.classifier
  -> [agent.form | agent.document | agent.image]    asyncio.gather, timeout per agent
  -> agent.consistency -> agent.fraud -> agent.contract
  -> evidence_store   (merge, unique ids, official JSON Schema)
  -> agent.arbiter    (blind, citation validator, max 2 regenerations)
  -> guardrails       (code has the last word)
  -> agent.writer     (template letter, optional checked LLM rewrite)
```

- Each stage is one **trace step** (status, latency, attempts, fallback, LLM tokens and cost, error state).
- **Intake**: a claim that cannot be parsed stops here with `invalid_input` and no decision.
- **Contract after fraud**: the queries depend on the analysis (C-04 is retrieved only for suspicious claims). BM25 retrieval takes milliseconds.
- **Retriever**: built once on the first claim, in a thread (dense models are slow to load).
- **Image agent**: `image_agent="auto"` imports `vericlaim.agents.image.run_image_agent` if the module exists; otherwise the step is recorded as `skipped`. Its interface is in [docs/integration-guide.md](../../../docs/integration-guide.md).
- **Guardrails** receive every error raised before them: an `invalid_input` or `extraction_failed` blocks an automatic payment.
- **Rerouting**: a guardrail that sends a claim to `human_review` adds a `needs_human_review` error record.

## Design choices

- **Hand-written control flow** instead of an agent framework: reproducible, unit-testable, and every branch is visible in the trace.
- **Fail soft per agent**: a crashing or slow agent becomes a `failed` / `timeout` step with an `extraction_failed` error, a neutral fallback replaces its output, and the other agents continue.
- **Neutral fallbacks are cautious**: a failed consistency check gives `ambiguous`, a failed fraud agent gives risk `unknown`, a failed arbiter gives the rule-based decision, a failed writer gives the template letter.
- **Last line of defence**: an unexpected bug outside the agents returns a `ClaimResult` with no decision, an `orchestrator` error and the trace so far. A claim is never lost silently.
- **Summary separated from the result**: the organizers' format is derived from the full result, never stored on its own.

## Error handling

| Condition | Result |
|---|---|
| claim cannot be parsed | `invalid_input`, no decision, only the intake step |
| agent raises | step `failed`, `extraction_failed`, fallback output, no automatic payment |
| agent exceeds `agent_timeout_s` | step `timeout`, `extraction_failed`, same as above |
| duplicate evidence id across agents | the first one is kept, `extraction_failed` from `orchestrator` |
| LLM arbiter cites invalid evidence after 2 regenerations | `citation_invalid`, `human_review` |
| guardrail reroutes to human review | `needs_human_review` from `guardrails` |
| unexpected exception in the pipeline | `extraction_failed` from `orchestrator`, no decision |

All states are described in [docs/error-states.md](../../../docs/error-states.md).

## How to run/test

```powershell
cd backend
python -m vericlaim.orchestrator                               # 4 synthetic cases + sample
python -m vericlaim.orchestrator CLM-SYN-003 --json            # one case, summary as JSON
python -m vericlaim.orchestrator --no-llm --no-dense --write-results   # regenerate results/*.json
python -m vericlaim.orchestrator --save                        # also store the runs in SQLite
pytest tests/test_orchestrator.py -v
```

## Limitations

- Single process and in-memory execution; no distributed queue.
- Agents of one claim run concurrently, but there is no global limit on concurrent claims.
- Agent timeouts do not cancel blocking CPU work already running in a thread.
