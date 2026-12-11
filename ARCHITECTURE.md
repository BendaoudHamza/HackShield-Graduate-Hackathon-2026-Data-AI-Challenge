# Architecture de reference

```text
Dossier entrant
    |
    v
Validation -> Classification -> Orchestrateur deterministe
                                |        |        |
                                v        v        v
                         Image agent  PDF agent  Form/audio agent
                                \        |        /
                                 v       v       v
                              EvidenceStore
                                  |
                 +----------------+----------------+
                 v                                 v
          Raisonneur contrat                 Agregateur fraude
                 |                                 |
                 +----------------+----------------+
                                  v
                         Auditeur de coherence
                                  |
                         Arbitre aveugle
                                  |
                    Decision ou revue humaine
                                  |
                         Lettre de sortie
```

## Regle d'architecture

Le coordinateur est du code. Il determine les etapes, les retries et les etats d'erreur. Un modele de langage ne doit pas decider dynamiquement quelles etapes de controle sont necessaires.

## Frontiere EvidenceStore

Les specialistes lisent les pieces qui correspondent a leur role et ecrivent des preuves structurees. L'arbitre recoit uniquement le contenu valide de l'EvidenceStore. Le test minimal consiste a executer l'arbitre avec les pieces brutes indisponibles.

## Etats d'erreur minimaux

- `invalid_input` : dossier incomplet ou type de fichier non supporte ;
- `low_quality` : image, audio ou document inutilisable ;
- `extraction_failed` : extraction partielle ou en echec ;
- `citation_invalid` : preuve citee absente de l'EvidenceStore ;
- `needs_human_review` : ambiguite, risque eleve ou confiance insuffisante.

## Technologies possibles

Python, Pydantic, FastAPI, pytest, Next.js et TypeScript sont recommandes mais non obligatoires. LiteLLM, Transformers, Supabase et Langfuse sont des options. Une solution sans cloud est recevable si elle est reproductible.

## Unified claim ingestion

`backend.app.ingestion.pipeline.ingest_claim(raw_claim, base_dir, allowed_root)` accepts one raw claim dictionary and returns an `IngestionResult`. The caller must provide trusted filesystem roots; claim fields never select those roots. Use `load_claim` or `load_claims` when reading dataset JSON files.

The pipeline normalizes the source shape, validates it with the `Claim` DTO, then resolves and technically classifies each declared attachment. The loader reads JSON, the normalizer maps supported input shapes, the resolver enforces filesystem containment, and the classifier checks supported file formats. Prepared attachments preserve the source reference and declared modality alongside their resolved path and `FileClassification`.

`success` means the claim is valid and all attachments (including an empty list) were prepared. `partial` means the claim is valid but at least one attachment failed; successful attachments and individual errors remain available. `failed` means normalization or claim validation failed, so no attachment is processed. These statuses describe ingestion only, not evidence sufficiency, policy eligibility, fraud, or a claim decision. Attachment errors have stable codes and stages; absolute filesystem references are omitted from error source references.

The declared `image` modality is compatible with technical image files, while declared `pdf` is compatible with technical document files. This preserves the dataset convention where a `.txt` repair estimate is declared as `pdf`. Compatibility is technical and does not determine semantic relevance. The future attachment classification agent can use the prepared reference, format, MIME type, category, and resolved path to route the file to the Document or Vision Agent; those agents and their analysis are outside ingestion.

```python
from pathlib import Path

from app.ingestion.loader import load_claim
from app.ingestion.pipeline import ingest_claim

claim_path = Path("data/sample-claim/claim.json")
raw_claim = load_claim(claim_path)
result = ingest_claim(
    raw_claim=raw_claim,
    base_dir=claim_path.parent,
    allowed_root=Path("data").resolve(),  # trusted application configuration
)
```

## Evidence item contract

`backend.app.schemas.evidence.Evidence` represents one factual statement from one source. Extraction agents will create these items with an official source type, preserve a source reference for traceability, and use `attributes` for structured JSON facts. `confidence` describes confidence in extracting or observing that statement; it does not represent honesty, fraud, coverage, or decision correctness. An Evidence item is not the complete EvidenceStore: collection, fraud, and consistency results remain separate contracts and are not modeled here.

## Gemini multimodal client

The reusable `backend.app.clients.gemini.GeminiClient` accepts a prompt, optional decoded text, and prepared JPEG, PNG, or PDF bytes. It uses the caller's Pydantic response model for JSON output and validates the returned JSON before returning. This checks response shape only; extraction agents remain responsible for factual and domain validation. Binary attachments are limited to 20 MiB combined per request.

The client omits JSON Schema's `additionalProperties` keyword from the schema sent to Gemini because the provider rejects it. The full caller-defined Pydantic model still validates the returned JSON, including rejecting extra fields when configured to do so.

## Attachment preparation

`backend.app.processing.attachment_preparation.prepare_attachment` accepts an already resolved and technically classified `PreparedAttachment`. It returns an in-memory `PreparedContent` that preserves the original source reference, source format, and source MIME type while separately identifying the prepared format and MIME type. JPEG, PNG, and PDF remain bounded byte content; TXT remains bounded UTF-8 text; SVG is rasterized to PNG for the classifier and can be reused by a future Vision Agent. No converted files are persisted, and the source technical classification is never rewritten.

