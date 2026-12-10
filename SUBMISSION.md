# Checklist de rendu

Filled in by team **Exit code** (branch `BRANCH_ExitCode`). The organizers' items are kept as
written; each one is followed by where it is in the repository.

**Deadline: Thursday 10 Dec 2026, 23:59.**

## A remettre

- [x] depot lisible avec instructions d'installation ;
  → [docs/TEAM_README.md](docs/TEAM_README.md#quick-start) (Windows and macOS/Linux), [docs/run.md](docs/run.md), [docs/install-gpu.md](docs/install-gpu.md) (GPU, training only)
- [x] prototype executable sur au moins un dossier complet ;
  → `python -m vericlaim run --claim data/sample-claim/claim.json` and `python -m vericlaim run-all` (4/4 synthetic cases, [results/synthetic_results.json](results/synthetic_results.json)); outputs in `results/<claim_id>/`; demo app [app/streamlit_app.py](app/streamlit_app.py)
- [x] schema ou contrat de l'EvidenceStore ;
  → [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json), Pydantic models in [vericlaim/models.py](vericlaim/models.py), validation in [vericlaim/evidence.py](vericlaim/evidence.py); example [results/CLM-SYN-001/evidence-store.json](results/CLM-SYN-001/evidence-store.json)
- [x] au moins une decision avec citations verifiables ;
  → [results/example-decision.json](results/example-decision.json) (CLM-SYN-001, covered, 12 citations); validator [vericlaim/validator.py](vericlaim/validator.py); invalid-citation rate 0.0% ([results/metrics.md](results/metrics.md))
- [x] score de fraude et explication des signaux ;
  → [vericlaim/fraud.py](vericlaim/fraud.py), weights and thresholds in [docs/TEAM_README.md](docs/TEAM_README.md#decision-rules); example [results/CLM-SYN-003/decision.json](results/CLM-SYN-003/decision.json) (score 0.85, fraud review, 3 named risk indicators with evidence IDs)
- [x] cas d'erreur ou de revue humaine ;
  → CLM-SYN-002 (missing evidence, human review, C-03), PHO-003 (photo missing, `invalid_input`), sample claim (unknown policy period); 116/116 perturbations end in a usable, explained state ([results/metrics.md](results/metrics.md#perturbations-explains-its-failure-and-keeps-a-usable-state)); live "Degrade this claim" toggles in the demo
- [x] evaluation avec protocole et chiffres ;
  → protocol [docs/eval-protocol.md](docs/eval-protocol.md), log [docs/eval-log.md](docs/eval-log.md), results [results/metrics.md](results/metrics.md) and [results/metrics.json](results/metrics.json); vision [models/README.md](models/README.md) and [results/vision/](results/vision/)
- [x] limites, cout, latence et risques ;
  → [docs/TEAM_README.md](docs/TEAM_README.md#limits) (limits), [docs/TEAM_README.md](docs/TEAM_README.md#latency-and-cost) (latency, 0 EUR API cost), [docs/ETHICS.md](docs/ETHICS.md) (risks, biases), [docs/DEFENCE.md](docs/DEFENCE.md#5-what-did-you-measure-and-which-errors-remain-unmeasured) (unmeasured errors)
- [ ] presentation de 5 a 8 minutes ;
  → not stored in the repository (prepared separately for the defence)
- [x] aucune donnee personnelle ni secret dans le depot.
  → synthetic data only, VehiDE images never committed, plate stamp blurred in every displayed or written photo, no `.env` / `kaggle.json`: [docs/privacy.md](docs/privacy.md), [docs/ETHICS.md](docs/ETHICS.md#3-privacy)

## Format de demonstration

The main demo is the web app: `python -m vericlaim serve`, then "Technical audit" in the role
switcher. Its sections follow this order (the Streamlit app, `python -m streamlit run
app/streamlit_app.py`, stays as a fallback with the same order):

1. Presenter le dossier entrant. → "1. Incoming claim" (form fields, attachments, raw JSON)
2. Montrer les sorties des specialistes. → "2. Specialist outputs" (4 agents, method, status, timing, evidences)
3. Montrer l'EvidenceStore et les identifiants de preuves. → "3. EvidenceStore" (table of `ev-*` IDs with "Cited" tags, schema badge)
4. Afficher la decision, les citations et le score de fraude. → "4. Consistency and fraud score", "5. Decision" (clickable citations: evidence row highlight, clause text), "6. Citation validator"
5. Executer un cas degrade et expliquer le comportement attendu. → "Degrade this claim" toggles (drop an attachment, shift the date, corrupt the estimate, inflate the amount), each with its expected behaviour, run on a temporary copy

Also shown: "7. Blind arbiter proof" (button), "8. Explanation writer" (template and optional LLM
side by side) and "9. Draft letter and trace". The Client and Claims handler views show the same
claims as a policyholder and a handler would see them (no fraud wording for clients; risk
indicators with "not proof of fraud" and a reasoned, logged action for handlers).

## Questions de soutenance

All five are answered, each with the code or test that proves it, in [docs/DEFENCE.md](docs/DEFENCE.md):

- Quelle partie est deterministe et quelle partie est probabiliste ? → [DEFENCE.md §1](docs/DEFENCE.md#1-which-part-is-deterministic-and-which-is-probabilistic)
- Comment empechez-vous l'arbitre d'utiliser une piece brute ? → [DEFENCE.md §2](docs/DEFENCE.md#2-how-do-you-prevent-the-arbiter-from-using-a-raw-file)
- Comment detectez-vous une citation inventee ? → [DEFENCE.md §3](docs/DEFENCE.md#3-how-do-you-detect-an-invented-citation)
- Quels cas doivent obligatoirement etre transmis a un humain ? → [DEFENCE.md §4](docs/DEFENCE.md#4-which-cases-must-go-to-a-human)
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ? → [DEFENCE.md §5](docs/DEFENCE.md#5-what-did-you-measure-and-which-errors-remain-unmeasured)

## Other organizer requirements

| Requirement | Where |
|---|---|
| Branch `BRANCH_<SquadName>` on the organizers' fork, never push to `main` (organizer email) | `BRANCH_ExitCode` |
| `results/example-decision.json` ([RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md)) | [results/example-decision.json](results/example-decision.json) |
| The 4 minimum test cases (SYN-001 covered + deductible, SYN-002 human review, SYN-003 fraud review without accusation, SYN-004 not covered citing the exclusion) | [tests/test_cases.py](tests/test_cases.py); 4/4 in [results/synthetic_results.json](results/synthetic_results.json) (SYN-004 cites C-02) |
| Metrics to report: decision and routing, fraud, extraction and evidence, operations | [results/metrics.md](results/metrics.md) |
| Code to show (schema, validator, orchestrator, fraud score, tests) | [docs/DEFENCE.md](docs/DEFENCE.md#code-to-show), with file paths and line ranges |
| Dataset licences and citations | [docs/TEAM_README.md](docs/TEAM_README.md#datasets-and-licences) |
| Models and services used | [docs/TEAM_README.md](docs/TEAM_README.md#models-and-services), [models/README.md](models/README.md) |
