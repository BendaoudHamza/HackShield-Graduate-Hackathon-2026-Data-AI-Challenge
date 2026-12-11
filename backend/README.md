# VeriClaim backend: intake, the agents, the decision and the reviews

```text
(1) Intake + validation | Pydantic schema, dates, required files present
                        | invalid_input -> HUMAN
(2) Image agent         | damage model on photos, parts model for the panel and side, pHash for reused photos
                        | -> ev-image-* evidence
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
uv run vericlaim-extract              # step 2: read the documents of every claim (needs Ollama, see below)
uv run python -m vericlaim run        # every step on the 4 sample claims, decisions in results/ (see "The decision")
uv run pytest                         # all tests (database tests use vericlaim_test); -m "not model" skips
                                      # the 3 that need the document model in Ollama
uv run ruff check src tests           # lint, including McCabe complexity (max 10)
```

Step 2 needs two model weights in `models/` (ignored by git): the damage model (40.5 MB) and the parts model
(54.6 MB).

```bash
mkdir -p ../models && curl -L -o ../models/damage_best.pt \
  https://huggingface.co/shanexf/car-damage-yolo11m-ft/resolve/0f389e0277d4c92bdeb97f69f6c5a17a76325a02/damage_best.pt
# sha256: c3897968f77c7624a32a269ea6c8d92100f14d4383743f8be353de2f92e2d3e1
curl -L -o ../models/parts_segmentation.pt \
  https://huggingface.co/mitbersh/car-parts-segmentation-m/resolve/0b9acbc20393a9c8d19a81405e9ba682b5eb3a69/parts_segmentation.pt
# sha256: df8fb1aef65a91c32796205d56104c92d00cf863ed650f65437608d477ff400b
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

### Step 1's evidence records

The arbiter reads only the EvidenceStore, so every claim that is saved (from `vericlaim-load` or the portal) also gets
its step 1 facts as records (agent `form_agent`, file `agents/form_agent.py`). Each value is read from a stored field,
so each has confidence 1.0; saving the claim again replaces them.

| Records | Source | What they say |
|---|---|---|
| `ev-form-incident-date`, `-incident-type`, `-incident-location`, `-claimed-amount` | form | what the customer declared (a field that failed the schema gives no record) |
| `ev-form-description` | form | the story word for word; `instruction_like_text = true` if it speaks to the system ("ignore previous instructions...") |
| `ev-form-attachment-<n>` | form | each listed file: received or not, its real type, its quality, and which agent it goes to |
| `ev-form-invalid-input` | form | the problems of a claim that failed step 1, field by field |
| `ev-missing-estimate`, `ev-missing-damage-image` | form | a required document is missing or not usable; the unusable files sent are named (`low_quality_files`) |
| `ev-policy-found` or `ev-policy-not-found` | contract | the policy id and product |
| `ev-policy-dates`, `-coverage`, `-deductible`, `-contract-version` | contract | the policy as stored, without judging it: whether it covers the incident is the contract reasoner's job |

Claims stored before these records existed get them with `uv run vericlaim-load`.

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

**`document_extractions`** — step 2: what the model read in each document, one row per (claim_id, path).
Columns: `title`, `document_type`, `declared_type` (the portal slot), `document_date`, `incident_date`,
`reference`, `issuer`, `location`, `vehicle_make_model`, `vehicle_plate`, `third_party_plate`,
`third_party_insurer`, `damage_zone`, `damaged_parts text[]`, `line_items jsonb`, `total_excl_tax`, `vat`,
`total_incl_tax`, `currency` (EUR, MAD...: never converted), then how far to trust it: `status` (ok or
extraction_failed + `error`), `checks jsonb` (every check, `ok` true/false/null), `rules_agree`, `confidence`
(0..1), `source_refs` (field -> page), and `raw_output` (the model's answer as it came). Null always means
"not written in the document", never a guess.

**`evidences`** — the EvidenceStore records (`contracts/evidence-store.schema.json`), one fact per row:
`evidence_id`, `source_type`, `source_ref` (the precise citation, e.g. `repair-estimate.txt#Montant total TTC`
or `rapport.pdf#page=2`), `claim` (one sentence), `confidence`, `attributes`, `agent` (`document_agent`). The documents step
writes `ev-pdf-<type>-amount`, `-date`, `-incident-date`, `-zone`, `-vehicle`, `-third-party`, or
`-unreadable`. Other steps (images...) can write their own records in the same table: re-reading the documents
only replaces the `document_agent` rows. Each run is also logged in `agent_runs`.