CairoSVG 2.9.1 performs rasterization; `libcairo2` is installed in the backend image. The XML is first parsed with `defusedxml` and restricted to SVG root, title/description, rectangle, path, circle, and plain text elements with a small allowlist of presentation attributes. DTDs, entities, scripts, event handlers, resource references, stylesheets, embedded content, foreign namespaces, and unsupported SVG features are rejected before rendering. CairoSVG runs with its unsafe mode disabled. SVG input is capped at 256 KiB, structural depth at 32, elements at 1,000, output dimensions at 1,024 pixels per edge, total output at 1,048,576 pixels, and PNG bytes at 8 MiB.

Rasterization runs in a fresh `multiprocessing` worker created with the `spawn` context on Windows and Linux. The worker receives only sanitized SVG bytes, output dimensions, and a temporary output path; it receives no claim, application settings, or Gemini credentials. It writes the PNG to a temporary file and returns a small status over IPC, avoiding transfer of large image bytes through a pipe. The parent enforces a deadline from before process startup through result collection, terminates a worker that exceeds it, escalates to `kill` if needed, joins it with bounded cleanup waits, and removes the temporary file. The timeout error is `render_timeout`; failures do not produce prepared content or invoke Gemini. Configure `SVG_RENDER_TIMEOUT_SECONDS` (default 10 seconds, allowed range greater than 0 and at most 30 seconds).

This process boundary bounds rendering time and prevents a slow renderer from blocking the parent indefinitely after the worker starts. It is not a filesystem, network, or memory sandbox: the child has the service user's permissions. No hard memory limit or concurrent-render limit is implemented. Cleanup can extend return time by up to two short termination grace periods after the deadline. The `spawn` path is selected for both Windows and Linux. Linux Docker execution was verified; Windows execution could not be run in the current environment because its local Python 3.11.7 installation does not have the backend dependencies, including CairoSVG and its native Cairo runtime.

The allowlist covers the official AXA illustrations, not the full SVG standard. Unsupported legitimate SVG features must be rejected or explicitly added to the allowlist with security tests. Rasterization changes representation only; a vehicle illustration is not evidence of real damage. The demonstration claim and all four synthetic claims remain compatible: six SVG references rasterize to PNG and four TXT references remain text. The three unique official SVGs render at 1024×597. Earlier rebuilt Linux measurements for the six references were 1.057–1.178 seconds each (1.104 seconds average). On the Windows-hosted Docker environment used for Task 11.6, direct measurements were 2.571–3.391 seconds per official SVG. The five-second deadline intermittently expired under the full test suite because it includes spawned-process startup. The configured default is now 10 seconds, still bounded by the 30-second maximum; the worker is still terminated and reaped on timeout.

Configure `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`, and `GEMINI_MAX_RETRIES` in the backend environment. `.env` is ignored by Git; keep the key out of source, frontend, and vision-service configuration. The example model is `gemini-3.8-flash`, which Google currently documents as supporting image, PDF, and structured JSON input/output. Select another compatible model by setting `GEMINI_MODEL`.

```python
from app.clients.gemini import GeminiAttachment, GeminiClient

client = GeminiClient()
try:
    result = client.generate_structured(
        "Describe the supplied image as JSON.",
        ResponseModel,  # caller-defined Pydantic model
        attachments=[GeminiAttachment(image_bytes, "image/jpeg")],
    )
finally:
    client.close()
```

The request timeout is configured in seconds (30 by default, at most 120). The client disables SDK-level retries and makes at most one application retry after a short 0.25 second delay, only for transient failures. Client errors expose stable codes without provider response text or credentials. Live smoke tests are deliberately separate from the default test suite: set an authorized key, send only synthetic content, and call the client once; no live request is made automatically.

## AI attachment classification

The `AttachmentClassificationAgent` consumes one `PreparedAttachment` and asks the
existing `GeminiClient` to classify its actual prepared content. This semantic label is
separate from the ingestion classifier's technical format, MIME type, and category.
Supported labels are:

| Category | Meaning | Intended downstream route |
|---|---|---|
| `VEHICLE_PHOTO` | Vehicle photograph or illustration | Candidate for Vision Agent after a separate compatibility check |
| `REPAIR_ESTIMATE` | Proposed repair work or cost | Document Agent |
| `INVOICE` | Billing document requesting or recording payment | Document Agent |
| `INSURANCE_CONTRACT` | Insurance agreement or coverage terms | Document Agent |
| `ACCIDENT_REPORT` | Accident description or record | Document Agent |
| `OTHER` | Identifiable unrelated content | Relevance review |
| `UNKNOWN` | Ambiguous, unreadable, or insufficient content | Uncertainty review |

The model-reported confidence describes only its classification confidence; it is not
calibrated accuracy, evidence strength, fraud risk, or coverage probability. Successful
`UNKNOWN` and `OTHER` labels remain classifications. File preparation, configuration,
provider, and output-validation failures return explicit failed results with no category
or confidence. The source reference is copied from the trusted prepared attachment and is
never requested from Gemini.

