# ClaimShield AI shared interface contract v1.0

Developer A owns the core backend, database models and migrations, shared schemas, Gemini provider, orchestration, policy RAG, fraud and decision engines, chatbot, security and evaluation. Developer B owns vision, segmentation, document and audio extraction, OCR, multilingual extraction, image similarity, intake and visualization. Both developers approve contract changes before implementation. Pushes and merges require explicit user approval.

The stack uses FastAPI and Pydantic, PostgreSQL with SQLAlchemy and pgvector, Gemini and LangChain, Next.js with TypeScript and Tailwind CSS, and Docker Compose.

## Evidence exchange

Each auto EvidenceStore contains claim_id, domain, evidences, fraud and consistency. Each observation has a unique claim-scoped evidence_id matching the organizer's ev- pattern, source_type (form, image, pdf, audio or contract), source_ref, human-readable claim, confidence in [0,1] and attributes. Every new observation includes field, value and extraction_method inside attributes. The value may contain JSON objects, arrays or nulls. Preserve source locators and omit unobserved facts.

Illustrative payload for producer and consumer review:

```json
{
  "claim_id": "CLM-SYN-001",
  "domain": "auto",
  "evidences": [
    {"evidence_id":"ev-form-incident-date","source_type":"form","source_ref":"claim.json","claim":"Incident occurred on 2026-11-17","confidence":1.0,"attributes":{"field":"incident_date","value":"2026-11-17","extraction_method":"json_parser"}},
    {"evidence_id":"ev-image-damage-001","source_type":"image","source_ref":"damage.jpg","claim":"Dent detected on front left door","confidence":0.92,"attributes":{"field":"vehicle_damage","value":{"damage_type":"dent","vehicle_part":"front_left_door","severity":"moderate","bbox":[0.12,0.25,0.48,0.68],"mask_ref":null},"extraction_method":"gemini"}},
    {"evidence_id":"ev-pdf-repair-amount","source_type":"pdf","source_ref":"repair-estimate.pdf#page=1","claim":"Repair estimate totals 1850 EUR","confidence":0.99,"attributes":{"field":"repair_amount_eur","value":1850,"page":1,"source_text":"Total: 1850 EUR","extraction_method":"pymupdf"}}
  ],
  "fraud":{"score":0.0,"signals":[]},
  "consistency":{"status":"consistent","issues":[]}
}
```

| Group | Normalized fields |
| --- | --- |
| Claim and vehicle | policy_id, incident_date, incident_type, incident_description, incident_location, reported_date, vehicle_registration, vehicle_make, vehicle_model, vehicle_vin, estimated_amount_eur |
| Vision | vehicle_damage, damage_type, vehicle_part, severity, bbox, mask_ref, image_quality, image_hash, duplicate_image_match |
| Documents | repair_amount_eur, estimate_date, invoice_date, repair_items, garage_name, document_type, detected_language |
| Insurance policy | effective_from, effective_to, coverage, exclusions, deductible_eur, policy_clause |
| Audio | transcript, detected_language, incident_description, incident_date |

Dates use ISO 8601, amounts use numeric EUR, and boxes use normalized [x_min, y_min, x_max, y_max] coordinates.

## Extraction

Each agent accepts an attachment and claim context. The orchestrator owns routing and scoring. Permitted agents are form, document, vision, audio and contract. Map document to pdf evidence and vision to image evidence. Status is success, partial, failed or skipped. Error codes are invalid_input, missing_document, low_quality, extraction_failed, model_unavailable, schema_invalid and citation_invalid.

```json
{"agent":"vision","status":"success","evidences":[],"errors":[],"metrics":{"duration_ms":0,"model":null,"input_tokens":0,"output_tokens":0,"estimated_cost_usd":0}}
```

## Decision and fraud

Decision values are covered, not_covered or undetermined. Route values are automatic, human_review or fraud_review. Unknown amounts and unassessed scores are null. Check each citation for existence and support in the validated store for this claim. Applicable clauses must also have supporting contract evidence. The following shape illustrates a decision for a store that includes the two cited contract records.

```json
{"claim_id":"CLM-SYN-001","decision":"covered","route":"automatic","fraud_score":0.0,"fraud_signals":[],"confidence":0.95,"evidence_completeness":1.0,"needs_human_review":false,"financials":{"repair_amount_eur":1850,"deductible_eur":300,"eligible_amount_eur":1550},"citations":["ev-form-incident-date","ev-pdf-repair-amount","ev-contract-c-01","ev-contract-c-05"],"applicable_clauses":["C-01","C-05"],"explanation":"Collision covered by the policy.","missing_documents":[],"recommended_actions":[],"counterfactuals":[]}
```

Keep identifiers in fraud.signals and details in fraud.signal_details. Indicators support investigation. A detail object has this shape:

```json
{"signal_id":"sig-001","type":"amount_mismatch","severity":"high","score_contribution":0.35,"description":"Declared and verified amounts differ","evidence_ids":["ev-form-estimated-amount","ev-pdf-repair-amount"]}
```

## REST API target

| Method | Path under /api/v1 | Purpose |
| --- | --- | --- |
| POST | /claims | Create claim |
| POST | /claims/{id}/attachments | Upload files |
| POST | /claims/{id}/process | Start analysis |
| GET | /claims | List claims |
| GET | /claims/{id} | Claim details |
| GET | /claims/{id}/evidence | EvidenceStore |
| GET | /claims/{id}/decision | Decision |
| GET | /claims/{id}/fraud | Fraud analysis |
| GET | /claims/{id}/graph | Evidence graph |
| GET | /claims/{id}/events | SSE processing timeline |
| POST | /claims/{id}/simulate | Coverage simulation |
| POST | /claims/{id}/review | Human review |
| POST | /claims/{id}/chat | Evidence-based chatbot |
| GET | /claims/{id}/letter | Decision letter |
| GET | /claims/{id}/report | PDF export |
| GET | /analytics | Dashboard statistics |
| GET | /evaluation | Evaluation metrics |

## Persistence and trust boundaries

Developer A owns claims, policies, policy_clauses, attachments, evidences, evidence_relationships, fraud_signals, decisions, human_reviews, processing_jobs, agent_runs, audit_logs and image_fingerprints. Use JSONB for flexible evidence attributes and pgvector for semantic retrieval. Developer B consumes shared services.

The blind arbiter consumes validated evidence only. Validate each structured Gemini response. Use deterministic financial calculations, keep model keys server-side and treat extracted content as untrusted. Use mock fixtures for parallel development. Keep evaluation labels out of runtime code.

## Compatibility review before implementation

- The official schema accepts nested attributes, while the current Pydantic model accepts scalar values only. Apply the new required attribute keys to producer output while preserving reads of the organizer's sample and existing snapshots.
- The official schema requires a numeric fraud.score. A null decision.fraud_score is compatible because it lives in a separate DTO. Agree on how the evidence endpoint represents processing before assessment. Substituting zero would incorrectly communicate assessed risk.
- The existing extractor echoes a request so the coordinator can detect cross-claim or cross-asset results. Preserve that binding when adapting the new response envelope. Agree on nonempty errors element shape and how partial results carry observations and errors together.
- Decide which transcript excerpts enter the arbiter's validated projection. Keep full raw attachments behind the specialist boundary.
- The existing immutable snapshot routes and database tables already have callers. Introduce the new paths and tables through a tested migration, preserving retrieval of earlier snapshots.
