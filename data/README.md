# data

> Status: provided by the starter kit (synthetic data only).

## Purpose

Input data of the project. Everything here is **synthetic** or public. Never add real personal data.

## Inputs/Outputs

| Folder | Content |
|---|---|
| `sample-claim/` | one demo claim: `claim.json`, damage pictures (SVG), repair estimate, expected EvidenceStore |
| `synthetic-dataset/` | `claims.json`, `policies.json`, `contracts/auto-policy-synthetic.md` (clauses C-01…), `expected-results.json` (4 reference cases) |
| `vehide/` | instructions to download VehiDE locally (images are git-ignored) |
| `real-photos/` | 6 real car photos from Pexels (licence plates blurred) with expected labels, to check the image agent |

## How it works

The backend reads these paths through `config.py` (`DATA_DIR`, `CONTRACT_PATH`). `eval/` reads `expected-results.json` as ground truth.

Expected results of the 4 reference cases:

| Case | Decision | Route | Citations |
|---|---|---|---|
| CLM-SYN-001 | covered (eligible 1550 EUR) | automatic | C-01, C-05 |
| CLM-SYN-002 | undetermined | human_review | C-03 |
| CLM-SYN-003 | undetermined | fraud_review | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | C-02 |

## Design choices

Starter-kit files are kept unchanged, so the organizers' evaluation stays comparable across teams.

## Error handling

`/health` reports `resources.data_dir` and `resources.contract`. If they are missing, the status is `degraded`.

## How to run/test

`pytest backend/tests/test_smoke.py::test_default_paths_exist`

## Limitations

4 reference cases is a small set. `eval/` adds generated perturbations. VehiDE (Apache 2.0) must be downloaded separately: see [vehide/README.md](vehide/README.md).
