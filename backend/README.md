# VeriClaim backend: step 1 (intake + validation) and step 2 (image agent)

```text
(1) Intake + validation | Pydantic schema, dates, required files present
                        | invalid_input -> HUMAN
(2) Image agent         | damage model on photos, pHash for reused photos -> ev-image-* evidence
```

FastAPI + Pydantic v2 + SQLAlchemy 2 + Postgres 16.

## Run

From the repo root:

```bash
docker compose up -d                  # Postgres on localhost:5432 (user/password/db: vericlaim)
cd backend
uv sync
uv run vericlaim-load --reset         # create the tables, load policies.json + claims.json
uv run uvicorn vericlaim.api:app --reload --port 8000
uv run vericlaim-analyse              # step 2: image agent on every 'received' claim
uv run pytest                         # 62 tests (the database tests use the vericlaim_test database)
uv run ruff check src tests           # lint, including McCabe complexity (max 10)
```

Step 2 needs the damage model weights in `models/damage_best.pt` (40.5 MB, ignored by git):

```bash
mkdir -p ../models && curl -L -o ../models/damage_best.pt \
  https://huggingface.co/shanexf/car-damage-yolo11m-ft/resolve/0f389e0277d4c92bdeb97f69f6c5a17a76325a02/damage_best.pt
# sha256: c3897968f77c7624a32a269ea6c8d92100f14d4383743f8be353de2f92e2d3e1
```

`vericlaim-load` can be run again at any time (`--reset` drops the tables first, and with them the
claims sent from the portal). The connection string is `VERICLAIM_DATABASE_URL`
(default `postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim`).

## What step 1 does

| Check | Result when it fails |
|---|---|
| Pydantic schema: `claim_id`, `policy_id`, `incident.date` (ISO), `incident.type` (collision, theft, glass, mechanical_failure), `incident.description`, `estimated_amount_eur > 0` | `status = human_review`, `error_state = invalid_input`, field named in `validation_errors` |
| Policy exists | same |
| Incident date is not in the future | same |
| Each file: type from its bytes (not its name), readable, quality (photo too dark / blank / too small) | unsupported file → `invalid_input`; low quality → noted on the file |
| Required files present: collision = damage photo + repair estimate, mechanical_failure = repair estimate | listed in `missing_documents` (not an input error: the claim continues and a later step decides) |

Step 1 never decides coverage. A claim that fails is stored anyway, so a person can review it.

## Reading the data (for step 2)

Three tables and one view:

**`claims`** — one row per claim. The `claims.json` fields, flattened:

| column | type | from claims.json |
|---|---|---|
| `claim_id` | text, primary key | `claim_id` |
| `policy_id` | text | `policy_id` |
| `incident_date` | date | `incident.date` |
| `incident_type` | text | `incident.type` |
| `incident_description` | text | `incident.description` |
| `incident_location` | text, null for the dataset | `incident.location` (portal only) |
| `estimated_amount_eur` | numeric | `estimated_amount_eur` |
| `attachments` | text[] | `attachments`, as paths from the repo root |
| `reported_by` | text | `reported_by` |
| `status` | text | step 1 result: `received` or `human_review` |
| `error_state` | text | `invalid_input` or null |
| `validation_errors` | jsonb | `[{"field": ..., "message": ...}]` |
| `missing_documents` | text[] | e.g. `{repair_estimate}` |
| `created_at` | timestamptz | |

**`policies`** — `policies.json`: `policy_id`, `product`, `effective_from`, `effective_to`, `coverage text[]`,
`deductible_eur`.

**`attachment_files`** — the file behind each path in `claims.attachments`: `path` (same string),
`detected_type` (photo, svg, pdf, text, audio, unsupported), `content_type`, `quality` (ok, low),
`quality_note`, `sha256`, `size_bytes`, `content` (the bytes). Next steps can read every file from Postgres
without access to this disk.

**`claims_json`** (view) — each claim back in the exact `claims.json` shape, with its step 1 result:

```sql
-- claims ready for step 2
select claim from claims_json where status = 'received';

-- a claim and its files
select c.claim_id, f.path, f.detected_type, f.quality, f.content
from claims c join attachment_files f on f.path = any(c.attachments)
where c.claim_id = 'CLM-SYN-001';
```

```python
import psycopg
with psycopg.connect("postgresql://vericlaim:vericlaim@localhost:5432/vericlaim") as conn:
    for (claim,) in conn.execute("select claim from claims_json where status = 'received'"):
        print(claim["claim_id"], claim["incident"]["type"], claim["attachments"])
```