JPEG, PNG, and PDF are sent as bounded bytes. TXT is decoded as UTF-8 (including an
optional BOM) and limited to 1 MiB. Binary content is limited to 20 MiB per attachment.
SVG content passes through the secure preparation profile above and is sent as PNG bytes.
The original SVG remains unchanged, and the technical classifier continues to report its
source format as SVG. Successful rasterization does not establish suitability for a
specialized damage model; that compatibility check remains downstream.

The classification prompt treats attachment content as untrusted, instructs the model to
ignore embedded directions, and limits it to the seven categories and a concise observable
reason. The prompt does not provide tools, paths, or other application configuration. This
does not establish resistance to real adversarial documents; downstream agents must still
validate facts and content. No low-confidence threshold is applied.

Routing remains a future deterministic orchestration responsibility. `VEHICLE_PHOTO` is
only a candidate for Vision, and `REPAIR_ESTIMATE`, `INVOICE`, `INSURANCE_CONTRACT`, and
`ACCIDENT_REPORT` are candidates for Document. A label alone does not establish technical
compatibility or invoke either agent.

For an optional live smoke request, configure an authorized `GEMINI_API_KEY` and supported
`GEMINI_MODEL`, then use one synthetic attachment and a caller-defined Pydantic response
model with `GeminiClient.generate_structured`. Keep live requests outside the default test
suite; do not use real customer data or print credentials. Automated tests use mocked
Gemini responses.

On 2026-12-11, a separately approved three-request smoke test sent the three official
synthetic SVG illustrations through ingestion, isolated rasterization, this agent, and
`GeminiClient` using `gemini-3.5-flash` with retries disabled. All three returned
`VEHICLE_PHOTO` with model-reported confidence `0.95`. Rasterization took 1.049–1.166
seconds, GeminiClient calls 15.583–30.046 seconds, and full classification 16.685–31.095
seconds. This small smoke test does not measure classification accuracy or establish image
authenticity or actual damage. The third observed client-call latency exceeded the nominal
30-second timeout by about 46 ms; the SDK timeout is not a strict end-to-end wall-clock
deadline.

## Hybrid document evidence extraction

`backend.app.agents.document_agent.DocumentAgent.extract(prepared_attachment,
classification)` accepts an already resolved and technically classified attachment plus a
semantic classification. It routes only successful `REPAIR_ESTIMATE` and `INVOICE` labels.
The agent produces a `DocumentExtractionResult` containing typed extracted fields,
field-level source excerpts and optional PDF page numbers, ambiguity and missing-field
lists, processing status, timings, sanitized errors, and shared `Evidence` items. It does
not make policy, fraud, consistency, or claim decisions.

The default `hybrid` strategy reads TXT and digital-PDF text locally first. Conservative
English/French rules extract references, issue dates, explicit totals/currencies and tax
semantics, supplier/vehicle declarations, and repair operations. Competing or unclear
values remain ambiguous; currency is never inferred. The Gemini call is skipped when the
core facts are complete, unambiguous, and source-grounded. Otherwise the agent makes one
logical fallback through the reusable `GeminiClient`; provider retries remain governed by
the shared client's bounded retry setting. Deterministic values win on conflict, and the
conflict is retained as ambiguity. Model output must satisfy the Pydantic DTO, include
source excerpts, and match the document text or be explicitly marked model-reported for
image/scanned sources where local text is unavailable. PDF page references are required
for Gemini facts whenever local extraction identifies page numbers. No model-provided path,
evidence ID, policy interpretation, or confidence is trusted.

Local PDF parsing uses pypdf with strict parsing, a 20-page cap, bounded xref recovery,
and a one-million-character extracted-text cap. Encrypted, malformed, over-limit, and
empty PDFs do not enter Gemini fallback; PDFs with incomplete page text may fall back.
Prepared attachment size limits also apply. There is no hard CPU wall-clock limit or
process isolation around pypdf parsing, so an unusually expensive but size-bounded PDF can
still consume processing time. Scanned PDFs and raster images have no local OCR: in
deterministic-only mode the agent abstains, while hybrid may send the original prepared
PDF/image to Gemini. Source excerpts from images are model-reported rather than locally
verifiable. Evidence confidence values are workflow indicators (1.0 for deterministic
extraction, 0.7 for Gemini facts verified against extracted text, 0.55 for model-reported
image facts); they are not calibrated truth probabilities.

The synthetic evaluation corpus is versioned under
`backend/evaluation/document_agent/v1/`; it has 30 generated documents across the required
TXT, digital PDF, scanned PDF, PNG, ambiguity, invalid, and unrelated groups. Its
annotations are separate from the generated files and split into six development and 24
held-out documents. Rebuild with
`python backend/scripts/build_document_eval_dataset.py`. Run the free, offline held-out
baseline with
`python backend/scripts/evaluate_document_agent.py --strategy deterministic --split heldout`.
The evaluator writes per-document JSON and CSV plus aggregate field precision/recall/F1,
exact-field documents, status and ambiguity matches, latency, unexpected fields, and safe
ambiguity abstentions. Gemini-backed modes require both `--allow-live` and an explicit
`--max-live-requests`; evaluation sets a 30-second request timeout and disables retries,
so each approved cap is an upper bound on generation attempts. The standard test suite uses
mocked provider results.

