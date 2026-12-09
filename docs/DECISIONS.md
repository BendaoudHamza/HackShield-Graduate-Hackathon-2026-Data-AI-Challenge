# Design decisions and kit normalisation

The starter kit is inconsistent in places. Each choice below is deliberate and referenced from the code.

| Id | Topic | Kit inconsistency | Our choice |
|---|---|---|---|
| D-01 | Claim layout | `data/sample-claim/claim.json` (nested policy, typed attachments, `declared_at`) vs `data/synthetic-dataset/claims.json` (`policy_id`, path-only attachments, top-level amount) | Both converted by adapters into one canonical `ClaimFile`; nothing downstream reads the raw layouts. Missing `declared_at` disables the late-reporting signal instead of guessing. |
| D-02 | Label vocabulary | `expected-results.json` (`coverage_decision`, `route`, `fraud_risk`) vs RESULTS_EXPECTATIONS.md (`decision`, `route`, `needs_human_review`) | Output uses `decision` in {covered, not_covered, undetermined}, `route` in {automatic, human_review, fraud_review}, `fraud_risk` in {low, medium, high, unknown}, and `needs_human_review = route != automatic`. Both documents map 1:1. |
| D-03 | Evidence ids vs clause ids | Schema requires `^ev-`, citations include `C-01` | Each retrieved clause becomes evidence `ev-contract-c-01` with `attributes.clause_id = "C-01"`. `citations` lists `ev-*` ids then `C-*` ids. The validator checks both: ev ids exist in the store; clause ids exist in the contract, were retrieved into the store, and their stored text hash matches the contract file. |
| D-04 | Blind arbiter | Required but not specified | The arbiter's only input is an `EvidenceStore` object (or its JSON). Policy data and clause texts enter the store as evidence first. |
| D-05 | SVG "photos" | SVGs carry `<title>/<desc>` text describing the damage, which no vision model would see | SVGs are read by an `svg_annotation` reader, labelled `method = "svg_annotation"`, confidence capped. Not presented as vision. Vision (YOLO) runs on raster photos only and is measured on VehiDE. |
| D-06 | Recommended image dataset | README / vehide README recommend VehiDE; DATASETS.md recommends CarDD | VehiDE (Apache 2.0, Kaggle, no licence form, largest). CarDD not used. |
| D-07 | `.txt` declared as `pdf` | sample-claim declares `repair-estimate.txt` with type `pdf` | File type is detected from content; `.txt` is parsed as a text document. Real and scanned PDFs are generated from it as extra fixtures. |
| D-08 | Shared files across cases | SYN-001/003/004 reuse the same quote, SYN-001/003 the same photo | Kit cases are processed independently (the kit provides no claim history). A duplicate-file-hash signal exists but is disabled for the kit and enabled on generated splits. |
| D-09 | SYN-004 quote | The quote predates the incident and its amount differs from the claim, yet expected fraud risk is low | Relevance gate: a body-work quote is unrelated to an engine failure, so its date and amount produce a relevance issue, not fraud signals. The exclusion (C-02) is decided before fraud. |
| D-10 | SYN-002 photo | The only photo shows no damage on the declared impact zone | A photo without visible damage is missing support (C-03 -> human review), not a contradiction (C-04). |
| D-11 | `fraud_risk = unknown` | Used in expected-results but undefined | `unknown` when the evidence needed to assess fraud is missing (`FraudAssessment.assessable = false`); the numeric score is still reported. |
| D-12 | Eligible amount | Claim estimate vs quote amount | Eligible amount = documented quote amount minus deductible (C-05), floored at 0. A large gap between declared estimate and quote is a fraud signal, not an input to the amount. |
| D-13 | Language | Kit is in French, contract in English | Code and docs in English; claimant-facing text (explanation, letter) also produced in French. |
