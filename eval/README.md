# eval

> Status: skeleton (to be implemented).

## Purpose

Measure VeriClaim on the 4 reference cases and on a hidden split of about 40 generated cases. Metrics go to `results/`.

## Inputs/Outputs

- **Inputs**: `data/synthetic-dataset/` (claims, policies, contract, `expected-results.json`) and the backend pipeline.
- **Outputs**: generated cases with their ground truth, and metric reports (JSON + Markdown) in `results/`.

## How it works

1. **Perturbation generator**: derives new cases from the reference claims (missing file, contradictory date/amount, suspicious timing, excluded circumstance, low-quality image…). The expected label of each case is known by construction.
2. **Hidden split**: about 40 cases, generated with a fixed seed and kept separate from development cases.
3. **Runner**: runs the pipeline on each case and compares the output with the ground truth.
4. **Metrics**: decision accuracy, routing accuracy, human-review rate, fraud precision / recall / F1, confusion matrix, valid-citation rate, latency mean / p95, cost per claim.

## Design choices

Perturbations are rule-based with a fixed seed: they are reproducible and their labels are exact. Protocol: [docs/evaluation-protocol.md](../docs/evaluation-protocol.md).

## Error handling

A case that crashes is counted as a failure and reported. It is never dropped from the denominator.

## How to run/test

Commands are added with this module.

## Limitations

Synthetic cases follow the generator's assumptions. They are not a substitute for real claims.
