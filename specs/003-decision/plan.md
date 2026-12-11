# Plan: 003 Decision

## Modules (backend/src/vericlaim/)

| File | What | Database |
|---|---|---|
| `agents/form_agent.py` | + `ev-form-attachment-<n>-reused` from the earlier claims passed in by `store.run_form_agent` | no |
| `models.py` | `Fraud`, `Consistency`, `EvidenceStore`, `DecisionRecord` (Pydantic, plan section 3) | no |
| `fraud.py` | `assess_fraud(evidences) -> Fraud` | no |
| `consistency.py` | `audit_consistency(evidences) -> Consistency` | no |
| `arbiter.py` | `decide(store, clause_ids, contract_version) -> DecisionRecord`, the 7 rules | no |
| `citations.py` | `unknown_citations(record, store, clause_ids)`, `checked(record, store, clause_ids)` | no |
| `orchestrator.py` | `build_store`, `decide_claim`, `run_claim`, `run_after_submit`, the shared models and the lock | yes |
| `db.py` | `DecisionRow` (table `decisions`, append-only) | yes |
| `__main__.py` | `python -m vericlaim run <dataset>` and `python -m vericlaim decide` | yes |

`arbiter`, `fraud`, `consistency` and `citations` import nothing from the database or the file system: the blind
test proves it by making every read under `data/` fail.

## Flow for one claim

```text
claims + attachment_files ──(saved: form_agent)──> ev-form-*, ev-missing-*, ev-policy-*
                          ──(received only)─────> image agent  -> ev-image-*
                                                  document agent -> ev-pdf-*
evidences ─> assess_fraud + audit_consistency ─> EvidenceStore ─> decide ─> checked ─> decisions row
```

## Wiring

- `api.send_claim`: the background task becomes `orchestrator.run_after_submit` (image agent if
  `analyse_on_submit`, documents if `extract_on_submit`, then the decision when either ran).
- `admin_api`: re-runs decide again; reset runs `run_claim` on every claim; `GET /admin/claims/{id}/decision`;
  claims rows carry the latest decision. `image_models()` and the lock move to `orchestrator`.
- Front end: `DecisionCard` on the claim page, a decision column and the queues (All, Human review, Fraud review,
  Automatic) in the claims list; the fraud analyst starts on Fraud review.

## Tests

`test_fraud.py`, `test_arbiter.py` (rules on hand-built stores), `test_citations.py`, `test_arbiter_blind.py`,
`test_four_cases.py` (Postgres, fake detector, fake document model that answers the sample estimate),
`test_orchestrator.py` (portal claim to decision, a crashing agent, the command line).
