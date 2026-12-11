# VeriClaim — Prototype Report

## 1. Overview

VeriClaim is a prototype for producing traceable triage and coverage decisions
for synthetic automobile claims. It turns a claim record, policy record, and
available attachments into structured evidence, assesses fraud risk and
consistency, retrieves relevant policy clauses, and writes a separate final
decision. Ambiguous or higher-risk cases can be routed for human review.

The design follows the project [brief](BRIEF.md) and
[architecture](ARCHITECTURE.md): deterministic Python code controls the
stages, specialist models extract evidence for their own modalities, and the
final judger works from a validated EvidenceStore plus retrieved contract
clauses. It does not receive the original attachments. Fraud scores are risk
estimates, not proof of fraud.

The prototype currently uses three hosted providers through LiteLLM:

| Task | Provider and configured model | Output |
| --- | --- | --- |
| Policy, form, and text-attachment extraction | Groq, `groq/openai/gpt-oss-20b` | Evidence candidate |
| Fraud/consistency aggregation and final adjudication | OpenRouter, `openrouter/openai/gpt-oss-20b` by default | Risk assessment and claim decision |
| Image analysis | Gemini, `gemini/gemini-3.5-flash-lite` by default | Visual evidence candidates |

Groq handles parallel source-extraction jobs. OpenRouter handles downstream
aggregation and adjudication with separate system prompts. Gemini handles
image attachments. LiteLLM provides a common completion interface across all
three providers.

## 2. Installation and configuration

### Requirements

- Python 3.13 or newer
- `uv`
- A Groq API key for text extraction
- An OpenRouter API key for aggregation and adjudication
- A Gemini API key for image analysis

### Setup

From the repository root:

```bash
uv sync
```

Create a local `.env` file and add the provider keys and optional model
settings. Never commit the file or its keys.

```dotenv
GROQ_API_KEY=your_groq_key
OPENROUTER_API_KEY=your_openrouter_key
GEMINI_API_KEY=your_gemini_key
TEXT_MODEL=groq/openai/gpt-oss-20b
OPENROUTER_MODEL=openrouter/openai/gpt-oss-20b
IMAGE_MODEL=gemini/gemini-3.5-flash-lite
```

`OPENROUTER_MODEL` is optional; the default uses OpenAI's `gpt-oss-20b` through
OpenRouter. The image analyzer falls back to its configured default and warns if
`IMAGE_MODEL` contains an unsupported value. Shell-exported environment
variables take precedence over values loaded from `.env`, so update an exported
`IMAGE_MODEL` as well if it points to a retired or unsupported model.

Run the claim pipeline with:

```bash
uv run python -m src.orchestrator
```

The equivalent Make target is:

```bash
make run
```

By default, the orchestrator reads `data/synthetic-dataset/claims.json`,
`policies.json`, and the attachments referenced by each synthetic claim. Use
`--dataset-path PATH` to select another compatible synthetic dataset
directory. Use `--output-dir PATH` to write the EvidenceStore, decision, and
error files somewhere else; the default is `data/output/`.

Run the automated unit tests with:

```bash
uv run python -m unittest discover -s tests -v
```

The repository contains tests for prompt construction, analyzer
configuration, evidence parsing and validation, policy indexing, schemas,
input loading, and orchestration helpers. A full four-claim run with live
provider calls should be recorded separately from unit-test results.

For an interactive local demo, start the API with `make api` and open
`http://127.0.0.1:8000/docs`. It lists prepared datasets, runs the selected
dataset, and returns its outputs. The endpoint set is documented in
[`api/README.md`](api/README.md).

## 3. End-to-end pipeline

For each synthetic claim, the orchestrator performs these steps:

1. **Load and match inputs.** It validates the claims and policies files as
   JSON arrays, finds the policy whose `policy_id` matches the current claim,
   resolves the claim's attachment paths, and builds a validated `Claim`
   object. Attachment paths are constrained to remain inside the project.
2. **Prepare text jobs.** The matching policy record is sent as contract
   evidence. UTF-8 text-like attachments (`.txt`, `.json`, `.md`, and `.csv`)
   and the synthetic claim record are sent to the text analyzer with their
   source types and references.
3. **Analyze images.** Image attachments are sent to the Gemini image
   analyzer. SVG inputs are rasterized to PNG before encoding. Unsupported
   image formats and provider failures are reported per source.
4. **Run specialist jobs concurrently.** Text jobs and image jobs each use a
   bounded thread pool. If a source extraction fails, the claim is recorded as
   failed and the remaining claim stages are skipped; processing continues with
   the next claim.
