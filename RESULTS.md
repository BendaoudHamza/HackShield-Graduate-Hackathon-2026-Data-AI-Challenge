# VeriClaim results (MAKERS_TEAM)

What our models and our decision rules achieve, in numbers. Every figure below comes from a file in this repository
or from a command anyone can run again; the source is given with each table. The metrics follow the list of
[RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md). Every model runs locally on a laptop, so the cost per claim is
0 EUR.

## At a glance

| What | Result | Source |
|---|---|---|
| The kit's four cases | 4 / 4 as expected | `python -m vericlaim run` |
| Dev set: decision, route, fraud risk, clauses and amount all right | 81 / 82 (98.8 %) | [results/eval-dev.json](results/eval-dev.json) |
| Wrong automatic payments | 0 | same |
| Fraud flags: precision / recall / F1 | 1.0 / 1.0 / 1.0 | same |
| Cited records that exist | 100 %, no decision with an invalid citation | same |
| Fields read right from 19 test documents | 242 / 242 | [data/test-documents/generated/report.json](data/test-documents/generated/report.json) |
| Side of a damaged part (left or right), outside our data | 94 % (409 / 437) | [backend/README.md](backend/README.md) |
| Speech to text on six spoken statements | 4.5 % word error rate | [data/manual-tests/voice-letter](data/manual-tests/voice-letter/README.md) |
| Time per claim, mean / p95 | 16.1 s / 33.5 s | [results/eval-dev.json](results/eval-dev.json) |
| End-to-end checks through the portal and the workspace | 292 / 292, 134 / 134, 36 / 36, 24 / 24 | the runs listed below |

## 1. The kit's four cases

`cd backend && uv run python -m vericlaim run`, with the real models, compares each decision with
`data/synthetic-dataset/expected-results.json`:

| Claim | Rule | Decision | Route | Fraud risk | Score | Eligible | Clauses |
|---|---|---|---|---|---|---|---|
| CLM-SYN-001 | 7 | covered | automatic | low | 0.00 | 1,550 EUR (1,850 − 300 deductible) | C-01, C-05 |
| CLM-SYN-002 | 4 | undetermined: the estimate is missing | human review | unknown | 0.00 | – | C-03 |
| CLM-SYN-003 | 5 | undetermined: three signals, nobody accused | fraud review | high | 0.88 | – | C-01, C-04 |
| CLM-SYN-004 | 3 | not covered: mechanical failure is excluded | automatic | low | 0.00 | – | C-02 |

All four match. Each output has the fields the kit asks for (claim id, decision, route, fraud score and risk,
signals, eligible amount, citations, confidence, review flag, explanation), and every record it cites exists in the
claim's EvidenceStore. CLM-SYN-003's score is 1 − (1 − 0.6)(1 − 0.5)(1 − 0.4) = 0.88: the estimate is dated before
the incident, the claimed amount is more than twice the estimate, and two files were already sent with CLM-SYN-001.

## 2. Decisions on the dev set

`data/mock-dataset` holds two sets of 82 claims generated with fixed seeds (`python -m vericlaim mock`). Each claim
changes one fact of a clean claim, or tests the edge of a rule, a document format, a prompt injection, a real photo,
a contradiction or a story told in other words. The labels are written by hand from the plan; the generator imports
nothing from the decision code. Run: `python -m vericlaim eval data/mock-dataset/dev`, on 11 Dec 2026, with
NuExtract3, the damage and parts models and Qwen3-VL 8B. The holdout set is kept for one final run.

**Accuracy** (decision, route, fraud risk, clauses and amount must all be right): **81 / 82**.

| Group | Right |
|---|---|
| Perturbations of a clean claim | 22 / 22 |
| Edges of the rules | 31 / 31 |
| Document formats | 8 / 8 |
| Prompt injections | 4 / 4 |
| Real photos | 9 / 10 |
| Contradictions | 3 / 3 |
| Stories told in other words | 4 / 4 |

Per field: decision, route, fraud risk, citations and amount are each right on 98.8 % of the claims. The one miss,
CLM-MOCK-D069, is a real photo of a mild hood dent the damage model does not see: the claim goes to a person instead
of being paid. It is never paid wrongly.

**Routing**:

| Route | Precision | Recall | Decided / labelled |
|---|---|---|---|
| Settled automatically | 1.00 | 0.98 | 42 / 43 |
| Claims handler | 0.96 | 1.00 | 24 / 23 |
| Fraud analyst first | 1.00 | 1.00 | 16 / 16 |