An initial development evaluation exposed an annotation/scoring defect: four generic total
amounts (`eval-complex-03`, `eval-digital-pdf-02`, `eval-digital-pdf-06`, and
`eval-ambiguous-02`) were annotated both as `amount_semantics="unspecified"` and as
ambiguous. A fifth development document (`eval-complex-01`) had the same annotation
overlap. Generic totals do not state whether tax is included or excluded, so the extractor
now leaves semantics null and marks it ambiguous, and the annotations no longer assert a
value and ambiguity simultaneously. The evaluator rejects overlapping expected,
ambiguous, and expected-missing states. Pre-correction outputs are preserved under
`backend/evaluation/document_agent/v1/results/development-pre-semantics-audit*`.

After correction, the 24-document partition labelled `heldout` was rerun offline as
development data because the split had already been inspected: 69/101 expected field
values matched (precision 1.00, recall 0.683, F1 0.812), 17 documents had exact fields and
operations, and 7/7 explicitly annotated operations matched. No unsupported annotated
scalar fields were emitted. Safe abstention was 67/67 (100%); 21/24 ambiguity expectations
matched, and unambiguous total accuracy was 13/20 (65%). On the same corrected version's
15-document subset, 47/70 expected field values matched (precision 1.00, recall 0.671, F1
0.803), safe abstention was 35/35, ambiguity matches were 12/15, and unambiguous total
accuracy was 9/14 (64.3%), and 13/15 ambiguity expectations matched. The corpus is small; these development results are not a
statistically meaningful benchmark.

The Gemini SDK usage metadata is captured by `DocumentAgent` when provided; missing usage
is left unavailable. The evaluation recorder saves validated Gemini responses for offline
hybrid replay only when a fingerprint of the exact prompt, model, response schema, text,
and attachment bytes matches. Replay latency is not live provider latency. Live Gemini
quality and costs require an explicitly authorized run and are reported separately from
semantic attachment classification.

### Controlled live extraction evaluation (2026-12-11)

Task 11.5 used the preselected 15-document subset in
`backend/evaluation/document_agent/v1/results/task115-benchmark-freeze.json`. The
document/annotation fingerprint was
`db76ae36d4dbaa166372f0e86914dceac61c918ceffec88ab9e203457d03279c`. Although these IDs
come from the manifest's `heldout` partition, development outputs and annotations had
already been inspected; treat this as a development comparison, not an untouched holdout.
All strategies used the same inputs and scoring. Gemini used a temporary
`gemini-3.5-flash` override, 30-second timeout, no retries and no model fallback.

| Strategy | Field precision | Recall | F1 | Unambiguous total | Safe abstention | Unsupported scalar fields | Deterministic-only executions / hybrid gate accepts | Gemini live attempts / logical hybrid fallbacks | Request reduction | Estimated Standard cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Deterministic | 100% | 67.14% | 80.34% | 9/14 (64.29%) | 35/35 (100%) | 0 | 15 executions / N/A | 0 / 0 | 100% vs Gemini-only | N/A |
| Gemini-only | 100% | 87.14% | 93.13% | 13/14 (92.86%) | 35/35 (100%) | 0 | N/A / 0 | 15 / 0 | 0% | $0.18285 estimated |
| Hybrid, offline replay | 100% | 98.57% | 99.28% | 14/14 (100%) | 35/35 (100%) | 0 | N/A / 4 | 0 / 11 | 26.67% | $0.12895 estimated |

Gemini-only returned validated structured content for 14 cases; the fifteenth request,
`eval-ambiguous-04`, returned a quota exhaustion error. All 15 attempts remain in the
scored set, and processing stopped on that quota error. Provider usage for successful
responses totalled 14,631 input, 2,976 output, and 14,902 thinking tokens. At the
2026-12-11 Standard paid-tier assumption of $1.50 per million input tokens and $9 per
million output tokens including thinking, equivalent cost is estimated at $0.18285; the
provider's actual billing is unavailable. Hybrid replay had 11 logical fallbacks and four
deterministic accepts, reusing only responses whose model, prompt, schema, text and
attachment fingerprints matched. Its recorded usage totals 12,714 input, 2,061 output, and
10,148 thinking tokens, for $0.12895 estimated equivalent cost. This corresponds to a
29.48% estimated extraction-cost reduction on this sample, but only a 26.67% request
reduction.

The live-hybrid verification subset was fixed before examining results: `eval-simple-04`,
`eval-digital-pdf-04`, `eval-complex-03`, `eval-scanned-pdf-01`, and `eval-image-01`. The
offline replay routed the first two to deterministic extraction and the remaining three
to Gemini. No live-hybrid calls were made because Gemini-only received an explicit quota
exhaustion response. Live hybrid latency and the two deterministic zero-call claims were
therefore not verified in an actual hybrid run; replay timings must not be interpreted as
live end-to-end provider latency.

