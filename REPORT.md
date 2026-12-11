# VeriClaim — Project Report

## Screenshots

![Dashboard home](assets/home.png)

![Demo claim](assets/demo-claim.png)

![Second demo claim](assets/demo-claim2.png)

![Fourth demo claim](assets/demo-claim4.png)

![Claim with a processing error](assets/expected-error-claim.png)

![Submitted user claim](assets/custom-user-claim.png)

## 1. What VeriClaim does

VeriClaim is a local demo that reviews synthetic car insurance claims. It reads
the claim, its policy, and supported attachments. It then gathers evidence,
checks for possible conflicts, finds useful policy clauses, and prepares a
coverage decision. A claim that is unclear or has a high risk can be sent for
human review.

The dashboard lets a user choose a demo claim or submit a new one. It shows the
claim, the evidence, the decision, and any processing error. Users can also
open the saved decision and evidence JSON files. The screen has English and
French labels and a dark mode. Text written by the AI remains in English.

This is a prototype for synthetic data. A fraud score is a warning signal. It
does not prove that someone committed fraud.

## 2. Install and start the demo

### What you need

- Python 3.13 or newer
- [`uv`](https://docs.astral.sh/uv/)
- API keys for Groq and OpenRouter
- A Gemini API key to analyze image attachments

### Install the project

If `uv` is not installed, follow its [installation guide](https://docs.astral.sh/uv/getting-started/installation/).
Then open a terminal in the project folder and install the packages:

```bash
uv sync
```

Create a `.env` file in the project folder. Add your own API keys using these
names:

```dotenv
GROQ_API_KEY=your_groq_key
OPENROUTER_API_KEY=your_openrouter_key
GEMINI_API_KEY=your_gemini_key
```

Keep your real keys private. Do not add them to Git or share them in screenshots.
The image analyzer uses Gemini model `gemini/gemini-3.5-flash-lite` by default.

### Start the dashboard

Run:

```bash
make demo
```

This starts the local server and opens the dashboard in your browser. If the
browser does not open, go to <http://127.0.0.1:8000/>. Press `Ctrl+C` in the
terminal to stop the demo. The API help page is at
<http://127.0.0.1:8000/docs>.

The dashboard shows prepared demo claims. Select a claim and choose **Process
claim**. Each run processes one claim. You can also create a claim with a
policy, incident details, amount, and supported attachments. Its ID and
submission date are created for you.

Uploads may be TXT, MD, CSV, PNG, JPG, WEBP, or SVG files. Up to five files are
allowed, with a 10 MB limit per file and 20 MB total. PDF extraction is not
supported yet. The claim and its uploaded files are kept locally, then sent to
the selected AI services when processing starts.

### Run one claim from the terminal

The pipeline can also run without the dashboard:

```bash
make run CLAIM_ID=CLM-SYN-001
```

The default dataset is `data/synthetic-dataset`. To choose another compatible
dataset or output folder, use:

```bash
uv run python -m src.orchestrator \
  --dataset-path data/synthetic-dataset \
  --output-dir data/output \
  --claim-id CLM-SYN-001
```

The output folder contains `evidence-store.json`, `decision.json`, and, when a
claim has a problem, `errors.json`. The dashboard keeps each dataset's outputs
in its own folder under `data/output/`.

## 3. How a claim is processed

1. **Load the claim.** Python checks the claim and policy data and finds the
   policy named by the claim.
2. **Read the sources.** The text analyzer checks the claim form, policy, and
   supported text attachments. The image analyzer checks image attachments.
   These source jobs can run at the same time.
3. **Build evidence.** Each analyzer returns structured evidence with a source
   type, source reference, claim, confidence, and attributes. The program checks
   the result before accepting it.
4. **Check risk and consistency.** The aggregator reviews the claim and
   collected evidence. It returns a fraud score, signals, and a consistency
   status. These are saved in the EvidenceStore.
5. **Find policy clauses.** The judger uses contract evidence from the
   EvidenceStore to search the local policy index. The search uses BM25, a
   simple word-matching method.
6. **Make the decision.** The judger receives the EvidenceStore and matching
   policy clauses. It does not receive the original attachment files. It
   returns a coverage decision, route, fraud-risk label, citations, confidence,
   and explanation.
7. **Check and save.** Python checks the decision fields and confirms that each
   cited policy clause was found. The EvidenceStore and decision are saved as
   JSON. A failed claim is recorded in `errors.json` so it can be shown to the
   user.

## 4. Models and checks

The project uses three AI services through LiteLLM:

| Work | Service | What it returns |
| --- | --- | --- |
| Claim, policy, and text-file reading | Groq | Evidence from text |
| Risk and consistency check | OpenRouter | Fraud and consistency assessment |
| Final decision | OpenRouter | Coverage and routing decision |
| Image reading | Gemini | Visual evidence |

Text source jobs run at the same time as other text jobs. Image source jobs
also run at the same time as other image jobs. The text jobs finish before the
image jobs start; the aggregator and judger run after all evidence is ready.
LiteLLM gives the project one common way to call these services.

Pydantic models check that inputs and AI responses have the expected fields.
They check evidence IDs, source types, confidence values, risk scores, decision
labels, and the human-review flag. Invalid responses are rejected instead of
being saved as valid results. A decision is also rejected if it cites a policy
clause that was not retrieved.

The Python code controls the order of work and the error handling. AI models
read text and images and suggest evidence, risk, and a decision. Fraud scores
and model confidence have not been measured as calibrated probabilities.

## 5. Expected results and demo checks

The included guide expects these results for the four synthetic claims:

| Claim | Expected result |
| --- | --- |
| `CLM-SYN-001` | Covered, automatic route, low fraud risk |
| `CLM-SYN-002` | Undetermined and sent for human review |
| `CLM-SYN-003` | Contradictions flagged and sent for fraud review |
| `CLM-SYN-004` | Not covered, with the exclusion clause cited |

The project has unit tests for input loading, schemas, evidence validation,
analyzer setup, policy search, prompts, and orchestration helpers. They can be
run with:

```bash
make test
```

The expected-results guide also asks for a changed or missing input as a
degraded case. The `custom-test` dashboard dataset demonstrates a missing
attachment. AI results can vary between runs, so the table describes the
expected behavior rather than a guarantee from every model response.

The decision schema uses the field names `coverage_decision`, `fraud_risk`,
and `required_citations`. At present, citations list retrieved policy clause
IDs. They do not list EvidenceStore evidence IDs. This difference should be
kept in mind when checking the example against the expected-output format.

## 6. Limits and next steps

- **Provider limits:** A claim needs several AI calls. Splitting work between
  Groq, OpenRouter, and Gemini helps, but each service can still limit requests
  or tokens. A long run or many parallel text jobs may fail or need to be tried
  again. The dashboard processes one selected claim at a time.
- **Supported files:** Text extraction supports TXT, JSON, MD, and CSV. Image
  analysis supports common image files and SVG. PDF parsing, OCR for scanned
  files, and audio transcription are not included.
- **Policy search:** BM25 finds clauses by matching words. It may miss a useful
  clause when the claim uses very different wording.
- **Citations:** The code checks that cited clause IDs were retrieved. It does
  not prove that a clause fully supports the model's explanation. Evidence IDs
  are not yet included in the final decision citations.
- **Risk and confidence:** The models produce these values, but the project has
  not measured them against a large labeled dataset. Treat them as guidance
  for review, not certainty.
- **Local demo:** Results are stored as local JSON files. The project does not
  include production storage, provider-aware retry queues, or a complete
  reviewer workflow.

With more time and resources, the next steps are to add safer retries and
provider limits, improve search, support PDF and scanned documents, measure
quality on more claims, and add evidence-ID citations to the decision. A
reviewer screen could then help a person check uncertain cases.

## 7. Data and privacy

The included claims and policies are synthetic. Do not use this prototype to
make real insurance decisions. Keep API keys out of the repository. User
submissions are stored in local folders that are ignored by Git, but their
contents are sent to the configured AI services when the user starts processing.
