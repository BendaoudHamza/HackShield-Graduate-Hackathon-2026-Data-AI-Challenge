# Verify: 002 Admin workspace, phase A

11 Dec 2026, branch `makers`, on top of 4e59063 (backend); checked on a MacBook (M1 Pro), Postgres 16 in Docker,
Ollama 0.40.21 with NuExtract3.

| # | Check | Result | Proof |
|---|---|---|---|
| 1 | Four cases match expected-results.json | not yet applicable | `tests/test_four_cases.py` arrives with the arbiter (phase B); phase A sets no decision |
| 2 | Perturbations pass | partly | an unreadable or too-small photo stays visible with its quality note and its records (claim CLM-WEB-31E9A3F4, screenshot below); the perturbation generator does not exist yet |
| 3 | No invented citation survives | not yet applicable | no citation is produced in phase A |
| 4 | Arbiter is blind to raw files | unchanged | the workspace is never an arbiter input; no arbiter yet |
| 5 | Every DecisionRecord validates | not yet applicable | no DecisionRecord in phase A |
| 6 | Every acceptance criterion is met | yes | table below |
| 7 | Contract checklist ticked | yes | `spec.md`, "Contract checks" |
| 8 | Metrics did not drop on dev | not yet applicable | no `run_eval.py` yet |
| 9 | Nothing secret or heavy is staged | yes | `git status`: no `.env`, weights, photos or `data/manual-tests/` |

## Acceptance criteria

| AC | Proof |
|---|---|
| AC1 existing suite passes | `uv run pytest -m "not model"`: 126 passed; `-m model` (NuExtract3 in Ollama): 3 passed |
| AC2 version 1 loaded once | `test_clauses.py::test_version_1_is_loaded_with_the_dataset_and_only_once`, `test_the_synthetic_contract_has_five_clauses_with_their_exact_text` |
| AC3 splitter refuses bad contracts | `test_a_contract_without_clauses_is_refused`, `test_a_repeated_clause_id_is_refused`, `test_a_clause_without_text_is_refused` |
| AC4 contract upload | `test_admin_api.py::test_uploading_a_contract_makes_the_next_version`, `test_uploading_something_that_is_not_a_contract_is_refused`; in the browser: version 2 stored and shown, same file refused with "this file is already version 2" |
| AC5 add a policy | `test_admin_adds_a_policy_that_the_portal_finds_at_once`, `test_adding_a_policy_is_refused_when_it_is_wrong`, `test_only_the_admin_adds_a_policy`; in the browser: POL-DEMO-0042 added and listed, the same id refused with the API's reason |
| AC6 claims list | `test_claims_list_shows_every_claim_with_its_step_1_result`, `test_claims_list_can_be_filtered_by_status` |
| AC7 claim detail | `test_claim_detail_has_the_form_the_files_and_the_policy` |
| AC8 files, sandboxed | `test_a_file_is_served_with_its_bytes_and_the_safety_headers`, `test_a_file_of_another_claim_is_not_served` |
| AC9 re-run | `test_admin_reruns_the_image_agent_on_one_claim`, `test_rerun_is_refused_for_an_unknown_agent_a_claim_or_a_role`; in the browser: the new image run appeared without reloading |
| AC10 operations | `test_operations_counts_runs_failures_and_time_per_agent` |
| AC11 reset | `test_reset_demo_goes_back_to_the_four_synthetic_claims` (the agents replaced by a recorder; not clicked in the browser, to keep the demo data) |
| AC12 seen in the browser | screenshots of `/admin` (3 role buttons), the claims list, two claim pages (a dent on the right fender at 0.92; two cracks on the front bumper on low-quality photos), policies, general conditions, operations; Claims handler and Fraud analyst see their own menu and no Admin buttons; no console error except the two expected 409 refusals |
| AC13 front end checks | `npx eslint src`: no problem; `npm run build`: compiled, every `/admin` route built |

## Not measured, open

- The reset was only tested through the API test, not clicked against a database with portal claims.
- Phone width was not checked: the workspace is built for a desk screen (the menu hides under 768 px).
- Two demo claims show contradictions the consistency check will have to catch: CLM-WEB-3E9D1299 (estimate dated
  17 Nov, damage "avant gauche"; customer says 24 Nov, photo shows the right fender) and CLM-WEB-31E9A3F4 (estimate
  "arrière gauche", photos show the front bumper).
- Lint: 4 warnings remain in files this feature did not touch (`api.py` SIM105 in `send_claim`, `intake.py` C901 x2,
  `load_data.py` E501).
