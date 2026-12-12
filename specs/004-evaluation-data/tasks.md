# Tasks: 004 Evaluation data

- [x] T001 doc_testset: optional dates, total, zone, plate on french_estimate and constat; seed-7 documents unchanged (AC11)
- [x] T002 mock_data: MockCase, writers (drawing, dark/small photo, PDF, scan, phone photo, text), write_set, determinism test (AC2)
- [x] T003 Scenarios: perturbation and edge groups, each label written by hand from the plan's table
- [x] T004 Scenarios: document, injection, contradiction and photo groups; extend the photo README's pinned download list
- [x] T005 Tests: sizes, groups, no shared bytes, no decision-code import, every claim loads (AC3-AC5)
- [x] T006 Stand-in document reader; dev perturbation, edge and injection cases pass with stand-ins (AC6)
- [x] T007 evaluate.py: run_set, the measures, the result files; test_evaluate.py on hand-made results
- [x] T008 `python -m vericlaim mock` and `eval` (database guard AC9, fixed today, --without documents|images AC10)
- [x] T009 Generate and commit data/mock-dataset (dev, holdout) and its README
- [x] T010 Run eval on dev with the real models (AC7); look at the failures, note them in verify.md
- [x] T010a Fix the five failures the dev set found (agreed 11 Dec, E5, E12); rerun dev
- [ ] T011 Run eval on holdout once (AC8); results/eval-holdout.json; the numbers on the progress page
- [ ] T012 Full suite, ruff, AC1; README section; verify.md