The four pre-correction unsafe abstentions were generic `amount_semantics` assertions on
`eval-complex-03`, `eval-digital-pdf-02`, `eval-digital-pdf-06`, and `eval-ambiguous-02`.
Those generic totals did not identify tax semantics. The deterministic parser emitted
`unspecified` and evidence described the document as explicitly labeling that value, so it
could have become unsupported business evidence. The same overlap also existed in
development annotation `eval-complex-01`. The defect involved deterministic extraction
and contradictory ground truth: those fields were both expected as `unspecified` and
marked ambiguous. Precision counts asserted expected values over predicted fields, while
safe abstention counts nulls over ambiguous-or-missing fields; these use different
denominators, but the annotation overlap also made the original 100% precision versus
93.75% abstention comparison internally inconsistent. The corrected extractor leaves
generic amount semantics null, and the corrected annotations no longer assert a value for
ambiguous semantics.

**Acceptance targets:** precision PASS for all strategies; recall PASS only for hybrid;
unambiguous total accuracy PASS only for hybrid; safe abstention PASS for all; zero
unsupported critical fields PASS in this sample; hybrid F1 versus Gemini-only PASS (hybrid
is 6.15 percentage points higher); at least 50% fewer requests FAIL (26.67%); latency
reduction NOT EVALUATED. Live hybrid verification was blocked by quota. These small
synthetic results do not establish production accuracy. Gemini's operation extraction had
2/6 matches (precision and recall 33.3%) in Gemini-only, while the hybrid result matched
6/6; operation quality needs broader review. Actual cost and model quota behavior remain
provider-account dependent.

After the Gemini-only run, offline replay exposed that the evaluator incorrectly applied
the live request-cap check to replay mode. The cap condition was narrowed to live mode;
this does not affect extraction, prompt, gate, annotations, inputs or scoring. The change
and its reason are recorded separately in the Task 11.5 result artifacts.

### Task 11.6 stabilization and fair re-score

The original live Gemini response set was rescored in two cohorts with identical strategy
inputs: all 15 cases (including the quota failure), and the 14 cases with validated
structured responses. Deterministic-only execution, hybrid quality-gate acceptance, actual
API attempts, cached replay calls, scalar fields, operations, safe abstention, and explicit
ambiguity detection now use separate metric labels. The complete side-by-side tables and
per-document outputs are in
[`backend/evaluation/document_agent/v1/README.md`](backend/evaluation/document_agent/v1/README.md)
and the `task116-*.json` / `.csv` artifacts. Task 11.5 result files were preserved.

Replay checks each document's input and annotation hashes, then verifies the request
fingerprint for model, formatted prompt, Pydantic schema, extracted text, attachment MIME
type and bytes. The frozen Gemini client is unchanged; generation uses JSON MIME type and
the adapted `DocumentFields` schema, with a 30-second timeout and no retries. All 14
structured outputs replayed exactly; the quota failure also had a matching request
fingerprint and remained in the all-15 cohort. No live Gemini requests were made in Task
11.6. Hybrid remains an offline replay result, not a live latency or deployment benchmark.

The SVG worker code and rendering dependencies match the committed baseline. On the
Windows-hosted Docker environment, direct official-SVG preparation measured 2.571–3.391
seconds per file. A diagnostic worker measured only 59–75 ms in CairoSVG rendering and
write time, with approximately 1.73–2.53 seconds in spawned-process startup/import, IPC,
and reap. The prior five-second timeout includes that overhead and intermittently expired
in the full suite. The configured default is now 10 seconds with the existing strict
30-second maximum. Sanitization, worker termination, bounded cleanup, and lifecycle tests
remain intact. On Task 11.6's 4-CPU / approximately 9.7-GiB Docker environment, all
focused SVG and attachment-classification regressions passed at the new default, as did
the complete backend suite.

Offline integration tests exercised the demonstration estimate and synthetic claims with
repair-estimate text. The demonstration document still yields evidence for `1850 EUR`; its
document evidence references the original attachment. `CLM-SYN-003` Form Agent evidence
retains the claimant-declared `9800 EUR`, independently of the document's `1850 EUR` amount.
A missing attachment returns no document facts or evidence. These agents do not reconcile
the values or make coverage/fraud decisions.

## Deterministic form evidence extraction

`extract_form_evidence(claim: Claim) -> list[Evidence]` accepts an already validated,
normalized Claim DTO. It emits `form` evidence for the declared incident date, nonblank
incident type, description and location, estimated amount, policy identifier, and present
declaration metadata (`declared_at`, `reported_by`). The demo DTO's nonblank policy
`coverage` and numeric `deductible_eur` are also preserved as form declarations; they are
not contract evidence or a coverage decision. Missing optional values produce no evidence.
Claim IDs, the default `domain`, and attachment paths are not extracted.

