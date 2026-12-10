## Evaluation: `test-split` (16 claims)

Pipeline `real`, local mode, commit `2881973`, 2026-12-10T21:24:07+00:00.

| Metric | Value |
| --- | --- |
| Decision accuracy | 100.0 % |
| Route accuracy | 100.0 % |
| Human/fraud review rate | 43.8 % |
| Abstention rate (undetermined) | 43.8 % |
| Invalid citation rate (target 0) | 0.0 % |
| Required citation recall | 100.0 % |
| Decisions without evidence citation | 0 |
| Fraud risk level accuracy (low / high / unknown) | 100.0 % |
| Fraud precision / recall / F1 @ 0.5 | 100.0 % / 100.0 % / 100.0 % (n=13) |
| Eligible amount exact match | 100.0 % (n=7) |
| Latency mean / p50 / p95 | 160.83 / 21.75 / 2300.03 ms |
| Failure rate | 0.0 % |
| Estimated cost per claim | 0.0 EUR |

### Fraud confusion matrix (threshold 0.5)

| | Predicted fraud | Predicted not fraud |
| --- | ---: | ---: |
| **Labelled fraud** | 4 | 0 |
| **Labelled not fraud** | 0 | 9 |

### Fraud errors

- None.