5. **Validate and collect evidence.** The orchestrator checks candidate
   fields, source type, evidence ID prefix, source reference, confidence, and
   duplicate IDs within each source response. Valid candidates become
   `Evidence` records.
6. **Assess fraud and consistency.** The text aggregator receives the
   validated claim, collected evidence, and locally retrieved policy
   candidates. It returns a fraud score/signals and a consistency status/issues
   object. The output is parsed and validated before use.
7. **Write the EvidenceStore.** The aggregator creates an `EvidenceStore`
   using Pydantic and upserts it into `data/output/evidence-store.json`. The
   writer stores a JSON array of one store per claim; a legacy single-object
   file is accepted and converted on the next write. An existing record with
   the same `claim_id` is replaced on rerun rather than duplicated.
8. **Retrieve clauses and adjudicate.** The judger reads the EvidenceStore
   file, validates its entries, selects the store matching the current
   `claim_id`, and extracts its `contract` evidence as BM25 queries. It
   searches the local policy index for contract clauses, then receives the
   selected EvidenceStore and retrieved clause chunks—not the raw claim files.
9. **Validate and write the decision.** The response is parsed into a
   `ClaimDecision`. The judger checks that the response's claim ID matches the
   store and that every cited clause ID was retrieved. It upserts the decision
   into `data/output/decision.json`, also a JSON array keyed by `claim_id`.
10. **Record claim errors.** A failed claim is written to
    `data/output/errors.json` with its claim ID, input index, error code, source
    reference when available, and message. The file is reset for each run.
    Invalid claims, extraction failures, and processing errors do not stop the
    rest of the claims loop.
11. **Wait between claims.** The orchestrator pauses for three seconds before
    starting the next claim to reduce provider request bursts.

## 4. Models and validation

Pydantic models define the data exchanged between stages:

- `Claim`, `Incident`, `Policy`, and `ClaimAttachment` validate the input claim
  structure. The synthetic dataset omits some manifest fields, so
  `declared_at` and incident `location` may be `null`; policy coverage accepts
  a string or a list.
- `EvidenceCandidate` validates analyzer output and forbids undeclared fields.
  Text analysis returns one candidate or JSON `null`; image analysis returns a
  JSON array of candidates.
- `Evidence` validates evidence IDs, source types, confidence values, and
  structured attributes before collection.
- `AggregatorAssessment` validates the fraud and consistency result. The
  score must be between zero and one, and consistency status must be
  `consistent`, `ambiguous`, or `inconsistent`.
- `EvidenceStore` validates a claim's evidence and assessments before it is
  serialized.
- `ClaimDecision` restricts coverage, route, and fraud-risk values and
  requires citations, a 0–1 decision confidence, a human-review flag, and a
  concise explanation. The model-generated confidence is not calibrated.

The contract index in `src/indexing.py` uses BM25 lexical retrieval. It indexes
the individual policy records from `policies.json` and the numbered clauses
from the synthetic policy Markdown file, retaining each result's source path
and ID. The judger filters results to contract clauses and refuses citations
that are not among the retrieved clause IDs. This protects against invented
clause references; it does not ensure that the model included every relevant
citation.

## 5. Expected demonstration and evaluation

The [evaluator guide](EVALUATOR_GUIDE.md) asks teams to run all four synthetic
cases and one perturbed case, such as a missing attachment, changed date, or
unreadable file. Expected outcomes from
`data/synthetic-dataset/expected-results.json` and
[`RESULTS_EXPECTATIONS.md`](RESULTS_EXPECTATIONS.md) are:

| Claim | Expected coverage result | Expected route | Fraud risk | Policy citations |
| --- | --- | --- | --- | --- |
| `CLM-SYN-001` | `covered` | `automatic` | `low` | `C-01`, `C-05` |
| `CLM-SYN-002` | `undetermined` | `human_review` | `unknown` | `C-03` |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | `high` | `C-01`, `C-04` |
| `CLM-SYN-004` | `not_covered` | `automatic` | `low` | `C-02` |

The four cases is went good by running seperately each one at time,
one limitation is that running them at loop cause in 'rate-limit' error
by the models, so that can be an future improvement to provide more providers
or a better AI-Plan that can have high rate limit,
Error:
```bash
RateLimitError: GroqException - Rate limit reached for model `openai/gpt-oss-20b` in organization `org_01m9dejc0ceck8825hv0pyng11` service tier `on_demand` on tokens per minute (TPM): Limit 8000, Used 7273, Requested 1144. Please try again in 3.1275s.
```

