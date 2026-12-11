# Contributing (team reLU)

Read first: [docs/PLAN.md](docs/PLAN.md) (scope, ownership, interfaces, schedule) and
[docs/DECISIONS.md](docs/DECISIONS.md) (kit normalisation choices).

## Setup

```sh
pip install uv            # once
uv venv --python 3.12 .venv
uv pip install --python .venv -e ".[dev]"
# optional extras: ".[ocr]", ".[vision]", ".[photos]", ".[llm]", ".[ui]", ".[fixtures]"
.venv/Scripts/python -m pytest      # Windows
.venv/bin/python -m pytest          # Linux / macOS
```

Python 3.12 is the reference version (3.11-3.13 supported).

## Git workflow

- Everyone works on `BRANCH_reLU`. Pull with rebase before pushing: `git pull --rebase origin BRANCH_reLU`.
- Small commits, imperative messages (`Add citation validator`, `Fix OCR date parsing`).
- Stay inside the folders you own (PLAN.md §3). Changes to `vericlaim/models/` need agreement from both members.
- Before every push: `ruff check .` and `pytest` must pass, and `git status` must show no secrets, `.env`,
  dataset images, model weights over 10 MB (except `models/vehide_yolo26s.pt`, D-23), or personal files.

## Code conventions

- Python 3.11+ syntax, type hints everywhere, Pydantic v2 models for anything crossing a module boundary.
- No network access and no randomness in the default pipeline; generators take an explicit `--seed`.
- Every new evidence id follows `ev-<source>-<what>` (lowercase, digits, hyphens), e.g. `ev-doc-quote-amount`.
- Failures are values, not crashes: return a `StageResult` with an error state instead of raising past a stage.
- Tests live in `tests/`, one file per concern; any bug fix comes with a test.

## Data rules

Synthetic data only. Never commit real names, plates, addresses, signatures, API keys, VehiDE images or Kaggle
credentials. Generated splits go in `eval/splits/` (committed after the `rules-freeze` tag).
