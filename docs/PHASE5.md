# Phase 5 investigator handoff

Investigators can ask questions about a completed claim, review it, issue a customer letter, and submit additional evidence for reprocessing. The stable identifier for a displayed finding is the combination of claim ID, decision version and evidence ID. Keep that version when opening a citation or reproducing a letter.

## Local setup

Use the existing PostgreSQL Docker configuration and backend-only Gemini settings. Add `INVESTIGATOR_GRANTS_JSON` to the local, ignored `.env`. Its JSON object maps investigator names to a SHA-256 digest of a high-entropy bearer token, a list of accessible claim IDs and a reviewer flag. A wildcard grants access to all claims. For example, this is the configuration shape with a placeholder digest:

```json
{"investigator-a":{"sha256":"<64 lowercase hexadecimal characters>","claims":["CLM-SYN-001"],"reviewer":true}}
```

Generate a random token locally with `openssl rand -hex 32` and store it as a secret. To compute its digest without including a literal token in shell history, use `python -c 'import getpass, hashlib; print(hashlib.sha256(getpass.getpass("Token: ").encode()).hexdigest())'`. Place only the digest in the grants object. Restart the API after changing grants.

```sh
docker compose up --build -d --wait
curl -fsS http://localhost:8000/health
```

Use `Authorization: Bearer <token>` from a trusted Next.js server handler. Associate the signed-in investigator with their own credential. Keep tokens out of client bundles, browser storage, links and logs. With grants configured, the existing integration routes also authenticate requests. A scoped investigator can read their claim and simulate coverage. Global scope is required for legacy collection routes and reports that include other claims, such as the fraud graph. Legacy ingestion and processing writes require a global reviewer. Phase 5 review and evidence submission only require reviewer permission for the target claim. Without grants the previous local integration API retains its development behavior and the new investigator routes return 503.

Migration 0007 backfills the Phase 4 automated decision and its original evidence packet as version 1. The completed job timestamp is used when available. Legacy records have an explicit import marker. Model metadata or historical similarity results unavailable at import are left unknown.

## Endpoints

All paths below are under `/api/v1`. Read the latest version from the response before performing a write.

| Method and path | Request or parameters | Result |
| --- | --- | --- |
| GET `/reviews/queue` | Investigator credential | Authorized unresolved claims, ordered by priority then ID, with reason and version |
| GET `/claims/{id}/review` | None | Effective disposition, reviewer action, version, latest automated recommendation and eligible amount |
| POST `/claims/{id}/review` | Expected version, action, justification, citations, optional requested fields | 201 with the committed reviewer identity, timestamp and new version |
| POST `/claims/{id}/chat` | Question and optional `en`, `fr` or `ar` language | Answer, cited sources, applicable clause excerpts when requested, version, mode and suggested follow-ups |
| GET `/claims/{id}/chat` | None | This investigator’s turns for this claim in order |
| GET `/claims/{id}/letter` | `language`, optional decision `version` | Customer-facing text, language, category, version and generation mode |
| GET `/claims/{id}/history` | None | All automated and human decision versions in order |
| GET `/claims/{id}/history/{version}/evidence` | None | Exact audited evidence packet used at that version |
| GET `/claims/{id}/audit` | None | Append-only events with actor, time and links to decisions or jobs. Other investigators’ chat text is omitted |
| POST `/claims/{id}/counterfactuals` | Phase 2 scenario fields and optional `verification_sources` | Baseline, blockers, cited indicators, verification steps, hypothetical coverage and financials |
| POST `/claims/{id}/reprocess` | Multipart `expected_version` and repeated `files` | 202 with the existing job ID and its resumable SSE URL |

For example, post this to the chat endpoint:

```json
{"question":"How was compensation calculated?","language":"en"}
```

The recorded English response includes the verified estimate of EUR 1,850.00, deductible of EUR 300.00 and eligible compensation of EUR 1,550.00. It cites the estimate, schedule and policy clauses in that claim version. Render sources as text. Clause excerpts are quotations in the original contract language.

To submit a review, send IDs from the claim currently displayed. This example asks for an additional estimate:

```json
{
  "expected_version": 1,
  "action": "request_evidence",
  "justification": "An itemized repair estimate is needed to evaluate the declared amount.",
  "citations": ["ev-processing-intake"],
  "requested_fields": ["repair_amount_eur"]
}
```

Use `approve`, `decline`, `request_evidence` or `escalate`. Approvals and declines require substantive claim evidence and a supporting policy clause. The fraud-review clause alone cannot justify an adverse coverage decision. Approval also requires verified coverage and a calculated eligible amount. Human judgments and their supporting citations are recorded explicitly. A stale write returns 409. Refetch the version and display the intervening action before resubmission. A 404 can indicate a claim outside the caller’s scope. The original Phase 4 `GET /claims/{id}/decision` continues to serve the latest **automated** recommendation. Use the review endpoint for the effective customer disposition and history version 1 for the original recommendation.

A counterfactual such as `{"deductible_eur":500}` projects EUR 1,350.00 on the covered collision. To label an input as supported by existing evidence, include a mapping such as `"verification_sources":{"deductible_eur":["<schedule evidence ID>"]}`. Each cited source must match the claim, field, source type and proposed value. An unsupported change can be evaluated as an explicit assumption. No hypothetical change authorizes settlement.

[Recorded API requests and responses for the frontend](../fixtures/phase5/investigation.json)

