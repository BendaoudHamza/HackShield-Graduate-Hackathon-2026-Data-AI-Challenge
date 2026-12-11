# Demo script

The five steps of `SUBMISSION.md` ("Format de demonstration"), run on the Streamlit app. About 4 minutes of a 5 to 8
minute presentation. Everything shown is precomputed (`ui/precompute.py`), so the demo needs no network, no OCR and no
model at presentation time; step 5 also runs the pipeline live from the terminal.

## Before the presentation

```bash
python ui/precompute.py            # only if the code changed since the last commit of results/
streamlit run ui/app.py            # http://localhost:8501
```

If Streamlit says `Port 8501 is not available`, an older instance is still running: stop it (it serves the code it
started with), or add `--server.port 8502`. Open a terminal next to the browser, in the repo, with the virtual
environment active (`.venv\Scripts\activate` on Windows). Zoom the browser to about 125 %. Open the app once before
the talk: the first page load after starting Streamlit takes several seconds; switching claims afterwards is instant.
Fallback if anything fails: the committed outputs in `results/cases/` and `results/demo/` (open the JSON files), and
the backup video.

## Main case: CLM-SYN-003 (kit case, fraud review)

Sidebar: **Kit cases**, claim **CLM-SYN-003 - Quote predates the incident, inflated amount** (the dropdown cuts long
names: pick by the id; the app opens on CLM-SYN-001). The decision banner
and the key figures are at the top of the page; step 4 comes back to them.

### 1. The incoming claim (about 30 s)

Open **Incoming claim · form and 2 attachment(s)** (below the explanation).

- The form: policy POL-SYN-AUTO-003, collision on 2026-11-25, "major damage", claimed **9800 EUR**.
- The attachments: an illustration of side damage, and a repair quote of **1850 EUR dated 2026-11-18**, a week before
  the incident.
- Say: the pipeline gets exactly this, nothing else; every attachment is typed from its content, not its extension.

### 2. The specialists' outputs (about 45 s)

Scroll to **Trace**: one row per stage (intake, form agent, image agent, document agent, contract reasoner, consistency
auditor, fraud aggregator, arbiter, citation validator), with status, duration, and LLM calls 0 / cost 0.00 EUR in
the caption.

Then the **Evidence** column: each specialist writes evidence, with a badge for how it was read. Point at
**SVG annotation - not computer vision** on the image: the kit's photos are SVG drawings, so their findings come from
the embedded text, and the UI says so. Real photos go through the YOLO detector (D-24).

### 3. The EvidenceStore and evidence ids (about 45 s)

Click the citation pill **`ev-quote-date`**. The box shows the statement, source type, method, confidence, the
source reference (`repair-estimate.txt#date`) and the agent that produced it, and **Used by: R3_signal**.

- Say: the arbiter never reads a raw file, only the EvidenceStore; each decision reason points to evidence ids.
- Open **Reasons · rule, statement, citations**: each row shows the rule, its clause ids (C-04 for the three signals,
  C-01 for the consistency check), the statement and its evidence ids.

### 4. Decision, citations and fraud score (about 45 s)

Top banner: **Undetermined · Fraud review**, fraud score 0.87, risk high, no eligible amount.

- **Fraud signals** column, top to bottom: quote predates the incident (0.60), severity overstated (0.20), claimed
  amount 5.3x the quote (0.60); each with weight x strength and its evidence ids. The thresholds are in the caption
  above the score bar.
- **Contract clauses**: C-04 (fraud review) and C-01 are cited, with their BM25 retrieval scores.
- Say: a fraud route is a review signal, never an accusation (C-04 says so; the letter says so). Every citation was
  checked by the validator: an invented id fails the run.

### 5. A degraded case (about 60 s)

Sidebar: **Demo scenarios**, claim **SCN-LOWDPI - Poor scan (45 DPI)**. The page keeps its scroll position when the
claim changes: scroll back to the top for the banner.

- Say: the same claim, with the quote as a 45 DPI scanned PDF (no need to open the incoming claim again).
- Banner: **Undetermined · Human review**, badges `extraction_failed` and `needs_human_review`; the evidence shows the
  **OCR** badge: the OCR read the date (confidence 0.79) but not the amount, so there is no `ev-quote-amount` and no
  eligible amount. C-03 is cited.
- Say: what is expected is that an unreadable field never leads to an automatic payout; the file goes to a person,
  who is told what is missing.

Then run it live in the terminal (about 2.5 s; one line, so it pastes the same in PowerShell and bash):

```bash
vericlaim run --claims results/demo/_inputs/claims/SCN-TRUNCATED/claims.json --policies data/synthetic-dataset/policies.json --out runs/live
```

It prints `SCN-TRUNCATED  undetermined  human_review ... C-03`: a truncated PDF cannot be opened, the document stage
reports `low_quality`, and the claim goes to human review. (`EOF marker not found` is the PDF reader's own warning.)

## If there is time: the evaluation page (about 30 s)

**Evaluation** (top navigation; it opens on split **dev**), split **hidden**: 184 cases generated after the rules
freeze, decision and route accuracy 100%, required citations 95% (labels v1) and 100% (labels v2, D-26). Split
**docpert**: the second table under **Field extraction** shows the OCR reads 200 DPI scans exactly and 45 DPI scans
poorly (1/6 amounts), and every one of those goes to human review. Say what this does **not** show: the splits are
synthetic and built from the same policy as the rules (`eval/PROTOCOL.md` section 3).

## Questions likely after the demo (SUBMISSION.md)

| Question | Where to point |
|---|---|
| Deterministic vs probabilistic | everything is deterministic; only OCR and the detector are learned models, both shown with their badge and confidence |
| How the arbiter is kept from raw files | step 3: it reads only the EvidenceStore; `vericlaim arbitrate` runs it on a store alone |
| How an invented citation is caught | the citation validator (`vericlaim/citations/validator.py`); the count is in the Trace caption |
| Which cases must go to a person | PLAN section 5 R3 to R5: fraud signal, missing or unreadable evidence, degraded stage; 100% of them on every split |
| What was measured, what was not | `eval/PROTOCOL.md` sections 7 and 8, including the limits (synthetic splits, no LLM stage, an OCR misread caught only indirectly) |
