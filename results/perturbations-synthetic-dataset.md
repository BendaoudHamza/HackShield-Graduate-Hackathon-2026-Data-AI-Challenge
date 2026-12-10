## Perturbation benchmark: `synthetic-dataset`

33 perturbed runs (+ baseline), local mode, commit `1cc033f`. Robustness (perturbed runs passing their rule): **100%**, crashes: 0.

| Perturbation | Kind | Runs | Pass | Explained | Statuses |
| --- | --- | ---: | ---: | ---: | --- |
| `none` | baseline | 4 | 100% | 100% | ok 2, needs_human_review 2 |
| `missing_estimate` | blocking | 3 | 100% | 100% | low_quality 3 |
| `missing_image` | blocking | 3 | 100% | 100% | needs_human_review 3 |
| `corrupt_image` | blocking | 3 | 100% | 100% | low_quality 3 |
| `corrupt_estimate` | blocking | 3 | 100% | 100% | extraction_failed 3 |
| `scanned_estimate` | blocking | 3 | 100% | 100% | extraction_failed 3 |
| `empty_description` | blocking | 4 | 100% | 100% | needs_human_review 3, ok 1 |
| `missing_field` | invalid | 4 | 100% | 100% | invalid_input 4 |
| `date_before_policy` | contradiction | 3 | 100% | 100% | needs_human_review 3 |
| `estimate_before_incident` | contradiction | 2 | 100% | 100% | needs_human_review 2 |
| `inflated_amount` | contradiction | 2 | 100% | 100% | needs_human_review 2 |
| `benign_amount` | benign | 3 | 100% | 100% | ok 2, needs_human_review 1 |

### Errors by pipeline stage

| Stage | Errors |
| --- | --- |
| estimate_agent | extraction_failed 6, low_quality 3 |
| image_agent | low_quality 3 |
| input_validation | invalid_input 4 |

### Failed runs

- None.
