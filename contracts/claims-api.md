# Claims API

`POST /api/v1/claims/analyze` accepts multipart form data. Send `claim`
as a JSON text field and optionally submit one TXT or text-based PDF under
`files`. For browser requests, pass `FormData` directly to fetch.

The claim requires a claim ID, a policy ID, an incident object with an
ISO calendar date, type and description, and a finite nonnegative JSON
number for `estimated_amount_eur`.

HTTP 200 includes a decision, including one that needs human review.
Invalid claims or multiple files return 422, unsupported extensions return
415, and a file above 5 MB returns 413. Missing and unreadable estimates
are review evidence.

The response includes `claim_id`, `decision` (COVERED, NOT_COVERED or
HUMAN_REVIEW), `route` (automatic, human_review or fraud_review),
`confidence`, `fraud_risk_score`, `eligible_amount_eur`, `issues`,
`explanation`, `processing_time_ms`, `fraud_signals`, `matched_clauses`,
`citations` and `evidence_store`. Issues have a code and description.
Signal records also cite evidence IDs. Each matched clause has its contract
ID and corresponding EvidenceStore ID. Confidence is null because the
prototype does not calibrate decision confidence. Unknown risk and an
undetermined payment amount use null. The nested EvidenceStore fraud score
is numeric per the starter schema. Optional `generated_explanation` carries
a verified excerpt and its EvidenceStore IDs.

See `results/example-decision.json` for the recorded reference response.