## Grounding, confidentiality and persistence

- Gemini and LangChain select an answer topic and citations from a server-generated menu. The application checks the response schema and expected citation set. It renders facts from the frozen evidence packet. Gemini receives the question and menu, without access to attachment text, arbitrary SQL, retrieval tools or decision writes. The policy service ranks only the applicable policy’s clauses using its existing hybrid pgvector and keyword retrieval. Chat intersects results with the clauses admitted for the displayed decision.
- English, French and Arabic rendering covers the supported investigation topics. The offline router recognizes common phrasings. Unsupported questions abstain. The most recent conversation topic is available for follow-up within the same claim, investigator and version. Historical answers describe the current claim’s matching evidence. They do not return the linked claimant’s file.
- Customer correspondence uses approved localized paragraphs. Gemini may select an allowed paragraph arrangement. The backend independently checks the selection and financial arithmetic. Offline or invalid generation uses the deterministic template. Reviewer notes, risk scores, historical claim IDs and confidential indicators are excluded from the letter.
- PostgreSQL serializes writes on the claim row and compares the expected version. A human action appends a version pointing to the relevant evidence version. Each completed processing run appends a new automated version with its admitted packet, configuration digest, model configuration and job reference. The customer and investigator endpoints read the effective version consistently.
- New files are appended to the sealed manifest under a reviewer-authorized operation. The worker extracts only the new assets, preserves prior observations and reevaluates coverage, history, risk and arbitration. Previous receipts and decisions remain available by version. The timeline emits `reprocess_queued` and continues numbering SSE events. Processing failures keep the previous published disposition available.
- PostgreSQL triggers reject update and delete operations on decision versions and investigation events. Audit records include reviewed actions, new evidence, pipeline failures, model selection or fallback, and chat citation validation. Extraction receipts preserve reported model metrics where available. Database administrators remain trusted. The trail is application-level persistence, without external archival or cryptographic attestation.

## Verification and measured results

On two fresh Docker stacks, the HTTP evaluation uploaded the original four synthetic claims and their actual attachments. The existing blind arbiter ran in its network-disabled container. All four decision/route pairs matched, all 42 decision citations resolved, and the automatic collision remained EUR 1,550.00. Each run then exercised one investigator question and one letter per claim.

| Measurement | Offline | Configured Gemini |
| --- | ---: | ---: |
| Correct chat topic and letter category | 4/4 each | 4/4 each |
| Chat citations resolved | 26/26 | 26/26 |
| Mean chat round trip | 15.0 ms | 4,622.1 ms |
| Mean claim processing through terminal SSE | 1,095.6 ms | 1,983.7 ms |
| Stale review write | 409 | 409 |
| Original recommendation preserved after escalation | Yes | Yes |

The complete backend suite passed 176 tests. The frontend passed 10 tests, TypeScript checking and ESLint. Alembic upgraded, downgraded and upgraded a disposable database with no drift. A separate transactional test replayed the migration with populated decisions and checked the imported packets. Integration tests included concurrent writes, review version history, additional-file reprocessing, customer letters for all four outcomes in three languages, fabricated citations, adversarial attachment text, cross-claim reads, provider failure and immutable simulations.

The unchanged policy benchmark ranked all five clauses first and calculated EUR 1,550. The unchanged offline fraud benchmark reproduced development F1 1.0 on six assessed cases (four abstentions) and held-out F1 0.8571 on ten assessed cases (two abstentions, one false negative). The original benchmark artifacts remain available for comparison.

[Offline measurements](evaluation/phase5-offline.json) · [Gemini measurements](evaluation/phase5-provider.json) · [Policy and fraud rerun](evaluation/phase5-regression.json)

To reproduce the end-to-end workflow, use a fresh database, a global synthetic-evaluation reviewer grant, host test dependencies from `backend/requirements-test.txt`, and the matching bearer token in `CLAIMSHIELD_EVAL_TOKEN`. The evaluation exercises a real escalation on the synthetic collision.

```sh
.venv/bin/python backend/evaluation/investigation_smoke.py \
  --url http://localhost:8000 --output /tmp/claimshield-phase5.json
```

## Limits

Four synthetic questions establish the measured cases only. Language detection and offline intent matching are heuristic. The assistant does not provide unrestricted analysis of arbitrary documents. Review and letter history are versioned, while the choice of a permitted paragraph order can vary between renders. Additional uploads supplement the immutable record; removing or superseding an earlier contradictory statement still requires reviewer judgment. The grants mechanism is for trusted local integration. Enterprise SSO, retention policies, customer delivery, and performance under concurrent production traffic were outside this phase.

## Changed files

| Area | Files |
| --- | --- |
| Investigation | `backend/claimshield/investigation/{__init__,access,api,chat,language,records,simulation}.py` |
| Persistence and pipeline | `backend/claimshield/db.py`, `backend/migrations/versions/0007_investigation.py`, `backend/claimshield/pipeline/{extract,jobs,worker}.py`, `backend/claimshield/fraud/api.py` |
| API registration, intake and configuration | `backend/claimshield/{api,intake}.py`, `compose.yaml`, `.env.example` |
| Tests and evaluation | `backend/tests/test_investigation.py`, `backend/evaluation/investigation_smoke.py`, `docs/evaluation/phase5-{offline,provider,regression}.json` |
| Handoff | `docs/PHASE5.md`, `docs/WORKLOG.md`, `fixtures/phase5/investigation.json` |