Evidence IDs use the stable `ev-form-<field>` convention. Source references use
`claim:<claim_id>#/<canonical Claim DTO path>`; these identify normalized fields and do
not claim to be pointers into the original JSON, whose demo and synthetic shapes differ.
Ordering follows the declared incident fields, amount, policy ID, metadata, then embedded
policy declarations. Confidence is `1.0` for deterministic extraction fidelity from a
validated DTO only; it says nothing about truth, damage accuracy, coverage, or fraud.
Statements consistently describe what the claimant or form declares. The extractor does
not inspect attachments, access files or networks, invoke Gemini, or make business
decisions. Its returned `Evidence` instances are validated by the existing Pydantic DTO.
Verification on 2026-12-11 ingested the demonstration claim and all four synthetic claims
successfully and produced 8, 6, 6, 6, and 6 evidence items respectively. Extraction-only
latencies measured 0.323, 0.190, 0.101, 0.259, and 0.101 ms. The full backend suite passed
426 tests (one pre-existing Starlette deprecation warning) against a 416-test baseline.

## V6 CPU vision inference

`vision-service` loads the verified V6 checkpoint once during application startup. The
checkpoint is selected from the supplied V6 evidence package, is 19,166,170 bytes, and has
SHA-256 `42561b892842367a40c9d3644b5153694070c800287a6ae2ab815e8623bb6af1`. Its Ultralytics
8.4.233 `DetectionModel` is YOLO11s detection with the seven ordered labels
`paint_scratch`, `dent`, `tear`, `missing_part`, `broken_light`, `puncture`, and
`broken_glass`; startup rejects a checksum, task, or label-map mismatch. The model file is
locally placed at `vision-service/models/best.pt`, ignored by Git and excluded from the
image build context. Compose mounts it read-only. The service never downloads weights.

The Vision Service uses Python 3.11, CPU-only PyTorch 2.11.0 and torchvision 0.26.0, and
Ultralytics 8.4.233. Its explicit runtime profile is CPU, image size 640, confidence
threshold 0.20, NMS IoU 0.50, at most 100 detections, a 12 MiB upload, at most 16 million
image pixels, one simultaneous inference, and four PyTorch CPU threads. JPEG and PNG are
the accepted wire formats. The endpoint verifies the decoded format and dimensions before
inference. `/health` is a liveness check; `/ready` reports model readiness and load time;
`POST /api/v1/predict` returns validated detections. A valid image with no detections is a
successful empty result. Inference errors are returned with stable codes and sanitized
messages.

`VisionAgent.analyze` accepts an already resolved and technically classified
`PreparedAttachment`. A supplied semantic classification must be successful, refer to the
same source, and select `VEHICLE_PHOTO`; omitting classification is an explicit caller
selection. It uses the existing attachment preparation function, including its SVG
sanitization and isolated rasterizer, and sends only prepared JPEG/PNG bytes to the local
Vision Service. The original source reference is kept on each image `Evidence` item. Stable
IDs derive from the source reference and deterministic detection order. Bounding boxes are
`xyxy` pixel coordinates in the prepared image frame; for SVG they refer to the rasterized
PNG, not SVG coordinates. Evidence says the model detected a *possible* damage class. The
stored confidence is the detector score, not a calibrated damage probability or a measure
of authenticity, severity, coverage, fraud, or decision correctness. Empty detections
produce successful processing with no evidence.

The supplied package's selected Stage A checkpoint was trained and validated at image size
640, confidence threshold 0.20, with Ultralytics 8.4.233 and PyTorch 2.11.0. Its held-out
test metrics are mAP 26.32%, mAP50 44.01%, average recall 49.55%, and at confidence 0.20,
precision 48.62%, recall 36.72%, and F1 41.84%. The package reports a 30-image CPU sample
mean of 148.7 ms and p95 of 161.2 ms, with sampled RSS about 851 MiB. These are supplied
training-package measurements, not service-level results. The exported training arguments
do not record an explicit NMS IoU value. In Ultralytics 8.4.233, `DEFAULT_CFG.iou` is
`None`, while the prediction NMS function uses `PREDICT_IOU=0.50`; the service sets 0.50
explicitly to follow that runtime default. An exact match to the held-out metric evaluation
cannot be confirmed because the export does not preserve its effective NMS IoU. Runtime
measurements and the smoke test on the official synthetic illustrations are recorded after
the Task 12 container validation.

The checkpoint metadata identifies Ultralytics AGPL-3.0. The repository's VehiDE guide
lists the dataset as Apache-2.0, but the V6 export does not contain complete source-data
provenance or a license notice. Verify redistribution and deployment rights for the exact
weights and training data before distributing the checkpoint or a model-containing image.
This repository does not include or redistribute the checkpoint. The synthetic SVGs are
illustrations, so their smoke-test detections cannot be interpreted as real damage
performance. No real vehicle photographs are available in the repository for an
end-to-end photo test.

## Raisonnement contractuel

`POST /claims/contract-reasoning` traite la partie contractuelle d’un dossier auto. Le corps
contient `claim_id`, `domain` et `evidences` au format EvidenceStore. Le même service est
appelable avec `ContractReasoner.from_dataset(...).reason(...)`. Les preuves sont attendues
après extraction, avant le calcul de `fraud` et `consistency`.

