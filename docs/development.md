# Development guide

How to set up the project on Windows, run the checks, and follow the team conventions.

## 1. Set up the environment (Windows)

Prerequisites: Anaconda or Miniconda, Git, and Node.js (for the frontend, later).

```powershell
conda create -n vericlaim python=3.11 -y
conda activate vericlaim
cd C:\path\to\HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
Copy-Item .env.example .env          # then set LLM_API_KEY (optional), see configuration.md
cd backend
pip install -e ".[dev]"              # core + test tools
# pip install -e ".[dev,ml]"         # + YOLOv8, embeddings, reranker (large download, CPU is fine)
```

`-e` (editable) means code changes are picked up without reinstalling. Reinstall only when `pyproject.toml` changes.

**VS Code**: `Ctrl+Shift+P` → *Python: Select Interpreter* → `anaconda3\envs\vericlaim`. Otherwise the editor reports packages as "not installed" even when they are.

## 2. Daily commands (from `backend/`)

| Task | Command |
|---|---|
| Run all tests | `pytest` |
| Run one test, verbose | `pytest -k health -v` |
| Lint | `ruff check .` |
| Auto-fix lint + sort imports | `ruff check . --fix` |
| Format | `ruff format .` |
| Start the API (auto-reload) | `uvicorn vericlaim.api.main:app --reload` |
| Health check | `curl.exe http://127.0.0.1:8000/health` |
| Interactive API docs | open `http://127.0.0.1:8000/docs` |

Run `pytest` and `ruff check .` before every push. Both must pass.

**Live tests** (opt-in, real network calls, cost a fraction of a cent): they need `LLM_API_KEY` in the root `.env`.

```powershell
$env:VERICLAIM_LIVE_LLM = "1"; pytest -m live -v; Remove-Item Env:VERICLAIM_LIVE_LLM
```

The real bge models are tested the same way, after `pip install -e ".[dev,ml]"`: `$env:VERICLAIM_LIVE_ML = "1"`.

## 3. Team workflow

- Work on the team branch `BRANCH_Bigote's`. Quote it in PowerShell because of the apostrophe: `git push origin "BRANCH_Bigote's"`.
- Build module by module: implement, test, document, review, then commit.
- Never commit `.env`, model weights (`models/*.pt`), VehiDE images, databases (`var/`, `*.db`) or training runs (`runs/`). They are all git-ignored.
- Check before committing:

  ```powershell
  git check-ignore -v .env   # must print a .gitignore rule
  git status                 # .env must not appear
  ```

## 4. Conventions

**Language**: code, comments, docstrings and documentation are written in English.

**Python**
- Python 3.11. Type hints on every function signature.
- A docstring on every module, class and public function.
- Line length is 100 characters (ruff rules `E, F, I, B, UP, SIM`).
- Configuration only through `vericlaim.config.get_settings()`. Never call `os.getenv` elsewhere.
- Data structures are Pydantic models in `vericlaim.schemas`. Do not pass raw dicts between modules.
- Errors become explicit error states (see [error-states.md](error-states.md)). They are never silently ignored.

**Tests**
- Tests run offline: LLM calls are mocked or use the deterministic fallback.
- Tests never depend on the local `.env`: build `Settings(_env_file=None, ...)`.
- Tests needing the `ml` extra or the YOLO weights are skipped when those are missing.

**Documentation**
- Every folder has a `README.md` with these 7 sections: Purpose, Inputs/Outputs, How it works, Design choices, Error handling, How to run/test, Limitations.
- When a module is delivered, update its README status line plus the relevant files in `docs/` (architecture, api, error states, limitations).
- Record each significant technical choice in [design-decisions.md](design-decisions.md).

**Security**
- Never print or log the API key.
- `/health` and every other endpoint return booleans or names, never secrets or absolute paths.

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| `conda` is not recognized in the VS Code terminal | Use *Anaconda Prompt*, or run `conda init powershell` once and reopen the terminal. |
| `ModuleNotFoundError: vericlaim` | Activate the env (`conda activate vericlaim`) and run `pip install -e ".[dev]"` from `backend/`. |
| VS Code shows "Package not installed" | Select the `vericlaim` interpreter (see section 1). |
| `[Errno 10048]` / port 8000 already in use | Stop the other uvicorn (`Ctrl+C`) or use `--port 8001`. |
| `/health` returns `llm.configured: false` | Check that `LLM_API_KEY` is set in the root `.env` (not `backend/.env`), that `LLM_ENABLED=true`, then restart uvicorn. |
| `/health` returns `status: degraded` | A required file is missing: check `resources` and the paths in `.env`. |
| `git push` fails on the branch name | Quote it: `"BRANCH_Bigote's"`. |
