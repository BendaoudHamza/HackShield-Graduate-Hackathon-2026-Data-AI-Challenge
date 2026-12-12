# Tasks: 003 Decision

- [x] T001 form_agent: ev-form-attachment-<n>-reused from earlier claims with the same SHA-256 (test first)
- [x] T002 models.py: Fraud, Consistency, EvidenceStore, DecisionRecord
- [x] T003 Write failing tests test_fraud.py; implement fraud.py
- [x] T004 Write failing tests for consistency; implement consistency.py
- [x] T005 Write failing tests test_arbiter.py (each rule, first match wins, wording); implement arbiter.py
- [x] T006 Write failing tests test_citations.py; implement citations.py
- [x] T007 DecisionRow in db.py; orchestrator.py (build_store, decide_claim, run_claim, agent failures)
- [x] T008 Write test_four_cases.py and test_arbiter_blind.py on Postgres with fakes; make them pass (AC1, AC4)
- [x] T009 __main__.py: run and decide; test the command (AC2)
- [x] T010 API: run_after_submit, re-run then decide, reset, GET /admin/claims/{id}/decision, decision in rows (AC7, AC9)
- [x] T011 Front end: decision card, decision column, queues, fraud analyst home (AC10) (sbourziq1337: decision and review panels, stage card, queues by route, role chooser; e196669)
- [ ] T012 Full suite, ruff, eslint, build
- [x] T013 End to end with the real models on a fresh database: the four cases and a portal claim (AC11)
- [ ] T014 README, results/example-decision.json (done), verify.md
- [x] T015 Review actions: `reviews` table, `POST /admin/claims/{id}/reviews`, `waiting_for` for the queues (reviews.py, tests/test_reviews.py)