#### costs and latency
On general its produce a good result with a free-quota llm which have no llm
cost regarding the limits explained above,
the latency is low and acceptable,

For the rubric in [EVALUATION.md](EVALUATION.md), the prototype has an
executable multimodal path, structured evidence, fraud/consistency assessment,
contract retrieval, a separate decision, and an observable citation check. The
main remaining evaluation work is to record the four expected cases and a
perturbation; calculate decision and routing accuracy; check citation validity
and support; and report per-stage latency, failures, and estimated cost. The
submission checklist in [SUBMISSION.md](SUBMISSION.md) also expects a short
5–8 minute demonstration showing the input, specialist evidence, EvidenceStore,
decision, and a degraded case.

## 6. Current limitations

- **Provider rate limits.** Several LLM calls are required per claim. Groq
  handles policy/form/document extraction, OpenRouter handles aggregation
  and adjudication, and Gemini handles image analysis. Text extraction can
  run up to four Groq calls at once, followed by one OpenRouter call for
  aggregation and one for adjudication. This can exceed provider request or
  token limits, especially on multi-claim runs. The fixed three-second
  inter-claim pause is only a basic throttle; there is no provider-aware queue,
  retry with exponential backoff, `Retry-After` handling, or token-budget
  scheduling.
- **Text extraction scope.** The prototype reads supported text-like files as
  UTF-8. It does not include a PDF parser, OCR, or audio transcription. A real
  binary PDF therefore needs a text-extraction stage before it can be
  analyzed.
- **Retrieval scope.** BM25 is keyword based, not embedding-based semantic
  search. Its small synthetic contract makes it suitable for a first demo,
  but paraphrases and broader policy wording may reduce recall.
- **Decision traceability.** The final decision cites clause IDs. The current
  decision schema does not include EvidenceStore `evidence_id` citations, so
  the evaluator's full traceability check from decision claims back to
  individual evidence IDs still needs a stronger output contract and
  validator. The current citation guard verifies that clause IDs were
  retrieved; it does not prove each clause logically supports the decision.
  The EvidenceStore retains the numeric fraud score, while the decision uses a
  categorical risk label. The decision now includes model-generated confidence
  and explanation, but still needs EvidenceStore evidence citations to satisfy
  full evidence traceability. `RESULTS_EXPECTATIONS.md` allows documented
  schema differences but requires confidence and traceable evidence citations.
- **Fraud calibration.** The fraud score is generated by an LLM and has not
  been calibrated against a labeled test set. It must be treated as a
  qualitative risk estimate, not as a probability or proof.
- **Validation coverage.** Pydantic validates individual EvidenceStore
  records. The output file is an array, while the checked-in JSON Schema
  currently describes a single EvidenceStore object. Collection-level JSON
  Schema validation should be aligned before relying on external validators.
- **Operational completeness.** There is no retry/recovery workflow, review
  UI, letter generation, or production persistence. The current prototype
  writes local JSON files and is intended for synthetic data and demonstration.

## 7. Improvements with more time and resources

1. Add provider-aware queues with bounded concurrency, retries, backoff,
   caching, and separate limits per provider/model.
2. Evaluate a second provider or local model for fallback so a single quota
   limit does not stop the full workflow; track cost and latency per stage.
3. Add a real PDF/OCR pipeline and audio transcription, with confidence and
   extraction-quality states.
4. Improve retrieval with hybrid BM25 plus embeddings and tests for citation
   recall. Keep clause IDs and source references as mandatory citations.
5. Extend the decision contract to cite both evidence IDs and clause IDs, and
   validate every cited ID against the EvidenceStore or retrieved clauses.
6. Add deterministic routing rules for high fraud risk, missing evidence, and
   ambiguous coverage, while keeping the model responsible for evidence-based
   explanations rather than control flow.
8. Add a human-review interface and draft-letter stage after the decision,
   with explicit approval before any real-world claim action.

## 8. Data and safety

The included sample and synthetic dataset are intended for demonstration.
Real claimant records, API keys, and other secrets must not be committed.
External datasets such as VehiDE require their license and attribution to be
checked before use. A high fraud score is not an accusation; ambiguous,
insufficient, or high-risk claims should remain eligible for human review.


## Showcase

- The claims:
![claims](./assets/claims.png)

- The policies provided
![policies](./assets/policies.png)

- The first claim went good, but rate limit raised for the rest
![rate-limit](./assets/rate-limit.png)
![rate-limit-error](./assets/rate-limit-error.png)

- Still the evidence for first claim went good.
![evidence-store](./assets/evidence-store.png)

- Decision based on evidence-store file.
![decision-file](./assets/decision-file.png)
