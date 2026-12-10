# results

> Status: reference decisions written by the orchestrator (M9). Evaluation reports come with the `eval/` module.

## Purpose

Versioned outputs used in the submission and the defense: decisions of the reference cases, then metric reports, confusion matrices, latency and cost tables, YOLO training summary.

## Inputs/Outputs

| File | Content |
|---|---|
| `example-decision.json` | decision of `CLM-SYN-001` in the format of [RESULTS_EXPECTATIONS.md](../RESULTS_EXPECTATIONS.md) |
| `reference-decisions.json` | the same summary for the 4 synthetic cases and the sample claim |

Field names follow the organizers' example. We add `fraud_risk`, `clause_ids` and `error_states`; `citations` lists the cited evidence ids, then the clauses. The model is `DecisionSummary` in [backend/vericlaim/orchestrator/summary.py](../backend/vericlaim/orchestrator/summary.py).

## How it works

```powershell
cd backend
python -m vericlaim.orchestrator --no-llm --no-dense --write-results
```

Without the LLM and the dense models the run is deterministic, so the files only change when the logic changes. Trace ids are left out for the same reason.

## Design choices

Small result files are versioned so the numbers in the presentation can be traced back. Raw runs (`runs/`) are not versioned.

## Error handling

Reports include failed cases and error states (`error_states`). They are never filtered out.

## How to run/test

`tests/test_orchestrator.py` checks that `example-decision.json` has the mandatory fields and the expected values.

## Limitations

Metrics on synthetic data. See [docs/limitations.md](../docs/limitations.md).
