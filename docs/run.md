# Running VeriClaim

All commands run from the repository root and use the project virtual environment `.venv`.
Call that environment's Python directly. A plain `streamlit run …` or `python …` may pick up
another Python that lacks the dependencies, and fails with `ModuleNotFoundError: No module named 'rank_bm25'`.

## Install (once)

Python 3.11 is required (tested with 3.11.9). If `python --version` shows another version, use
`py -3.11 -m venv .venv` (Windows) or `python3.11 -m venv .venv` (macOS/Linux) instead.

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# macOS / Linux
.venv/bin/python -m pip install -r requirements.txt
```

Photo analysis needs `ultralytics` (in `requirements.txt`) and `models/damage_yolo11s.pt` (committed).
If either is missing, the pipeline still runs: photos are marked "vision model unavailable" and the
claim goes to human review.

## Demo app

```powershell
# Windows
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

```bash
# macOS / Linux
.venv/bin/python -m streamlit run app/streamlit_app.py
```

Then open http://localhost:8501.

## Command line

Replace `.\.venv\Scripts\python.exe` with `.venv/bin/python` on macOS / Linux.

```powershell
# one claim
.\.venv\Scripts\python.exe -m vericlaim run --claim data/sample-claim/claim.json
# one claim from a format B dataset
.\.venv\Scripts\python.exe -m vericlaim run --dataset data/demo-photo-claims/claims.json --claim-id PHO-001
# evaluation: writes results/metrics.md, metrics.json and the figures
.\.venv\Scripts\python.exe -m vericlaim evaluate
# tests and lint
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

The photo claims (`PHO-*`) need the VehiDE images locally; see [data/demo-photo-claims/README.md](../data/demo-photo-claims/README.md).

## CPU or GPU

Inference runs on CPU by default. To use a GPU, set `VERICLAIM_DEVICE` (for example
`$env:VERICLAIM_DEVICE = "0"` in PowerShell, or `VERICLAIM_DEVICE=0` in bash). With the variable
unset, the code, the tests and the app never touch the GPU.
