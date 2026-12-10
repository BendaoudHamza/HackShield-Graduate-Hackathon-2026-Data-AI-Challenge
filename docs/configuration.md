# Configuration

VeriClaim reads its settings with `pydantic-settings` (`backend/vericlaim/config.py`).

## Where values come from

Values are read in this order of precedence:

1. **process environment variables** (for example `$env:LLM_ENABLED = "false"` in PowerShell);
2. the **`.env` file at the repository root**;
3. the **defaults** in `config.py` (listed below).

To create your local file:

```powershell
Copy-Item .env.example .env
```

`.env` is git-ignored and must never be committed. Only `.env.example`, which holds no real values, is versioned. Variable names are case-insensitive, and unknown variables are ignored.

## Variables

### LLM (LiteLLM -> OpenRouter)

| Variable | Default | Required | Role |
|---|---|---|---|
| `LLM_ENABLED` | `true` | no | Master switch. `false` = every agent uses its deterministic fallback; no network call is made. |
| `LLM_API_KEY` | *(empty)* | no | OpenRouter API key (`sk-or-…`, from https://openrouter.ai/keys). Stored as `SecretStr`: never logged, never returned by the API. Empty = fallback mode. |
| `LLM_MODEL` | `openrouter/openai/gpt-4o-mini` | no | LiteLLM model id, format `openrouter/<provider>/<model>`. |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` | no | OpenAI-compatible endpoint. |
| `LLM_TIMEOUT_S` | `30` | no | Timeout of one LLM call, in seconds (must be > 0). |
| `LLM_MAX_RETRIES` | `2` | no | Retries per LLM call on transient errors (0 to 5). |

### Paths

Relative paths are resolved against the **repository root**, not the current directory. Absolute paths are used as is.

| Variable | Default | Required | Role |
|---|---|---|---|
| `DATA_DIR` | `data` | yes (shipped) | Root of the claim datasets. |
| `CONTRACT_PATH` | `data/synthetic-dataset/contracts/auto-policy-synthetic.md` | yes (shipped) | Contract indexed by the RAG module. |
| `SCHEMA_PATH` | `contracts/evidence-store.schema.json` | yes (shipped) | EvidenceStore JSON Schema. |
| `DB_PATH` | `var/vericlaim.db` | no | SQLite database, created on demand (git-ignored). |
| `YOLO_WEIGHTS_PATH` | `models/vehide-yolov8-seg.pt` | no | YOLOv8-seg VehiDE weights. If missing, the image agent runs in degraded mode. |

### RAG (contract retrieval)

| Variable | Default | Required | Role |
|---|---|---|---|
| `RAG_USE_DENSE` | `false` | no | `false` = BM25 only, the evaluated mode. `true` = add bge embeddings + reranker **if** the `ml` extra is installed (optional, not evaluated: see [limitations.md](limitations.md)). |
| `RAG_DENSE_MODEL` | `BAAI/bge-small-en-v1.5` | no | Sentence-transformers bi-encoder (multilingual option: `BAAI/bge-m3`). |
| `RAG_RERANKER_MODEL` | `BAAI/bge-reranker-base` | no | Cross-encoder reranker (multilingual option: `BAAI/bge-reranker-v2-m3`). |

The models download to the Hugging Face cache on first use. If they cannot be loaded, retrieval falls back to BM25 automatically (see `backend/vericlaim/rag/README.md`).

### API

| Variable | Default | Required | Role |
|---|---|---|---|
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | no | Comma-separated origins allowed to call the API (Vite dev server). |

## LLM modes

| `LLM_ENABLED` | `LLM_API_KEY` | Result (`/health` → `llm.configured`) |
|---|---|---|
| `true` | set | LLM used, fallback only on failure (`true`) |
| `true` | empty | deterministic fallback everywhere (`false`) |
| `false` | any | deterministic fallback everywhere (`false`) |

The fallback mode is free, offline and reproducible. It is the mode used by the automated tests.

## Checking the configuration

Start the API and open `/health`:

```powershell
cd backend
uvicorn vericlaim.api.main:app --reload
curl.exe http://127.0.0.1:8000/health
```

- `llm.configured: true` means the key is loaded. The key itself is never shown.
- `resources.*` tells which files were found.
- `status: degraded` means a required file (data dir, contract or schema) is missing.

To print the resolved settings from Python, without the key:

```powershell
python -c "from vericlaim.config import get_settings as g; s=g(); print(s.llm_configured, s.llm_model, s.contract_path)"
```

## Invalid values

Invalid values fail fast at startup with a Pydantic validation message, for example `LLM_TIMEOUT_S=-1` or `LLM_MAX_RETRIES=abc`.
