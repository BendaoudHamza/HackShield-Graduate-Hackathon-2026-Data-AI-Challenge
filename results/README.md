# results

> Status: placeholder.

## Purpose

Versioned evaluation outputs used in the submission and the defense: metric reports, confusion matrices, latency and cost tables, YOLO training summary.

## Inputs/Outputs

- **Input**: written by `eval/` and copied from `notebooks/`.
- **Output**: `*.json` (machine-readable metrics) and `*.md` / `*.png` (readable reports), named with date and run config.

## How it works

Each eval run writes one report: config (model, `LLM_ENABLED`, seed), per-case outcomes and aggregated metrics.

## Design choices

Small result files are versioned so the numbers in the presentation can be traced back. Raw runs (`runs/`) are not versioned.

## Error handling

Reports include failed cases and error states. They are never filtered out.

## How to run/test

Produced by the `eval/` commands (added with that module).

## Limitations

Metrics on synthetic data. See [docs/limitations.md](../docs/limitations.md).