49 % of the claims go to a person. No claim was paid automatically when it should not have been.

## 3. Fraud score

Five signals with fixed weights; the score is 1 − ∏(1 − weight) over the signals found, and a person looks from 0.5.

| Signal | Weight |
|---|---|
| The estimate is dated before the incident | 0.6 |
| The claimed amount is more than twice the estimate | 0.5 |
| A file was already sent with an earlier claim | 0.4 |
| The story and the documents put the damage on different sides | 0.3 |
| The policy started less than 30 days before | 0.2 |

On the dev set: 18 true positives, 0 false positives, 0 false negatives, 64 true negatives, so precision, recall and
F1 are 1.0. How the 82 scores spread:

| Score | 0.0–0.1 | 0.2–0.3 | 0.3–0.4 | 0.4–0.5 | 0.5–0.6 | 0.6–0.7 | 0.7–0.8 |
|---|---|---|---|---|---|---|---|
| Claims | 65 | 3 | 4 | 1 | 2 | 6 | 1 |

A missing document is never a signal: such a claim's fraud risk is "unknown", not low, and a person decides.

## 4. Citations and outputs

| Measure | Dev set |
|---|---|
| Cited ids that exist in the EvidenceStore | 100 % |
| Decisions with an invalid citation | 0 |
| Cited clauses backed by a record of the claim | 98.5 % |
| Schema errors | 0 |
| Outputs generated again | 0 |

## 5. Each model on its own

### Documents: NuExtract3 (q4_k_m, through Ollama) checked by a rules reader

19 test documents with known answers ([data/test-documents/generated](data/test-documents/generated/)): clean PDFs,
scans (one at 80 dpi), a phone photo, a two-page estimate, plain text and Markdown, two real-layout expert reports,
and three prompt-injection attacks. 242 of 242 fields are right, with none wrong, missed or invented, and no
document failed; 7.7 s per document on average.

| Field | Right | Field | Right |
|---|---|---|---|
| Document type | 19 / 19 | Total with tax | 19 / 19 |
| Document date | 18 / 18 | Total without tax | 17 / 17 |
| Incident date | 14 / 14 | VAT | 17 / 17 |
| Reference | 18 / 18 | Currency | 18 / 18 |
| Issuer | 14 / 14 | Line items | 17 / 17 |
| Vehicle | 16 / 16 | Damage zone | 18 / 18 |
| Plate | 17 / 17 | Damaged parts | 16 / 16 |
| Place (accident report) | 3 / 3 | Plates (accident report) | 1 / 1 |

Text hidden on a page (white or invisible) is left out of the reading and named, and the claim goes to a person.
Run it again: `uv run vericlaim-eval-documents`.

### Photos: the damage model and the parts model

- **Damage model** (`car-damage-yolo11m-ft`, six kinds of damage). On the dev set's real photos it found the damage
  on 6 of 7 damaged cars and none on the 3 undamaged ones.
- **Damaged parts** on 26 real photos (19 damaged cars, 7 undamaged), against a list of damaged parts written by eye
  ([data/car-damage-photos/damaged-parts.json](data/car-damage-photos/damaged-parts.json), a draft still to be
  checked), from [results/eval-photos.json](results/eval-photos.json):

  | Boxes counted | Damaged parts found | Wrong parts | Wrong parts on undamaged cars |
  |---|---|---|---|
  | Confirmed only (score ≥ 0.5) | 18 / 32 (56 %) | 6 | 0 |
  | Possible too (score ≥ 0.25) | 23 / 32 (72 %) | 11 | 2 |

- **Side of the damaged part** (`car-parts-segmentation-m`), measured on the Ultralytics Carparts-seg test photos, a
  different source from its training photos: the right side for 409 of 437 labelled parts (94 %): doors 125 / 127,
  headlights 118 / 121, mirrors 125 / 138, tail-lights 41 / 51.

A damage the model misses sends the claim to a person. It never pays without a damage seen on a photo.

### The damaged side from the customer's words: Qwen3-VL 8B

The side reader turns a description ("I reversed into a post with the back left corner") into a damaged side. With
it, the dev set went from 77 / 78 ([results/eval-dev-before-side-reader.json](results/eval-dev-before-side-reader.json))
to 81 / 82, the four new claims that tell the side in other words all right, and still no wrong payment. When its
reading and the description's own words disagree, a person reads the claim. 1.3 s per claim on average.

