## Perturbation benchmark: `test-split`

158 perturbed runs (+ baseline), local mode, commit `1cc033f`. Robustness (perturbed runs passing their rule): **100%**, crashes: 0.

| Perturbation | Kind | Runs | Pass | Explained | Statuses |
| --- | --- | ---: | ---: | ---: | --- |
| `none` | baseline | 16 | 100% | 100% | ok 9, needs_human_review 7 |
| `missing_estimate` | blocking | 15 | 100% | 100% | low_quality 15 |
| `missing_image` | blocking | 13 | 100% | 100% | needs_human_review 13 |
| `corrupt_image` | blocking | 13 | 100% | 100% | low_quality 13 |
| `corrupt_estimate` | blocking | 15 | 100% | 100% | extraction_failed 15 |
| `scanned_estimate` | blocking | 15 | 100% | 100% | extraction_failed 15 |
| `empty_description` | blocking | 16 | 100% | 100% | needs_human_review 14, ok 2 |
| `missing_field` | invalid | 16 | 100% | 100% | invalid_input 16 |
| `date_before_policy` | contradiction | 14 | 100% | 100% | needs_human_review 14 |
| `estimate_before_incident` | contradiction | 13 | 100% | 100% | needs_human_review 13 |
| `inflated_amount` | contradiction | 13 | 100% | 100% | needs_human_review 13 |
| `benign_amount` | benign | 15 | 100% | 100% | ok 9, needs_human_review 6 |

### Errors by pipeline stage

| Stage | Errors |
| --- | --- |
| estimate_agent | extraction_failed 30, low_quality 15 |
| image_agent | low_quality 13 |
| input_validation | invalid_input 16 |

### Failed runs

- None.