| Source | Attributs utilisés |
| --- | --- |
| `form` | `policy_id`, `incident_type`, `incident_date`, `incident_description`, `damage_side`, `collision_reported` |
| `pdf` | `amount_eur` du devis et `estimate_date` |
| `image` | `damage_side` observé si un dommage a été identifié |

Les dates sont au format ISO. Les montants sont numériques en euros. Les zones acceptées
sont `front`, `rear`, `left`, `right` et `lateral`. Une zone latérale déclarée est compatible
avec un dommage observé à gauche ou à droite. Le type `mechanical_failure` avec
`collision_reported: false` permet d’appliquer l’exclusion synthétique. Les montants
déclarés dans le formulaire et les montants extraits du devis conservent leur provenance.
Si la date et le montant du devis sont extraits dans des observations séparées, leur
`source_ref` doit désigner le même fichier avant l’ancre `#`.

Le contrat Markdown est découpé par clause. La recherche combine le classement lexical
BM25 et la similarité cosinus de vecteurs de concepts bilingues du domaine automobile.
Un reclassement tient compte des titres de clauses. Ces vecteurs locaux s’appuient sur
un vocabulaire limité au corpus synthétique. Le calcul contractuel fonctionne sans clé API.

Les règles métier du prototype associent chaque condition de couverture à un
identifiant de clause synthétique. Le Markdown fournit le texte indexé et cité.
Le raisonneur vérifie que la recherche a retrouvé la clause attendue et que les
identifiants des preuves utilisées existent dans le dossier. Une citation requise
introuvable entraîne une abstention avec le motif `citation_invalid`. Le code
évalue les dates, la garantie, la cohérence du dommage et la franchise à partir
de la police et des attributs extraits.

Le résultat contractuel fournit une couverture proposée, le motif, les citations et le
montant éligible lorsqu’il est calculable. Le montant est sérialisé en chaîne décimale
pour conserver la précision. La police synthétique et le contrat sont chargés depuis
`DATA_DIR/synthetic-dataset`. Le score de fraude, l’audit et la décision finale sont
produits par les étapes suivantes du workflow.

### Explication avec Groq

Renseigner `GROQ_API_KEY` dans le fichier `.env` à la racine et lancer ou relancer
le backend. Avec Docker Compose, utiliser `docker compose up -d --build backend`.
Le modèle configuré par défaut est `openai/gpt-oss-20b`.

Pour un résultat accompagné de citations, le backend transmet à Groq la conclusion
calculée, les clauses citées et les observations synthétiques associées. Groq rédige
une explication et restitue ses références en JSON structuré. Le backend accepte
cette explication si ses références correspondent à celles du résultat local.
Le statut de couverture et le montant restent calculés en Python. La réponse expose
`explanation_source`, qui vaut `groq` si la génération a été acceptée et `local`
si la clé est vide, si le service échoue ou si la validation rejette la génération.

## Agrégateur de fraude

`POST /claims/fraud-analysis` reçoit les mêmes observations structurées que le
raisonneur contractuel. Il compare les dates `incident_date` et `estimate_date`,
puis `estimated_amount_eur` (formulaire) et `amount_eur` (devis). Les signaux
incluent les identifiants des preuves comparées. Les deux règles s’appliquent
au scénario collision du jeu synthétique.

Le score du prototype ajoute 0,45 lorsque le devis précède le sinistre et 0,35
lorsque l’écart dépasse 30 % du plus grand des deux montants. Le seuil de revue
est fixé à 0,70 pour ces cas de démonstration. Une comparaison non évaluable
est listée dans `unavailable_checks`. Si les signaux disponibles ne suffisent
pas à atteindre le seuil et qu’une comparaison manque, le risque est `unknown`
et le score est `null`. Un signal ou un score élevé oriente le dossier vers
un examen, où les explications possibles sont vérifiées.

Avec Groq, l’agrégateur compare aussi le récit du formulaire et la zone observée
sur l’image lorsque les deux sont disponibles. Il conserve le signal faible
si la réponse cite les deux identifiants fournis. Ce signal est affiché à côté
du score. Le CSV d’entraînement ne fournit ni récits ni devis pour apprendre
à intégrer ces signaux au modèle.

Le script `scripts/train_fraud_model.py` entraîne une référence tabulaire distincte
sur `data/raw/fraud/fraud_oracle.csv`. Il utilise un découpage stratifié
entraînement/validation/test de 70/15/15. Dans la partie entraînement, une
validation croisée à trois plis compare le modèle initial à des variantes
de faible profondeur avec davantage de contexte sur la police, le véhicule
et l’accident. Les identifiants, les attributs démographiques et le champ
`Fault` sont exclus, ce dernier pouvant refléter une information établie
après la déclaration initiale. La précision moyenne (average precision) sert
à comparer les variantes, car les fraudes sont minoritaires. La sélection
retient la première variante dans l’ordre de complexité dont le score moyen
est à moins d’une erreur standard du meilleur score. Le seuil est
choisi en maximisant le F1 sur la partie validation. Le rapport compare ensuite
le modèle retenu et le modèle initial sur la même partie test. Il indique aussi
l’écart des scores de validation croisée entre apprentissage et validation.
Pour reproduire l’entraînement depuis la racine du dépôt :

