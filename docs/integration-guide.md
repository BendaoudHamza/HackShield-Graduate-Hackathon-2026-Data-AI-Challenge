# Integration guide

The rules every module must follow to plug into the VeriClaim pipeline. Read this before writing an agent (for example the image agent, M6).

## 1. The contract in one sentence

An agent receives typed inputs, **returns an `AgentOutput`**, and never writes to the EvidenceStore itself. The orchestrator merges all outputs, checks them and builds the store.

```python
from vericlaim.schemas import AgentOutput, Evidence, ErrorRecord

async def run_my_agent(...) -> AgentOutput:
    return AgentOutput(agent="agent.my-agent", evidences=[...], errors=[...])
```

- `AgentOutput.agent`: the step name, also used in the trace (`agent.form`, `agent.image`…).
- Evidence ids must be unique within an output. Pydantic rejects duplicates.
- All models are **strict** (`extra="forbid"`): unknown fields are rejected. Put extra data in `Evidence.attributes`.

## 2. Evidences

| Field | Required | Rule |
|---|---|---|
| `evidence_id` | yes | `^ev-[a-z0-9-]+$`, convention `ev-<source>-<subject>[-<n>]` |
| `source_type` | yes | `form`, `image`, `pdf`, `audio` or `contract` (official schema) |
| `claim` | yes | one readable sentence stating the fact; this is the explanation |
| `confidence` | yes | in [0, 1]; how sure the agent is of the fact |
| `source_ref` | recommended | where in the source: `file.ext#detail` |
| `attributes` | recommended | structured values (amounts, dates, classes, raw scores…) |

Id prefixes already in use (do not reuse them):

| Prefix | Owner |
|---|---|
| `ev-form-*` | form and classifier agents (`ev-form-missing-*` = absence evidences) |
| `ev-policy-*` | form agent (policy terms, `source_type="contract"`) |
| `ev-pdf-<estimate\|report\|doc>[-n]-*` | document agent |
| `ev-contract-c-XX` | contract agent (one per clause) |
| `ev-image-*` | **image agent (M6)** |

**Uncertain facts**: use a low `confidence` and `attributes["status"] = "uncertain"`.

**Absent facts**: an absence is a fact. Emit it with confidence 1.0 (for example `ev-form-missing-repair-estimate`), so the arbiter can cite it.

**Raw scores** (YOLO confidence, BM25 score…) go in `attributes`. `confidence` is the calibrated or normalized value.

## 3. Errors

Report problems as `ErrorRecord(state, source, message)` in `AgentOutput.errors`. **Never raise for a business problem, and never fail silently.**

| State | Use when |
|---|---|
| `invalid_input` | the input itself is unusable (bad format, missing file) |
| `low_quality` | the input exists but is too poor (blurry image, empty text, unsupported type) |
| `extraction_failed` | processing failed (corrupted file, model error, ungrounded value) |
| `needs_human_review` | the agent knows a human must decide (unknown policy, nothing retrieved) |

`citation_invalid` is reserved for the citation validator.

Messages are short and secret-free. Use the file name, never an absolute path. Unexpected exceptions are caught by the orchestrator and recorded as a failed step.

## 4. LLM usage

Only call models through `vericlaim.llm.LLMClient`, which provides retries, cost tracking and redaction. Always provide a deterministic fallback:

```python
result = await llm.structured_or_fallback(messages, MyModel, fallback=lambda: rule_based())
```

Ground LLM outputs against the source when possible (see `agents/document.py::ground`).

## 5. Validation layers

1. **Agent output**: Pydantic validates every `Evidence` and `AgentOutput` on creation.
2. **Merge (orchestrator)**: checks id uniqueness across agents and validates the JSON Schema (`assert_conforms`).
3. **Arbiter**: every cited evidence id and clause id must exist in the store (citation validator).

## 6. Image agent (M6) interface

```python
async def run_image_agent(files: Sequence[ClassifiedFile]) -> AgentOutput
```

- **Input**: the classified attachments, from `classify_attachments(claim).files`. Process `kind == "damage_photo"` files.
  - When `raster` is False (for example the kit's SVG drawings), report `low_quality` ("vector illustration, not a photo") and emit no damage evidence.
- **Quality checks**: resolution, blur (Laplacian variance), brightness. A failed check gives `low_quality`.
- **One evidence per detection** above the confidence threshold:
  - `evidence_id`: `ev-image-<file-stem-slug>-<class-slug>-<n>`
  - `source_type`: `image`
  - `source_ref`: `<file>#det-<n>`
  - `claim`: "The photo shows a <class> (YOLOv8-seg, confidence 0.87)."
  - `confidence`: the YOLO confidence
  - `attributes`: `damage_class`, `bbox` [x1, y1, x2, y2] in pixels, `mask_area_ratio`, `model`, `image_quality`
- **No detection on a good photo**: emit `ev-image-<file>-no-damage` with `attributes["damage_class"] = "none"` (a fact, confidence = 1 − threshold). The consistency agent reads exactly this suffix and attribute: if every photo shows no damage while a collision is declared, it reports `no_visible_damage`.
- **Weights missing** (`YOLO_WEIGHTS_PATH`): emit no damage evidence, record `extraction_failed` ("damage model unavailable"), and keep running.

## 7. Files and ownership

| Area | Owner | Others |
|---|---|---|
| `backend/vericlaim/schemas/` | Alae | change via PR only, with tests |
| `llm/`, `tracing/`, `rag/`, `orchestrator/` | Alae | ask first |
| `agents/image.py`, `tests/test_image_agent.py`, `notebooks/`, `models/` | Labib | free |
| `docs/` | everyone | keep the 7-section README format |

Branch workflow: work on a personal branch created from `BRANCH_Bigote's`, open a small PR into it, and never push to `main`.