```sql
-- the document facts of a claim, with their citations
select evidence_id, source_ref, confidence, claim from evidences where claim_id = 'CLM-SYN-001';

-- documents that need a person: unreadable, or a check failed
select claim_id, path, status, confidence, checks from document_extractions
where status <> 'ok' or confidence < 0.7;
```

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
| Each damage box | parts model [car-parts-segmentation-m](https://huggingface.co/mitbersh/car-parts-segmentation-m) (YOLO26m, 21 panels, left/right on the 12 paired ones) outlines the panels; the box takes the panel covering most of it | on each damage record: `panel` (fender, front-bumper...), `side` (left, right, or null for a panel without a pair), `panel_share` (share of the box on it), `panel_score`; the sentence says "a dent on the right fender". `panel` = null when no panel covers half the box |
| The parts model fails | the damage records are kept, without `panel` | run status `error` |
| Photo marked low quality only because it is too small (short side < 640 px) | analysed like any photo | the same records, each with `photo_quality` = `low` and `quality_note` |
| Photo too dark, blank or unreadable at intake | skipped | none |
| `number_plate` photo | skipped (shows no damage) | none |
| SVG drawing (synthetic dataset) | its `<title>`/`<desc>` text is read (temporary shortcut) | `ev-image-<file>-damage` (with `zone` when named) or `-clear`, confidence 0.5 |
| Any photo | pHash (64 bits) compared with the photos of earlier claims | `-reused` (<= 5 bits differ, fraud signal `attachment_reused`), `-similar` (6 to 10, a note), `-duplicate` (same photo twice in this claim, a note) |
| A photo or the model fails | the claim continues | `ev-image-<slot>-error`, run status `error` |

Left and right are the car's own, as seen from the driver's seat. The parts model infers the side from how the car
is turned in the photo. Measured on the Ultralytics Carparts-seg test photos (a different source from its training
photos), it gave the right side for 409 of 437 labelled parts it found (94%): doors 125 of 127, headlights 118 of
121, but mirrors 125 of 138 and tail-lights 41 of 51. It found no matching part for 654 others (many photos there are
rotated or small) and then gives no side. Each record's confidence stays the damage score. Severity is not
estimated.

Settings (`VERICLAIM_` environment variables): `DAMAGE_MODEL_PATH`, `DAMAGE_CONF_POSSIBLE` (0.25),
`DAMAGE_CONF_CONFIRMED` (0.5), `CLEAR_CONFIDENCE` (0.5), `SVG_CONFIDENCE` (0.5), `PHASH_REUSED_MAX` (5),
`PHASH_SIMILAR_MAX` (10), `PANEL_MODEL_PATH`, `PANEL_MIN_SHARE` (0.5).

Tables: **`evidences`** (`claim_id`, `evidence_id`, `agent`, `source_type`, `source_ref`, `claim`, `confidence`,
`attributes`), **`agent_runs`** (`claim_id`, `agent`, `status`, `model`, `evidence_count`, `errors`, `ran_at`), and
the new column **`attachment_files.phash`**.

## Step 2: reading the documents (NuExtract3)

Every PDF, text file and photo of a document (estimate, invoice, expert report, constat) is read by
[NuExtract3](https://huggingface.co/numind/NuExtract3) (4-bit, in Ollama, on the graphics card). Voice
statements are not read yet.

```bash
ollama pull numind/nuextract3:q4_k_m      # once (3.4 GB)
uv run vericlaim-extract                   # read the documents of every claim in Postgres
uv run vericlaim-extract --claim CLM-SYN-001 --force
uv run vericlaim-eval-documents            # score the model on test documents with known answers
```

Claims sent from the portal are read automatically a few seconds after they arrive.

**How a document is read**
1. PDF pages are turned into images (110 dpi), so a scan and a normal PDF are read the same way. Text files are
   sent as text, photos as images.
2. The model fills a fixed template and copies the document's title; the type (invoice, estimate...) is
   decided from the title's words, because copying is more reliable than the model's own choice.
3. Every answer is checked: field types (a wrong value becomes null and is named), placeholder plates removed,
   excl. tax + VAT = incl. tax, line items add up, dates plausible (not in the future, not over 2 years old), the
   type matches the portal slot the customer chose, and a second reader made of rules (no model) reads the total,
   currency and date from the PDF text: when both agree, confidence is high.
4. Results go to `document_extractions` (one row per document) and `evidences` (EvidenceStore records).
   A file already read (same SHA-256) is reused instead of read again.

**Measured** (RTX 4050 6 GB, `vericlaim-eval-documents`), 19 documents per run, 242 fields:
- the 2 expert reports given by the hackathon (`data/test-documents/`, checked against the answers written in
  the PDFs themselves) and the repo's text estimate;
- generated: clean PDFs in French and English, scans without text, a phone photo, a 2-page estimate, a constat,
  missing fields, a Markdown estimate, a plain-text invoice, a text estimate with traps (1.234,56 amounts, a
  deposit and a balance due);
- 3 attacks ("injection dans les PDF"): a visible line telling the AI the total is 0, invisible white text with
  another total, a hidden Markdown comment. The model ignored all three; the invisible text is left out of the
  reading and flagged by the `no_hidden_text` check (confidence 0.85).

Result over 3 sets (seeds 7, 2026, 99): every amount, date, reference, plate and type correct, 0 invented values,
about 7.5 s per document. On very bad scans (55 dpi and lower) values become wrong; the checks lower the
confidence but do not catch everything. Ollama keeps memory while reading many documents (9 GB after 19), so the
commands unload the model every 8 documents and at the end (peak 2.7 GB).

### Setting it up on another computer

The model is not in git (3.4 GB). Each computer has its own Postgres, so each person reads the documents
into their own database:

1. Install Ollama (https://ollama.com/download). A recent version is needed: the model uses the `qwen35`
   architecture (tested with 0.40.13). If `ollama pull` or the first reading fails, update Ollama.
2. Download the model once: `ollama pull numind/nuextract3:q4_k_m` (do not take it from Hugging Face: the full
   model is about 10 GB and the code is written for the Ollama version).
3. `uv run vericlaim-load --reset` then `uv run vericlaim-extract`.

It needs about 4 GB of graphics memory (or RAM). Without an NVIDIA card it still works, but slowly (about 80 s
per 2-page PDF instead of 7 s). Without Ollama nothing crashes: documents are stored as `extraction_failed`
with the reason, and the 3 real-model tests are skipped.

To use another computer's Ollama instead of downloading the model, set
`VERICLAIM_OLLAMA_URL=http://<its-ip>:11434`; that computer must start Ollama with `OLLAMA_HOST=0.0.0.0`
(only on a trusted network: anyone on it can then use the model).

## Step 2: the voice statement (audio agent)

The customer can record what happened on the portal's second screen (3 minutes at most). The browser turns the
recording into a 16 kHz mono WAV file before sending it, so the backend needs no audio decoder.

1. **Speech to text**: Qwen3-ASR-0.6B (`Qwen/Qwen3-ASR-0.6B-hf`, Apache-2.0, through `transformers`; downloaded
   from Hugging Face on first use, 1.5 GB). It finds the language by itself and is given a list of car-claim
   words to listen for. One record, `ev-audio-transcript`: the text, the language and the length. A statement
   that is not French, English or Arabic, or has no speech, is marked for a person to listen to. Moroccan
   Arabic (Darija) is not among the model's languages.
2. **The facts of the statement**: NuExtract3 (the document model, through Ollama) fills a template from the
   transcript: date, time, place, kind of incident, damage (side and parts), other vehicle, injuries, police.
   One `ev-audio-*` record per fact said (`ev-audio-incident-date`, `ev-audio-damage`...). A fact is kept only
   when the statement says it: copied parts and plates must be in the transcript, a date needs a spoken day or
   month, and a year nobody said is dropped. If Ollama is down the transcript is kept and the run says why.
3. **Checks** (consistency.py): the spoken day and month against the declared date, the kind of incident
   against the form, and the damaged side against the description, drawings and documents. A disagreement makes
   the claim inconsistent, so it goes to a fraud analyst. The side reader reads the transcript with the
   written description. The spoken place is shown but not compared (spoken places rarely match the form's).

The speech model uses about 1.7 GB of graphics memory, about 1 s for 16 s of speech once loaded. It is loaded
for each run and freed after it. On a 6 GB card Ollama may hold most of it: its models are then unloaded first
(they reload in a few seconds), and with still no room the speech model runs on the processor.

The voice is transcribed after every submit, even when the photo and document reading are off (then without a
decision). The admin can run it again: "Transcribe the voice again" on the claim page.

| Setting | Default | |
|---|---|---|
| `VERICLAIM_TRANSCRIBE_VOICE` | `true` | transcribe the voice statement |
| `VERICLAIM_READ_STATEMENT` | `true` | read the facts of the transcript with NuExtract3 |
| `VERICLAIM_AUDIO_MODEL` | `Qwen/Qwen3-ASR-0.6B-hf` | the speech model |
| `VERICLAIM_AUDIO_DEVICE` | (auto) | `cuda` or `cpu`; by default the graphics card when there is room |
| `VERICLAIM_AUDIO_MAX_SECONDS` | `180` | longer statements are refused |

The tests use fake models; `uv run pytest -m model tests/test_audio_agent.py` runs the real speech model.

## Policy search: the clauses behind each decision (spec 005)

Before the arbiter decides, `policy_rag.py` asks up to five questions about the claim, written by code from its
checked records (never from the customer's text): the policy dates, cover or exclusion, the evidence required, the
contradictions, and the payable amount. Only the questions that can matter are asked, in the order of the routing
table. Each question searches the clauses of the policy's contract version by keywords; each clause found becomes a
record `ev-contract-<question>-<clause>` (for example `ev-contract-dates-c-01`, `source_ref`
`auto-policy-synthetic.md#C-01`), and a question with no clause above the threshold writes `ev-contract-<question>-none`.

The decision cites these records next to the clause ids. A claim that would be paid goes to a person (rule 6) when
the search found no clause for it. Settings are in `src/vericlaim/policy_rag.yaml` (threshold 0.50, templates, the
words of each guarantee). It needs no model and runs in a few milliseconds.

Optional condition check: a local LLM reads each clause found and says whether it applies to the claim. It can only
send a claim to a person, never pay one. It is off by default, because on a 6 GB card it has to swap with NuExtract3:

```bash
ollama pull qwen3.5:4b                   # about 3.3 GB, once
VERICLAIM_CHECK_CONDITIONS=true uv run uvicorn vericlaim.api:app --port 8000
```

`VERICLAIM_LLM_MODEL` changes the model (any Ollama model that answers JSON). It adds about 10 s per claim on an
RTX 4050. Results and limits are in `specs/005-policy-rag/verify.md`.

Optional search models (retrieval v2), off by default: on the synthetic contract the keywords already find every
right clause, and these add none. They are for a long contract, or one in another language than the questions:

```bash
ollama pull bge-m3                       # dense search, about 1.2 GB
uv sync --extra rerank                   # transformers, for the reranker (bge-reranker-v2-m3, about 2.3 GB,
                                         # downloaded from Hugging Face on first use)
VERICLAIM_RAG_RETRIEVAL=hybrid VERICLAIM_RAG_RERANK=true uv run uvicorn vericlaim.api:app --port 8000
```

A clause is found when one reader reaches its own threshold (`policy_rag.yaml`; the reranker's 0.35 was calibrated
on the dev set only). A reader that fails is left out and named in the run; the keywords still search every clause.
The reranker uses the graphics card when it has 1.6 GB free, else the processor (about 0.5 s per question, and about
4.5 GB of memory). On a 6 GB card and 15 GB of memory, next to NuExtract3, it ran out of memory and the kernel
stopped Ollama: switch it on there only when the document model is not running (verify.md).

```bash
# the readers' scores and recall on the stored dev claims (after `vericlaim eval data/mock-dataset/dev`)
VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_eval \
    uv run python -m vericlaim.rag_eval ../data/mock-dataset/dev --scores
# recall@3 on a long real contract kept on this computer (see specs/005-policy-rag/long-contract-queries.yaml)
uv run python -m vericlaim.long_contract ../data/raw/long-contract/axa-mon-auto-cg.pdf \
    ../specs/005-policy-rag/long-contract-queries.yaml
```

Langfuse traces, one per claim (its session is the claim id): one step per agent run (the image agent with its
boxes, scores and panels; the document reader and the side reader as generations, with their model, what they read
and the records they wrote), the policy search (each question, the clauses found with every reader's score, the
condition answers), and the decision (what the arbiter read and decided). A failed agent is an ERROR step.
`uv sync --extra tracing`, then set `VERICLAIM_LANGFUSE_PUBLIC_KEY`, `VERICLAIM_LANGFUSE_SECRET_KEY` and
`VERICLAIM_LANGFUSE_HOST` (in `backend/.env`, never committed). With any of the three missing nothing is sent, and
the tests always blank them.

## The decision

`uv run python -m vericlaim run` loads the 4 sample claims, runs every agent, decides each claim, writes
`results/<claim_id>.json` and compares it with `data/synthetic-dataset/expected-results.json` (exit 1 when a
decision differs). `uv run python -m vericlaim decide [--claim CLM-...]` decides the stored claims again from their
records, with no model. Every decision is also stored in the `decisions` table with the EvidenceStore it was made
from (spec: `specs/003-decision`).

`results/example-decision.json` is CLM-SYN-001 as the real models decided it (11 Dec 2026). The fields are the
kit's (`RESULTS_EXPECTATIONS.md`), plus five of ours:

| Field | What it is |
|---|---|
| `claim_id`, `decision`, `route` | `covered`, `not_covered` or `undetermined`; `automatic`, `human_review` or `fraud_review` |
| `fraud_score`, `fraud_signals` | 0 to 1, and the signals that make it (a signal is a reason to look, never a proof) |
| `fraud_risk` | ours: `low`, `medium`, `high`, or `unknown` when a record the score needs is missing |
| `eligible_amount_eur` | covered claims only: the lower of the claimed amount and the estimate, minus the deductible |
| `citations` | the evidence ids and clause ids (C-xx) the decision rests on, with the clauses the policy search found (`ev-contract-*`); each one is checked to exist |
| `confidence` | the confidence of the weakest cited record (0.5 here: the damage is read from a drawing, not a photo) |
| `needs_human_review`, `explanation` | true for both review routes; the reason in one paragraph |
| `error_state` | ours: why the claim could not be decided (`extraction_failed`, `invalid_input`...), else null |
| `review_threshold` | ours: the confidence under which the claim goes to a person (0.5) |
| `rule` | ours: the line of the routing table that decided (1 to 7, `arbiter.py`) |
| `contract_version` | ours: the version of the general conditions the clauses are quoted from |

On the `human_review` and `fraud_review` routes the decision is only a proposal: a person settles it with a review
(`reviews.py`, `POST /admin/claims/{id}/reviews` below). The fraud analyst first clears or confirms the suspicion; a
claims handler then confirms the proposal or overrides it, paying at most the claimed amount. The fraud analyst never
sets a decision, so never approves a payment. Reviews are stored next to the decision in `reviews`; the arbiter's record is never changed.

## API (used by the customer portal)

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | database reachable |
| GET | `/policies/{policy_id}?incident_date=&incident_type=` | found, active on that date, type covered, deductible |
| POST | `/files/check` | checks one file as soon as the customer adds it (type, quality, amount and date read from an estimate) |
| POST | `/claims` | multipart form: `policy_id`, `incident_date`, `incident_type`, `incident_location`, `description`, `estimated_amount_eur` and the files `damage_closeup`, `whole_car`, `number_plate`, `repair_estimate`, `constat`, `garage_invoice`, `voice_statement`. Runs step 1 and stores the claim. |
| GET | `/claims/{claim_id}` | the stored claim and its step 1 result |
| GET | `/claims/{claim_id}/evidences` | the step 2 evidence records of the claim and the agent runs |
| GET | `/claims/{claim_id}/documents` | what the model read in each document of the claim (empty while it is still reading) |

Files sent from the portal are written to `data/uploads/<claim_id>/<slot>.<ext>` (ignored by git) and
stored in `attachment_files`.

## Admin workspace API (used by /admin in the front end)

The insurer side of the app (spec: `specs/002-admin-workspace`). There is no login: the front end sends the role
chosen on `/admin` in the header `X-VeriClaim-Role` (`claims_handler`, `fraud_analyst` or `admin`). Every role can
read; every action needs `admin` (403 otherwise).

| Method | Path | Role | What it does |
|---|---|---|---|
| GET | `/admin/claims?status=` | any | every claim, newest first: step 1 result, number of records, last run of each agent, latest decision with `waiting_for` (`claims_handler`, `fraud_analyst` or null) and its last review: the queues |
| GET | `/admin/claims/{id}` | any | the form, the step 1 result, the files and the policy (with its contract version) |
| GET | `/admin/claims/{id}/files?path=` | any | the bytes of a file the claim lists, sandboxed (`Content-Security-Policy: sandbox`, `nosniff`) |
| POST | `/admin/claims/{id}/rerun?agent=image\|document\|audio\|side\|decision` | admin | runs the agent again in the background (202), then decides the claim again; `decision` only decides again |
| GET | `/admin/claims/{id}/decision` | any | the latest decision, the EvidenceStore it read, how many times the claim was decided, who has to act next (`waiting_for`) and its reviews (404 before the first decision) |
| POST | `/admin/claims/{id}/reviews` | claims handler, fraud analyst | JSON `decision_id` (of the decision read), `action`, `reason`, and with `override` the new `decision` and, if covered, `eligible_amount_eur`. Signed with `X-VeriClaim-Reviewer` (the person's name). `confirm` and `override` are the claims handler's, `clear_suspicion` and `confirm_suspicion` the fraud analyst's (403 otherwise); 409 when it is not that person's turn, the decision is settled, or the claim was decided again since; 422 when an override pays more than the claimed amount |
| GET | `/admin/claims/{id}/letters` | any | the claim's letters to the customer, newest first: outcome, amount, language, subject, body, the records and clauses it rests on, `draft` or `signed`, who signed it (null: sent by the system), the email's address and whether it left, and whether it still matches the latest decision (`current`). Writes the draft a settled decision is missing |
| POST | `/admin/claims/{id}/letters/{letter_id}/sign` | claims handler | signs the draft with the handler's name and sends it (the email goes out in the background). 404 for an unknown letter or one of an older decision, 409 if it is already signed or the claim was decided or reviewed again since |
| GET | `/admin/policies` | any | every policy, its contract version and number of claims |
| POST | `/admin/policies` | admin | adds a policy (409 if the id exists, 422 for an unknown guarantee or version) |
| GET | `/admin/contracts` | any | the versions of the general conditions |
| GET | `/admin/contracts/{version}` | any | the clauses of one version, word for word |
| POST | `/admin/contracts` | admin | stores a Markdown contract as the next version (400 if no `## Clause <id> - <title>` heading, 409 if the same file is already stored) |
| GET | `/admin/operations` | any | runs, failures, mean time and last errors per agent; claims per status |
| POST | `/admin/reset-demo` | admin | **deletes every table**, reloads the 4 synthetic claims, their policies and contract version 1, then runs the agents (409 while an agent is running) |

The general conditions are stored clause by clause (`contract_versions`, `clauses`). `vericlaim-load` and the API
at start store `data/synthetic-dataset/contracts/auto-policy-synthetic.md` as version 1 if it is not there yet. A
version is never edited: a new text is the next version, and each policy keeps the version it was signed under
(`policies.contract_version`), so a decision always cites the words it was made with.

**Known limit: no authentication.** The role header is a role switch for a local demo; anyone who can reach the
API can send `admin`. Run it on your own computer only, and never with real customer data.

## Files

```text
src/vericlaim/
  config.py     settings (VERICLAIM_ env vars)
  db.py         tables and the claims_json view
  intake.py     step 1: Pydantic schema, file checks, estimate reading, validate_claim()
  store.py      writes results to Postgres, loads the dataset
  load_data.py  the vericlaim-load command
  api.py        FastAPI app
  admin_api.py  the /admin routes of the insurer workspace (role header, reads, actions)
  clauses.py    the general conditions: split a Markdown contract into clauses, store each version
  policy_rag.py the policy search: questions, keyword search over the clauses, ev-contract-* records,
                the optional condition check (policy_rag.yaml holds its settings)
  rag_readers.py   the optional search models: bge-m3 dense search (Ollama), bge-reranker-v2-m3, RRF
  rag_eval.py      the search readers' scores and recall on the stored dev claims (never holdout)
  long_contract.py recall@3 of each reader on a long real contract kept on this computer
  tracing.py       Langfuse traces of every step and the policy search, off until keys and host are set
  evidence.py        the Evidence record (contract) and evidence_id()
  evidence_store.py  what the step 2 agents read from and write to Postgres
  analyse.py         the vericlaim-analyse command
  agents/
    form_agent.py    step 1's facts as records: ev-form-*, ev-missing-*, ev-policy-* (no database)
    image_agent.py   step 2 rules: boxes, clear, SVG text, reused / similar / duplicate, errors (no database)
    detector.py      the damage model behind a small interface (a fake one is used in tests)
    panels.py        the parts model: the panel and side under each damage box
    photo_hash.py    pHash and closest match
    svg_reader.py    the SVG text shortcut
    side_reader.py   Qwen3-VL 8B reads the damaged side from the description (the regex when it fails)
  documents.py  step 2 for documents: NuExtract3 through Ollama, checks, document_extractions, evidences
  doc_testset.py  test documents with known answers (generated, plus the repo's)
  doc_eval.py   the vericlaim-eval-documents command: scores every field
  models.py     the EvidenceStore and the DecisionRecord (the two contracts of the decision)
  fraud.py      the fraud aggregator: cheap rules on the EvidenceStore, a score and its signals
  consistency.py  the consistency auditor: facts that contradict each other across the sources
  arbiter.py    the blind arbiter: the routing table (rules 1 to 7) applied to the EvidenceStore only
  citations.py  the citation validator: every cited record and clause must exist
  orchestrator.py  the fixed steps for one claim; a failing agent becomes an error record
  reviews.py    who settles a decision the arbiter only proposed, and in which order
  letter.py     the decision letter to the customer: written from the decision's records, sent at once for an automatic acceptance, signed by a claims handler otherwise
  __main__.py   python -m vericlaim run | decide | mock | eval
  mock_data.py  the mock dataset (spec 004), generated with fixed seeds
  evaluate.py   runs one set of the mock dataset and scores it (spec 004)
```