### Contract clauses: the clause search (spec 005)

On the 78 stored dev claims, each reader (keywords, bge-m3 dense search, hybrid, reranker) found all 208 right
clauses and kept none of the 802 wrong ones; keywords take 0.4 ms per claim, so they are the default. On a real
104-page contract (AXA "Mon Auto", kept out of git), the right section among the first three (recall@3):

| Reader | French questions | English questions |
|---|---|---|
| Keywords | 3 / 5 | 0 / 5 |
| bge-m3 dense | 5 / 5 | 4 / 5 |
| Hybrid | 5 / 5 | 1 / 5 |
| Hybrid, then reranker | 4 / 5 | 3 / 5 |

Details in [specs/005-policy-rag/verify.md](specs/005-policy-rag/verify.md).

### Voice statements: Qwen3-ASR 0.6B, then the facts with NuExtract3

Seven statements ([data/manual-tests/voice-letter](data/manual-tests/voice-letter/README.md)): three in English and
three in French, spoken by macOS voices, and one of background noise. Run on 12 Dec 2026, on the processor (no
graphics card):

| | Words | Word error rate | Language heard | Facts kept |
|---|---|---|---|---|
| V1 (English) | 57 | 3.5 % | English | damage, date, time, kind, injuries, place |
| V2 (French) | 37 | 5.4 % | French | damage, date, kind, injuries, place |
| V3 (English) | 33 | 3.0 % | English | damage, date, kind, injuries, place |
| V4 (English) | 27 | 3.7 % | English | damage, date, kind, place |
| V5 (French) | 31 | 9.7 % | French | damage, date, kind, place |
| V6 (French) | 36 | 2.8 % | French | date, kind, injuries, place |
| All six | 221 | **4.5 %** | 6 / 6 | the date right in 6 / 6 |

Most of the "errors" are how a number is written ("thirtieth" heard as "30th") and one place name ("Bellecour" heard
as "Belcourt"). The noise recording gave no words and no facts: it is kept for a person to listen to. A spoken date or
side that contradicts the form sends the claim to the fraud analyst (case V3 and V4). Transcribing and reading the
facts took 15 to 36 s per statement on the processor.

## 6. Time and cost

Dev set, from [results/eval-dev.json](results/eval-dev.json):

| Step | Mean | p95 | Runs | Failures |
|---|---|---|---|---|
| Whole claim | 16.1 s | 33.5 s | 82 | 0 |
| Documents (NuExtract3) | 14.7 s | 32.2 s | 80 | 0 |
| Photos (both YOLO models) | 0.4 s | 2.4 s | 80 | 0 |
| Side reader (Qwen3-VL 8B) | 1.3 s | 1.5 s | 80 | 0 |
| Form | < 0.01 s | < 0.01 s | 82 | 0 |

Every model runs locally (Ollama, Hugging Face): no paid API, 0 EUR per claim. Reading the documents is most of the
time.

## 7. End to end, through the portal and the workspace

These runs send claims as the portal does, with real car photos and real-format documents, wait for the decision,
play the people's reviews through the API, and check the letter and 'Track my claim':

| Run | Checks |
|---|---|
| Portal claims with their reviews and letters (12 cases, a photo sent later, a claim decided twice) | 292 / 292 |
| The seven voice statements, through to the letter | 134 / 134 |
| The demo of [DEMO.md](DEMO.md), played through the API (`scripts/demo.py rehearse`) | 36 / 36 |
| The same demo, clicked through in a browser | 24 / 24 |

Tests: 779 backend tests, with the real-model ones, and 7 frontend tests pass. 4 are skipped: they need the optional
bge-m3 model, not installed in Ollama on that machine.

## What the numbers do not show

- The dev labels are synthetic. The numbers show the contract is applied consistently and that bad files and
  injections do not get through; they do not show how much real fraud would be caught.
- The dev set was used while building; the holdout set has not been run yet.
- The list of damaged parts per photo is a draft written by eye, still to be checked by the team.
- The speech figures come from six statements by synthetic voices: real customers, accents and noisy cars will do
  worse. Another synthetic French voice was heard "3 octobre" for "trente octobre".
- Nothing checks yet that all the photos of a claim show the same car.
