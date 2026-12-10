# results

> Status: reference decisions (M9) and evaluation reports (M10). Image-model metrics come with the image workstream.

## Purpose

Versioned outputs used in the submission and the defense: decisions of the reference cases, evaluation reports, and later the YOLO training summary.

## Inputs/Outputs

| File | Content |
|---|---|
| `example-decision.json` | decision of `CLM-SYN-001` in the format of [RESULTS_EXPECTATIONS.md](../RESULTS_EXPECTATIONS.md) |
| `reference-decisions.json` | the same summary for the 4 synthetic cases and the sample claim |
| `eval-<split>-<mode>[-<fault>].{json,md}` | evaluation reports (latest run) |
| [`blind/`](blind/README.md) | **official blind run** of the hidden split, frozen |

Splits: `reference` (the kit's 4 cases), `dev` (22 generated cases), `hidden` (40 generated cases, seed never used in development). Mode: `rules` (no LLM) or `llm`. Faults: `document_down`, `llm_down`, `image_down`.

## Summary

| Run | Cases | Decision | Route | Exact | Fraud F1 | Valid citations | Unsafe payments | p95 |
|---|---|---|---|---|---|---|---|---|
| reference | 4 | 100 % | 100 % | 100 % | 1.00 | 100 % | 0 | 19 ms |
| dev | 22 | 100 % | 100 % | 100 % | 1.00 | 100 % | 0 | 4 ms |
| **hidden, blind (official)** | 40 | 100 % | 100 % | **92.5 %** | 1.00 | 100 % | 0 | 19 ms |
| hidden, after the C-05 fix (not blind) | 40 | 100 % | 100 % | 100 % | 1.00 | 100 % | 0 | 5 ms |
| hidden, document agent down | 40 | 65 % | 50 % | 40 % | n/a | 100 % | **0** | 4 ms |
| hidden, LLM provider down | 40 | 75 % | 75 % | 75 % | 1.00 | 100 % | **0** | 17 ms |
| hidden, image agent down | 40 | 75 % | 75 % | 75 % | 1.00 | 100 % | **0** | 4 ms |

How to read the fault runs: accuracy drops **on purpose**. When a component is down, claims that would have been paid automatically go to a human instead (guardrail `human_review_pipeline_error`), and claims whose estimate could not be read cannot be flagged for fraud (no contradiction to find: fraud F1 is undefined). What matters is the last column: **no claim is paid automatically when it should not be**.

The fault rows are from the run after the fix; the blind fault runs are in [`blind/`](blind/README.md) (same conclusion: 0 unsafe payments). All runs above: rules mode (no LLM), BM25 retrieval. The LLM-on run is reported separately when it is made (it costs API calls).

## How it works

```powershell
cd backend
python -m vericlaim.evaluation all                                  # every report of the table
python -m vericlaim.orchestrator --no-llm --no-dense --write-results   # example and reference decisions
```

Runs are deterministic in rules mode, so the files only change when the logic changes. Trace ids are left out of the decision files for the same reason.

## Design choices

- Small result files are versioned, so every number in the presentation can be traced back to a file and a command.
- The blind run is frozen in `blind/`. A later run never replaces it.

## Error handling

Reports include failed cases, failed steps and error states. They are never filtered out.

## How to run/test

`tests/test_orchestrator.py` checks `example-decision.json`; `tests/test_evaluation.py` checks the generator, the metrics and the fault runs.

## Limitations

Metrics on synthetic data labelled by the authors' business rules. See [docs/limitations.md](../docs/limitations.md) and [docs/evaluation-protocol.md](../docs/evaluation-protocol.md).
