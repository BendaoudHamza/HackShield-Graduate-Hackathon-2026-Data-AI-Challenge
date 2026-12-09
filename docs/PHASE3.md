# Fraud investigation API

Use the fraud endpoint to decide which evidence an investigator should reconcile. The score ranks review indicators. A coverage determination, a payment decision, and a finding of actual fraud each require separate evidence and authority.

## Start and use the API

From the repository root, run `docker compose up --build -d`. The API applies revisions 0004 and 0005 to the existing PostgreSQL database. Open http://localhost:8000/docs. Structured rules and exact historical matching run offline. The existing backend-only GEMINI_API_KEY, GEMINI_MODEL, optional fallback model and embedding model enable semantic comparisons and narrative search.

| Operation | Result |
| --- | --- |
| GET /api/v1/claims/{id}/fraud | Assessment status, nullable score, band, signal IDs and detailed indicators with evidence, action, configuration and execution counts |
| GET /api/v1/claims/{id}/graph | React Flow nodes and edges with stable scoped IDs, positions, display labels and a basis for every relationship |
| GET /api/v1/claims/{id}/evidence | Original immutable observations for opening a citation; use its own claim ID for a historical citation |

Both investigation endpoints use the same persisted assessment. A pending snapshot and an unknown claim follow the Phase 1 error contract. An investigator can load either endpoint first. For the UI, render `score: null` as “Unassessed”, display `assessment_status: partial` alongside available checks, and display each indicator's recommended_action. Render edges from `source` to `target` using `data.kind` and show `data.basis` on selection. The graph can contain the same evidence ID from different claims. Its node ID includes claim scope.

Use [example-fraud.json](../fixtures/fraud/example-fraud.json), [example-graph.json](../fixtures/fraud/example-graph.json) and [example-evidence.json](../fixtures/fraud/example-evidence.json) for offline UI development. They were captured from a synthetic case with a matching prior estimate. Posting the current snapshot alone cannot reproduce its historical match. The benchmark publishes its prior record first.

## How comparisons work

- **Amounts.** Compare the form's estimated_amount_eur and the document's repair_amount_eur (also the legacy amount_eur). Normalize unambiguous EUR numbers and European decimal separators with Decimal. Flag a gap when both the absolute and relative thresholds are met. The relative denominator is the larger amount.
- **Dates.** Compare dates with the same incident_date role across sources. A document's estimate_date or invoice_date may legitimately follow an incident. A repair record issued before it earns a weaker chronology indicator. Read ISO dates and European day-first strings.
- **Identity and damage.** Case, spacing, punctuation and accents are normalized for vehicle identifiers. Compare identifiers across distinct documents or modalities. For vehicle-part evidence, compare only axes both sources specify. English, French, Spanish and a limited Arabic vocabulary cover common parts and directions. Geographic incident_location has its own meaning and is excluded from panel comparisons.
- **Statements and repair items.** Compare the written narrative to the visual observation, the voice declaration to the written declaration, and repair items to visual evidence. Gemini receives pairs of extracted values with explicit roles. Identical normalized texts can agree locally. A model result must cover exactly the submitted pairs and cite both IDs plus literal supporting substrings. An omitted pair, invalid ID, malformed verdict or invented excerpt invalidates the response batch. The model may abstain when a photograph has a limited field of view. Quote validation establishes provenance; a human still assesses whether the interpretation is sound.
- **Unavailable evidence.** Missing or unusable observations create no indicator. Zero requires a completed comparison or usable history check. A claim with neither has null risk. Partial indicates that other comparisons ran but semantic checks were incomplete. The system caps semantic batches at 24 pairs and bounds the values sent per observation.

## Rule configuration and interpretation

The default rule version is `risk-1.0`. Low is below 0.35, elevated starts at 0.35, and high starts at 0.70. Use elevated or high for the benchmark's review flag. Weights express investigator priorities. They have no actuarial calibration.