## Step 2: image agent

`uv run vericlaim-analyse` (or `--claim CLM-...` for one claim, any status) reads each claim's usable images from
Postgres and writes `ev-image-*` records (contracts/evidence-store.schema.json) into `evidences`. Running it again
replaces the agent's records for that claim. Each run is logged in `agent_runs`.

| Input | What happens | Records |
|---|---|---|
| Real photo (`damage_closeup`, `whole_car`) | damage model [car-damage-yolo11m-ft](https://huggingface.co/shanexf/car-damage-yolo11m-ft): dent, scratch, crack, shattered_glass, broken_lamp, flat_tire | one per box: `ev-image-<slot>-<type>-<n>`, `level` = `damage` (score >= 0.5) or `possible` (0.25 to 0.5), confidence = score. No box >= 0.25: `ev-image-<slot>-clear`, confidence 0.5 |
| Photo marked low quality only because it is too small (short side < 640 px) | analysed like any photo | the same records, each with `photo_quality` = `low` and `quality_note` |
| Photo too dark, blank or unreadable at intake | skipped | none |
| `number_plate` photo | skipped (shows no damage) | none |
| SVG drawing (synthetic dataset) | its `<title>`/`<desc>` text is read (temporary shortcut) | `ev-image-<file>-damage` (with `zone` when named) or `-clear`, confidence 0.5 |
| Any photo | pHash (64 bits) compared with the photos of earlier claims | `-reused` (<= 5 bits differ, fraud signal `attachment_reused`), `-similar` (6 to 10, a note), `-duplicate` (same photo twice in this claim, a note) |
| A photo or the model fails | the claim continues | `ev-image-<slot>-error`, run status `error` |

v1 does not say **where** the damage is: a car-parts model is planned for v2. Severity is not estimated.

Settings (`VERICLAIM_` environment variables): `DAMAGE_MODEL_PATH`, `DAMAGE_CONF_POSSIBLE` (0.25),
`DAMAGE_CONF_CONFIRMED` (0.5), `CLEAR_CONFIDENCE` (0.5), `SVG_CONFIDENCE` (0.5), `PHASH_REUSED_MAX` (5),
`PHASH_SIMILAR_MAX` (10).

Tables: **`evidences`** (`claim_id`, `evidence_id`, `agent`, `source_type`, `source_ref`, `claim`, `confidence`,
`attributes`), **`agent_runs`** (`claim_id`, `agent`, `status`, `model`, `evidence_count`, `errors`, `ran_at`), and
the new column **`attachment_files.phash`**.

## API (used by the customer portal)

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | database reachable |
| GET | `/policies/{policy_id}?incident_date=&incident_type=` | found, active on that date, type covered, deductible |
| POST | `/files/check` | checks one file as soon as the customer adds it (type, quality, amount and date read from an estimate) |
| POST | `/claims` | multipart form: `policy_id`, `incident_date`, `incident_type`, `incident_location`, `description`, `estimated_amount_eur` and the files `damage_closeup`, `whole_car`, `number_plate`, `repair_estimate`, `constat`, `garage_invoice`, `voice_statement`. Runs step 1 and stores the claim. |
| GET | `/claims/{claim_id}` | the stored claim and its step 1 result |
| GET | `/claims/{claim_id}/evidences` | the step 2 evidence records of the claim and the agent runs |

Files sent from the portal are written to `data/uploads/<claim_id>/<slot>.<ext>` (ignored by git) and
stored in `attachment_files`.

## Files

```text
src/vericlaim/
  config.py     settings (VERICLAIM_ env vars)
  db.py         tables and the claims_json view
  intake.py     step 1: Pydantic schema, file checks, estimate reading, validate_claim()
  store.py      writes results to Postgres, loads the dataset
  load_data.py  the vericlaim-load command
  api.py        FastAPI app
  evidence.py        the Evidence record (contract) and evidence_id()
  evidence_store.py  what the step 2 agents read from and write to Postgres
  analyse.py         the vericlaim-analyse command
  agents/
    image_agent.py   step 2 rules: boxes, clear, SVG text, reused / similar / duplicate, errors (no database)
    detector.py      the damage model behind a small interface (a fake one is used in tests)
    photo_hash.py    pHash and closest match
    svg_reader.py    the SVG text shortcut
```
