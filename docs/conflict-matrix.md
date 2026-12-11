# VeriClaim modality conflict matrix

The [EvidenceStore](contracts.md) keeps each fact and its provenance. The
[consistency audit](../vericlaim/consistency.py), [fraud scorer](../vericlaim/fraud.py),
and [coverage rules](../vericlaim/contract/coverage.py) operate on that store.
Conflicting facts remain individually citable. The routing column uses the
[adjudicator precedence specified in the backlog](../BACKLOG.md#2-immediate-logic-alignment--bug-fixes-before-task-05).

## Modality inventory

| Modality | Evidence IDs and source | Confidence and degraded status |
| --- | --- | --- |
| Claim form | `form`: `ev-form-incident-date`, `ev-form-incident-type`, `ev-form-description`, `ev-form-declared-amount`, optional `ev-form-incident-location`, `ev-form-declared-at`, `ev-form-reported-by`, and conflicting `ev-form-policy-deductible`. | 1.0 for faithfully transcribed fields and explicit absences. `ev-form-missing-<item>` has `status: missing` for `description`, `incident-type`, `repair-estimate`, or `damage-photo`. |
| Policy registry | `contract`: `ev-policy-reference`, `ev-policy-product` (when supplied), `ev-policy-effective-from`, `ev-policy-effective-to`, `ev-policy-coverage`, `ev-policy-deductible`. | 1.0 for registry facts. With an embedded-only policy, the reference, optional coverage and optional deductible IDs have source `form` and confidence 1.0. `ev-policy-missing-effective-period` also has source `form`, confidence 1.0, and `status: missing`. |
| Document · `.txt` | `pdf`: `ev-pdf-document[-d<n>]` and `ev-pdf-estimate-<field>[-d<n>][-v<k>]`. UTF-8 (BOM accepted), then CP1252. | 0.99 for recognized estimates and parsed fields. `extraction_failed` at 0.0 for unreadable/non-estimate documents and required fields that cannot be extracted. |
| Document · digital PDF | Same `pdf` IDs, using PyMuPDF and per-field `#page=N&field=…` references when the page is known. | Same 0.99 / 0.0 calibration as text. |
| Document · scanned PDF | Same `pdf` IDs. Default OCR trigger is fewer than 20 digital characters on a page. Tesseract reads a 300 dpi render. | For documents using OCR text, confidence is the lowest page mean among the OCR pages used, capped at 0.99. Below 0.60 gives `low_quality`. No extractable text gives `extraction_failed` at 0.0. A failed OCR page can leave usable text on other pages and an `ocr_warning`. |
| SVG image · Level A | `image`: `ev-image-<view>[-i<n>]-damage` or `ev-image-<view>[-i<n>]-clear`. `attributes.level_a.method: svg_metadata` uses `<title>` and `<desc>`. | One evidence per SVG. A/B agreement on damage gives 0.90. Disagreement gives 0.55 and `low_quality`. A render failure with usable metadata falls back to Level A at 0.65 with `low_quality`. |
| SVG image · Level B | Same image ID. `attributes.level_b.method: synthetic_pixel_marker` uses a render with metadata stripped, a red-pixel mask, and optional OCR for visible caption location. | The pixel result supplies the damage flag when it is available. With no A/B damage comparison, a known view or zone gives 0.75. No identified location gives 0.65 and `low_quality`. An SVG that cannot be analyzed gives `ev-image-<stem>[-i<n>]`, `extraction_failed`, 0.0. |
| Raster image · `.png`, `.jpg`, `.jpeg` | `image`: `ev-image-<stem>[-i<n>]-skipped`, method `offline_no_vision_llm`. | `skipped` at 0.0. The record requests visual review. |
| Contract clauses | `contract`: `ev-contract-c-01` through `ev-contract-c-05`, source ending in `#clause-c-0x`. | 1.0 for exact clause text. A retrieval miss leaves rule-selected clause evidence intact and emits `clause_not_retrieved`. Coverage emits applicable C-01, C-02, C-03 and C-05. C-04 is available via `clause_evidence` for the review step. |

Here `-d<n>` marks the second or later usable attachment, `-v<k>` the second
or later distinct value for a field in that document, and `-i<n>` resolves
repeated image IDs starting at 2. Document fields are `amount`, `date`,
`zones`, `reference`, and `vehicle`. Missing `attributes.status` means
`ok`. Confidence measures support for the extracted fact or recorded absence.

## Cross-checks and routing

An audit with any material issue is `inconsistent`. Minor issues alone yield
`ambiguous`. An issue-free audit is `consistent`. In the table, **none**
means the check adds no consistency issue or fraud signal in that column.
The audit accepts `ok` and `low_quality` values and separately records a
minor issue for each failed or low-quality extraction and each explicit
`ev-form-missing-*` fact.

| Modality pair | Check | Paired evidence IDs or clause basis | Condition or threshold | Consistency severity and status | Fraud signal and weight | Routing or clause impact |
| --- | --- | --- | --- | --- | --- | --- |
| Form × Document | Estimate chronology | `ev-form-incident-date` × `ev-pdf-estimate-date[-d<n>][-v<k>]` | Estimate date strictly before incident date | Material → `inconsistent` | `estimate_before_incident` 0.35 | C-04 fraud review at the material-conflict step, even with a medium score. |
| Form × Document | Declared amount vs estimate | `ev-form-declared-amount` × `ev-pdf-estimate-amount[-d<n>][-v<k>]` | Declared/estimate > 1.50 or < 0.67. Also material if declared > 0 and estimate ≤ 0. | Material → `inconsistent` | `amount_mismatch` 0.30 | C-04 fraud review at the material-conflict step. |
| Form × Document | Modest amount discrepancy | Same amount pair | 1.15 < ratio ≤ 1.50 or 0.67 ≤ ratio < 0.87 | Minor → `ambiguous` if no material issue | None | Human review at the ambiguity step. |
| Form × Document | Excluded incident vs exterior repair | `ev-form-incident-type` × `ev-pdf-estimate-zones[-d<n>][-v<k>]` | `mechanical_failure` and exterior body vocabulary (e.g. door, fender, bumper) | Material → `inconsistent` | None. C-02 short-circuits scoring. | C-02 automatic decline, with the issue retained. |
| Document × Document | Multiple totals or dates | All usable `ev-pdf-estimate-amount[-d<n>][-v<k>]` or `ev-pdf-estimate-date[-d<n>][-v<k>]` for the field | More than one distinct numeric amount or date, within one estimate or across attachments | One material issue per conflicting field → `inconsistent` | None for the document-only conflict | C-04 fraud review at the material-conflict step. |
| Form × Policy | Deductible disagreement | `ev-form-policy-deductible` × `ev-policy-deductible` | Numeric values differ | Minor → `ambiguous` if no material issue | None | Registry value governs C-05. Ambiguity requires human review when earlier rules allow it. |
| Form × Policy | Policy dates | `ev-form-incident-date` × `ev-policy-effective-from`, `ev-policy-effective-to` | Incident before start or after end. Both endpoints are inclusive. | None. Coverage sets active to false. | None | C-01 automatic decline under the precedence rule. |
| Form × Policy | Recent inception | `ev-form-incident-date` × `ev-policy-effective-from` | 0 ≤ policy age in calendar days < 30 | None | `recent_policy` 0.10 | Contributes to the combined score. An isolated signal stays low. |
| Form × Form | Late declaration | `ev-form-incident-date` × `ev-form-declared-at` | Declaration calendar date more than 30 days after incident | None | `late_declaration` 0.10 | Contributes to the combined score. An isolated signal stays low. |
| Form or Document × Image | Clear view of stated damage | `ev-form-description` or `ev-pdf-estimate-zones[-d<n>][-v<k>]` × `ev-image-<view>[-i<n>]-clear` | An intact image covers a recognized zone from the description or estimate | Material → `inconsistent` | `damage_not_visible` 0.15 | C-04 at the material-conflict step. A required gap takes precedence. |
| Document × Image | Damage at the opposite end or side | `ev-pdf-estimate-zones[-d<n>][-v<k>]` × `ev-image-<view>[-i<n>]-damage` | All parsed zones for that image oppose all parsed estimate zones on end or side, and no damaged image corroborates that estimate | Material → `inconsistent` | Same `damage_not_visible` 0.15, scored once | C-04 at the material-conflict step. |
| Form or Document × Image | View outside the stated zone | Same description or estimate zone ID × `ev-image-<view>[-i<n>]-clear` | A clear view misses the zone (e.g. front view vs left door), with no corroborating damage and no material image issue for that target | Minor `Inadequate visual corroboration` → `ambiguous` if no material issue | None | Human review. C-03 explains the need for a view that shows the claimed zone. The coverage helper's C-03 gap check does not inspect view geometry. |
| SVG Level A × Level B | Compare damage flags | Both levels on the same `ev-image-<view>[-i<n>]-(damage or clear)` | Metadata and stripped-metadata pixels yield different boolean damage determinations | `low_quality`, confidence 0.55, `ab_agreement: false`. Audit adds a minor quality issue. | None from disagreement itself | Human review at the ambiguity or confidence step, subject to earlier rules. |
| Form / Policy × C-01 | Collision guarantee and dates | `ev-contract-c-01` × incident type, incident date, coverage and both effective date IDs above | Collision needs `collision_damage` and an active period | None. Coverage derives guarantee and period separately. | None | Known missing guarantee or out-of-period incident gates acceptance. An unknown period or guarantee calls for review. |
| Form × C-02 | Mechanical exclusion | `ev-form-incident-type` × `ev-contract-c-02` | `mechanical_failure` | None from the clause itself | Score 0.0, risk `low`, no signals | Automatic `not_covered`. Exposure of any separate audit issue is preserved. |
| Form / Document × C-03 | Required evidence | `ev-contract-c-03` × `ev-form-missing-description`, `ev-form-missing-damage-photo`, `ev-form-missing-repair-estimate` or `ev-pdf-document[-d<n>]` and any failed amount IDs | An explicit required-item gap, or documents are present with no usable estimate amount | Missing form and extraction failures add minor issues; material conflicts can coexist | Risk `unknown` when C-03 applies, with observed signals retained | `undetermined` / `human_review` before fraud referral. |
| Audit / Fraud × C-04 | Review referral | `ev-contract-c-04` × evidence IDs on the material issue or weighted signals | Material inconsistency or fraud score ≥ 0.60 in the high band | Carries the audit status | No additional weight | `undetermined` / `fraud_review`, citing C-04. Referral sends the evidence for investigation and establishes no finding of fraud. |
| Policy / Document × C-05 | Deductible | `ev-contract-c-05` × `ev-policy-deductible` and accepted `ev-pdf-estimate-amount[-d<n>][-v<k>]` for the payout | C-05 basis is the deductible when the guarantee is present, the policy is active, and there is no exclusion | None from the clause itself | None | On acceptance, eligible amount is `max(0, estimate - deductible)`. |

Fraud signals are deduplicated by name. The score is summed, capped at 1.0,
and rounded to four decimals. Bands are `low` below 0.30, `medium` from
0.30 to below 0.60, and `high` from 0.60. `unknown` can coexist with a
nonzero score when required evidence is unavailable.

## Missing and degraded evidence

1. **Stop on invalid input or a provisional store.** Intake rejects invalid
   input. A provisional store has `not_assessed` placeholders and cannot
   support a decision.
2. **Apply C-02 exclusion.** Return `not_covered / automatic / low`.
3. **Apply the C-01 policy gate.** A confirmed out-of-period incident or
   missing required collision guarantee yields `not_covered / automatic`.
4. **Refer required evidence gaps under C-03.** Return
   `undetermined / human_review / unknown`.
5. **Refer high fraud risk or a material contradiction under C-04.** Return
   `undetermined / fraud_review`.
6. **Refer medium risk, ambiguous consistency or low confidence.** Key
   evidence below 0.70, an unverified policy period or guarantee, and a raster
   photo requiring visual inspection belong in human review.
7. **Accept if the preceding checks allow it.** Return `covered / automatic`
   with C-01, C-05 and the payout evidence.

This is the integration order in the backlog. On this branch the
[orchestrator](../vericlaim/pipeline/orchestrator.py) exposes validated evidence
and optional coverage analysis. For example, the current coverage helper
selects C-03 for absent or unreadable evidence and the audit independently
flags inadequate visibility at step 6.

- **`CLM-SYN-002`.** The intact front bumper contradicts the declared front
  impact. The audit is `inconsistent` and the scorer retains
  `damage_not_visible` at 0.15. The missing estimate activates C-03 first.
  The expected route is human review with `fraud_risk: unknown`.
- **`CLM-SYN-004`.** C-02 short-circuits to `not_covered / automatic / low`.
  The material amount and mechanical-versus-exterior anomalies remain in
  `consistency.issues`.
- **Truncated PDF.** A surviving PDF header can pass intake. If PyMuPDF cannot
  open or recover readable content, the agent returns `ev-pdf-document[-d<n>]`
  with `extraction_failed` and its reason. Other documents still run. C-03
  applies when none supplies a usable amount.
- **Zero-byte file.** Intake records `empty` and `low_quality` and leaves
  the file out of extraction. If a required item has no usable alternative,
  the form agent emits the corresponding `ev-form-missing-*` fact.
- **Non-estimate text.** With neither an estimate title nor a labeled estimate
  field, the document record gives `document_type: unknown` and
  `extraction_failed`. Missing or unparseable required fields in a recognized
  estimate keep their regular IDs and record `extraction_failed`. With no
  alternate value, a failed amount or date also makes fraud risk `unknown`.
- **OCR unavailable or weak.** An unreadable scan records a failed document,
  and a weak extraction keeps its parsed facts with `low_quality`. The audit
  can still compare those facts. Low OCR confidence alone triggers ordinary
  review under the proposed precedence, while a material conflict or C-03
  gap takes its earlier route.
- **Raster photo.** Intake can accept the attachment's format while the image
  agent emits `skipped`. The audit ignores that record and the current
  coverage gap check relies on absence records and readable estimate amounts.
  Visual review of the skipped photo is the integration requirement. For a
  collision, a failed SVG extraction with no usable image separately makes
  fraud risk `unknown`.
- **Unknown policy.** A registry miss with no embedded policy stops at intake
  as `invalid_input`. With an embedded policy, the date absence is citable,
  `policy_found` is false, the active period is unknown, and automatic
  acceptance lacks the required policy verification.

## False positives, false negatives and limits

Fraud-review positives are referrals against the fixture labels. A false
positive refers a case labeled for ordinary review or automatic handling. A
false negative misses a case labeled for fraud review. The
[frozen labels](../data/heldout/labels.json) define these targets in advance.

| Held-out case | What the boundary tests |
| --- | --- |
| `CLM-HOLD-028` | The front view leaves the left door outside the frame. The label expects ordinary review and C-03. The audit records a minor visibility gap. |
| `CLM-HOLD-030` | €2,200 vs €1,800 is a minor amount gap and the rear view agrees. The label expects human review with low fraud risk. |
| `CLM-HOLD-031` | A 35-day delay adds 0.10 and otherwise consistent evidence supports automatic coverage. |
| `CLM-HOLD-032` | Policy age of 12 days adds 0.10. The €2,100 declaration vs €1,700 estimate is a minor difference. The label expects human review with low fraud risk. |

The SVG color and caption checks measure agreement on a designed marker and
its stated location. Real photos introduce lighting, glare, occlusion, camera
angle, prior damage and ambiguous panel boundaries. OCR can misread a date or
total, and mutually consistent documents can still contain fabricated facts.
The synthetic split does not measure those real-world error rates, the
prevalence of fraud, or the effect of ordinary or fraud review on real payouts.