| Group | Indicator and default weight |
| --- | --- |
| Cost | Material estimate discrepancy 0.55, at least EUR 1500 and 30% |
| Timeline | Conflicting event dates 0.50; repair record predating the event 0.15 |
| Identity | Vehicle registration or VIN disagreement 0.65 |
| Damage | Declared versus observed vehicle part, narrative versus image, or repair versus image 0.40 each |
| Statement | Contradictory voice and written declarations 0.45 |
| History | Potential duplicate request 0.75; unusual frequency 0.40 |

Within each group only its strongest finding earns points. The report retains corroborating indicators with zero assigned contribution. Contributions are capped so their sum equals the normalized score. Each finding has a stable ID, severity, supporting evidence, explanation and investigation action.

Override settings through FRAUD_CONFIG_JSON in the local .env. For example:

```dotenv
FRAUD_CONFIG_JSON='{"version":"local-review-2","absolute_eur":1800,"relative_gap":0.35,"elevated":0.40,"high":0.75,"weights":{"amount_mismatch":0.50},"frequency_prior":3,"window_days":90,"narrative_similarity":0.92}'
```

Recreate the API container to load changed environment settings. Each persisted report records the configuration digest as well as the version. The API leaves the immutable snapshot's official fraud field intact. Use the investigation response for current risk, especially when an old fixture's placeholder score is zero.

## Historical evidence and graph

PostgreSQL indexes normalized identifiers, event dates, producer-issued image fingerprints and exact estimate digests from immutable snapshots. For an estimate, matching uploaded bytes take precedence. A unique attachment name within the claim resolves its bytes. A trusted document producer can also supply document_sha256 alongside repair_amount_eur. A matching filename, amount, or reused photo alone earns no risk points.

The shared image fields are image_hash and duplicate_image_match. The backend accepts a hexadecimal `image_hash` string or `{"hash":"…","algorithm":"…"}`. Matching requires the same algorithm namespace and hash. A `duplicate_image_match` carrying `{"claim_id":"…","evidence_id":"…","similarity":0.96}` creates a contextual edge only after resolving the earlier image observation. A boolean or unresolved pointer cannot establish a relationship. The checkout and inspected remote contain form and document producers; image, audio and repair-item outputs are mocked where needed. Pixel fingerprint computation remains with the extraction owner.

A potential duplicate requires the same vehicle identifier, the same unambiguous incident day, and matching estimate contents. Frequency requires at least three distinct prior claims for the same identifier in the preceding 90 days. Investigators must verify loss identity and whether any payment was actually made. Repeated vehicle observations and intentionally shared official photos remain visible as graph context.

New snapshots receive a publication sequence. Structured matches require an earlier publication and exclude known later incident dates. For pre-migration snapshots without publication sequence, both incident days must establish strict ordering. Matched history citations carry the earlier claim and evidence IDs. Narrative similarity uses the configured Gemini embedding model, 768-dimensional pgvector cosine distance and the top three earlier published narratives above threshold. It contributes zero points. Only already-assessed, indexed narratives with the same embedding model are candidates.

Graph nodes cover claims, observations, source documents, vehicle identifiers, historical claims, policy clauses and indicators when supported. Source-backed clause observations are checked against the Phase 2 index. The reviewed synthetic C-04 may be linked when the applicable indexed policy is available.

## Persistence and operational limits

History facts use a PostgreSQL index on kind and normalized value. The first investigation indexes pending snapshots, including existing records. Subsequent lookups reuse those facts. Attachments should be complete before snapshot publication. Large installations would need a background backfill and pagination for dense graphs.

fraud_assessments stores the current report (including signal details) and graph together as JSONB. A row lock serializes cold requests for a claim. A configuration, historical-link or relevant model change invalidates its cached report. Transient provider/invalid-output failures can retry after two minutes. Narrative vectors are model-scoped and cached independently. Request counters in a cached report describe the assessment that produced it. They are logical model invocations and embedding requests; SDK discovery, transport retries, tokens and billing are not measured. Local synthetic use assumes trusted access to historical claim links.

See the [execution log and results](PHASE3_WORK_LOG.md) for the full verification sequence, measured latency, confusion matrices and limitations.