```powershell
py -m pip install -r backend/requirements-fraud.txt
py scripts/train_fraud_model.py
```

Le modèle et son rapport sont écrits localement dans `results/fraud/`. L’API
utilise le score à règles tant que le pipeline de dossiers ne fournit pas les
variables tabulaires nécessaires au modèle entraîné.

## Audit de cohérence

`POST /claims/consistency-audit` reçoit trois objets liés au même `claim_id` :
`evidence_store` (dossier et observations en amont de l’audit),
`contract_reasoning` (sortie du raisonneur) et `fraud_analysis` (sortie de
l’agrégateur). La réponse contient `consistency.status` et `consistency.issues`,
compatibles avec le schéma EvidenceStore. `issue_details` fournit les codes et
les identifiants de preuve, et `requires_review` indique qu’un problème exige
un examen avant l’arbitrage.

Le code contrôle les références en amont et vérifie qu’un montant éligible est
étayé par le devis cité. Il reprend les contradictions traçables de l’agrégateur
et distingue une preuve indisponible d’une contradiction.

Quand Groq est configuré, il recoupe le récit du formulaire et les observations
des autres modalités, avec les résultats contractuels et de fraude en contexte.
Une vue sans dommage visible ne suffit pas à contredire un choc léger. Pour
contester une exclusion de panne mécanique, la preuve comparée doit rapporter
explicitement une collision. Un devis de carrosserie seul ne suffit pas.
Il renvoie des constats structurés et deux extraits textuels par constat. Le code
vérifie les identifiants, la provenance et la correspondance exacte des extraits
avec les preuves avant d’accepter la réponse. Les constats retenus conservent ces
extraits pour permettre la vérification. Le champ `llm_status` indique si
l’appel à Groq était désactivé, a été ignoré, a échoué ou si la réponse a été
rejetée ou acceptée. Les contrôles déterministes restent disponibles dans
tous les cas.

## Arbitre aveugle

`POST /claims/arbitration` accepte un seul EvidenceStore enrichi. En plus de
`claim_id`, `domain` et `evidences`, le dossier d’arbitrage porte
`contract_reasoning`, `fraud` (score, signaux et leurs références) et
`consistency` (statut, constats et indicateur de revue). En Python,
`ArbitrationEvidenceStore.from_steps(evidence, contract, fraud, audit)` assemble
les résultats des étapes et vérifie l’identifiant du dossier. Un risque
inconnu se représente par un score de fraude nul au sens JSON (`null`).

L’arbitre travaille à partir de ce seul objet. Il ne charge ni pièces, ni police,
ni contrat depuis le disque. Le LLM reçoit les observations citées, les extraits
contractuels déjà sélectionnés et les constats de l’audit, sans chemins des
pièces. Il propose une décision, une route, une justification et des citations
dans une sortie structurée.

Le backend vérifie que les références aux preuves existent et que les clauses
citées font partie des résultats contractuels valides. Le LLM doit respecter
le routage calculé et citer exactement les références autorisées. Une citation
ou un routage invalide déclenche une seconde tentative. Si aucune réponse n’est
acceptée après deux tentatives, la route est `human_review`. Sans clé LLM,
la proposition déterministe permet d’exécuter également la démonstration locale.
Une citation invalide reçue d’un agent en amont déclenche une revue humaine
directe. Les contraintes d’éligibilité et de routage sont évaluées en Python.

La réponse expose notamment `decision`, `route`, `fraud_score`,
`fraud_signals`, `eligible_amount_eur`, `citations`, `confidence` et
`needs_human_review`. Pour une route automatique, `confidence` est la plus
faible confiance des preuves citées. La valeur zéro accompagne une
abstention. Le seuil de confiance des preuves pour une route automatique
est fixé à 0,65 dans le prototype. `llm_status` indique le résultat de l’appel
au modèle.

## Rédacteur de sortie

`POST /claims/output-letter` reçoit la décision structurée renvoyée
par `POST /claims/arbitration`. Le service reçoit la référence du dossier, la
couverture proposée, la route, le montant éligible et les citations via cette
décision. Il ne consulte ni l’EvidenceStore ni les pièces.

La réponse est un projet de lettre en français avec un objet et un corps
(`status: draft`). Le backend compose le paragraphe qui décrit la proposition
de couverture, le montant éligible et les références contractuelles. Les routes
`human_review` et `fraud_review` produisent toutes deux un avis d’examen
complémentaire, sans indication du score ou des signaux internes de fraude.
Une décision incompatible avec sa route ou son montant est rejetée.

Lorsque le LLM est configuré, le service lui transmet uniquement le type de
lettre et lui demande une ouverture et une clôture. Le backend conserve le
paragraphe de décision. Si le texte produit contient, entre autres, un chiffre,
un montant ou une mention de paiement, le service redemande une formulation
une fois. Si la génération échoue ou reste invalide, il utilise des formules
locales. Le champ `llm_status` indique le résultat de la génération.
Le projet est retourné à l’appelant pour vérification avant tout envoi.
