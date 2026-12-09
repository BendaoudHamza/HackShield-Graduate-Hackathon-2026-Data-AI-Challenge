# Integration contracts

Import shared Pydantic models from claimshield.models with backend on PYTHONPATH. The official JSON Schema defines the portable core. EvidenceStore adds schema_version (default 1), checks unique IDs and rejects unknown top-level fields. claim_id scopes every reference. source_ref is a display locator, never a path to open downstream. The organizer's sample store is a compatibility fixture.

## Specialist boundary

Extractor.extract(request) is async. ExtractionRequest carries claim_id, asset_id and source_type. Adapters own asset access. ExtractionResult echoes the request and returns status, evidences and an optional diagnostic. Use ok with observations, or low_quality, invalid_input or extraction_failed with a diagnostic. Split mixed-quality files into independent requests when needed. Evidence IDs must be stable across retries and distinct across assets. Bind results using result.for_request(request) before combining them.

Evidence attributes carry extracted values such as amount_eur, incident_date, zone or clause_id. Put short observations and source locators in the store. Raw content, transcripts, instructions and blobs belong outside the snapshot. Citation resolution takes the originating store and a nonempty list of evidence IDs. It fails closed for missing IDs. For a clause, cite its evidence ID and keep the original clause number in attributes. ID resolution alone cannot verify that a claim follows from the evidence.

## Live HTTP contract

| Method and path | Request | Response |
| --- | --- | --- |
| GET /health | None | 200 liveness JSON |
| POST /v1/evidence-stores | EvidenceStore | 201 validated snapshot, 200 on identical replay, 409 on conflicting snapshot, 422 on invalid body |
| GET /v1/evidence-stores/{claim_id} | None | 200 EvidenceStore, 404 if absent |

OpenAPI is available at /openapi.json and /docs. These endpoints are for local trusted integration with synthetic data.

## Planned review API

| Method and path under /v1/claims/{id} | Payload and result |
| --- | --- |
| POST /runs | Asset identifiers and policy version → 202 run_id and stage status |
| GET /decision | Outcome, route, fraud score, cited findings, confidence and eligible EUR |
| POST /simulate | Proposed typed fact changes → recalculated amount, changed clauses and evidence IDs |
| GET /graph | Evidence nodes and cited supports/conflicts edges |
| POST /questions | Question → answer with evidence IDs or abstention |
| POST /overrides | Decision revision, actor, reason and citations → audited new revision, 409 if stale |
| GET /letter | Decision revision → cited draft letter |

Agree on final DTOs and error envelopes with the UI developer before wiring these planned routes.

## Fixture integration

Load fixtures/extraction-ok.json and fixtures/extraction-low-quality.json with ExtractionResult.model_validate_json. The successful estimate and failed photo belong to the same mock claim. fixtures/evidence-store.json shows how the coordinator can retain the estimate and record the photo quality issue. For CI-free local UI work, use the snapshot directly. The fixture risk score is sample data.

The application profile accepts URL-safe claim IDs (letters, digits, underscore, hyphen), bounded observation text and scalar attributes. Omit optional source_ref on legacy records. New successful extraction results require it. An existing claim_id identifies a single snapshot in this API version. Future run revisions need separate identities.
