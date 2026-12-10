# Running VeriClaim

All commands run from the repository root and use the project virtual environment `.venv`.
Call that environment's Python directly. A plain `streamlit run …`, `uvicorn …` or `python …` may pick up
another Python that lacks the dependencies, and fails with `ModuleNotFoundError: No module named 'rank_bm25'`.

## Install (once)

Python 3.11 is required (tested with 3.11.9). If `python --version` shows another version, use
`py -3.11 -m venv .venv` (Windows; with the Microsoft Store Python, which has no `py` launcher,
`python3.11 -m venv .venv`) or `python3.11 -m venv .venv` (macOS/Linux) instead.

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

## Web app (main demo)

```powershell
# Windows
.\.venv\Scripts\python.exe -m vericlaim serve
```

```bash
# macOS / Linux
.venv/bin/python -m vericlaim serve
```

It prints the address, opens the browser at http://127.0.0.1:8000 and serves the API under `/api`
(interactive docs at http://127.0.0.1:8000/api/docs; that page loads Swagger UI from a CDN, the app
itself makes no outside request). Options: `--port 8080`, `--no-browser`. It
listens on 127.0.0.1 only. The image model is loaded once at start-up (a few seconds, CPU).

- **No Node.js needed to run it.** The built front-end is committed in `web/dist`.
- **Three spaces**, chosen with the space switcher at the top right (demo only, no sign-in): Client (claim wizard and
  "My claim", French by default), Claims handler (queue, claim page, actions with a required reason,
  audit log) and Technical audit (pipeline walkthrough, degraded cases, evaluation, how it works).
- **Demo state** (submitted claims and the handler audit log) goes to `runtime/` (gitignored).
  Delete that folder to start again.
- **Change the front-end** (Node 18+): `cd web`, `npm ci`, then `npm run dev` (http://127.0.0.1:5173,
  with `python -m vericlaim serve` running for the API) or `npm run build` (rewrites `web/dist`).
  `web/.npmrc` sets `ignore-scripts=true`, which also disables the install-time telemetry of
  IBM's Carbon packages.

## Streamlit demo (fallback)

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
# the 4 synthetic cases, compared with data/synthetic-dataset/expected-results.json
.\.venv\Scripts\python.exe -m vericlaim run-all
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
Without them, seven tests are skipped (`pytest -rs` lists them); one more needs the voice extra and
its model. With both, the suite is 597 tests.

The five agents run in parallel after intake (one thread each, 180 s per-agent timeout). Set
`VERICLAIM_PARALLEL=0` to run them one after the other; the decisions and the EvidenceStore are the
same either way (`tests/test_parallel.py`).

## Optional: voice (speech-to-text)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt   # Windows
.venv/bin/python -m pip install -r requirements-voice.txt               # macOS / Linux
```

Restart `serve`; `http://127.0.0.1:8000/api/capabilities` then reports `"voice": true`. The Whisper
model (~460 MB for `small`) downloads on the first dictation. Details: docs/TEAM_README.md, *Voice*.

## CPU or GPU

The damage detector runs on CPU by default. To use a GPU, set `VERICLAIM_DEVICE` (for example
`$env:VERICLAIM_DEVICE = "0"` in PowerShell, or `VERICLAIM_DEVICE=0` in bash). Speech-to-text (only
with the voice extra) picks Whisper `medium` on a GPU when CTranslate2 can use one, otherwise `small`
on CPU; `VERICLAIM_WHISPER_DEVICE=cpu` or an empty `CUDA_VISIBLE_DEVICES` keeps it on CPU. With
`CUDA_VISIBLE_DEVICES=` set and `VERICLAIM_DEVICE` unset, nothing touches the GPU.

## Optional: natural-language explanation (local LLM)

Off by default; the decision never depends on it. Needs [Ollama](https://ollama.com) running locally.

```bash
ollama pull qwen2.5:3b
python -m vericlaim run --claim data/sample-claim/claim.json --llm    # or VERICLAIM_LLM=ollama
python -m eval.llm_writer_eval                                         # measure: results/llm_writer_metrics.json
ollama ps                                                              # PROCESSOR should read 100% CPU
```

It runs on CPU (`VERICLAIM_LLM_NUM_GPU=0`, the default). To use the GPU when nothing else is training,
set `VERICLAIM_LLM_NUM_GPU=99` (number of layers offloaded). In the web app, turn on "Explanation
writer" in the Technical audit view; in the Streamlit app, "Natural-language explanation (Qwen2.5,
local)" in the sidebar. If Ollama is not running, the
template text is kept and `trace.json` (`writer.reason`) says why.

## Hosting (optional)

The same app runs in one container (`deploy/container/Dockerfile`) and can be deployed to Azure
Container Apps with `deploy/azure/deploy.ps1`: [DEPLOYMENT.md](DEPLOYMENT.md).
