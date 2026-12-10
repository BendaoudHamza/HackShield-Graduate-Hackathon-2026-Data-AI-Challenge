# Checklist de rendu

Filled in by team **Exit code**: Yassir Drissi and Mustapha Hamdaoui Alaoui. Branch
`BRANCH_ExitCode` on the organizers' fork. The organizers' items are kept as written; each one is
followed by where it is in the repository.

- **Run it (one command, after `pip install -r requirements.txt` in a Python 3.11 venv):**
  `python -m vericlaim serve` opens the web app on http://127.0.0.1:8000.
  `python -m vericlaim run-all` runs the 4 synthetic cases (4/4). Details: [docs/TEAM_README.md](docs/TEAM_README.md#quick-start).
- Report: docs/VeriClaim_Report_ExitCode.pdf
- Final tag: v2.0-final

## A remettre

- [x] depot lisible avec instructions d'installation ;
  → [docs/TEAM_README.md](docs/TEAM_README.md#quick-start) (Windows and macOS/Linux), [docs/run.md](docs/run.md) (every command, voice, LLM, CPU/GPU), [docs/install-gpu.md](docs/install-gpu.md) (GPU, training only), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (one container, Azure Container Apps)
- [x] prototype executable sur au moins un dossier complet ;
  → `python -m vericlaim run --claim data/sample-claim/claim.json` and `python -m vericlaim run-all` (4/4 synthetic cases, [results/synthetic_results.json](results/synthetic_results.json)); per-claim outputs in `results/<claim_id>/` (`decision.json`, `evidence-store.json`, `letter.md`, `trace.json`), for example [results/CLM-SYN-003/](results/CLM-SYN-003/); web app `python -m vericlaim serve` ([web/](web/), [api/](api/)); Streamlit fallback [app/streamlit_app.py](app/streamlit_app.py)
- [x] schema ou contrat de l'EvidenceStore ;
  → [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json), Pydantic models in [vericlaim/models.py](vericlaim/models.py), validation in [vericlaim/evidence.py](vericlaim/evidence.py); example [results/CLM-SYN-001/evidence-store.json](results/CLM-SYN-001/evidence-store.json)
- [x] au moins une decision avec citations verifiables ;
  → [results/example-decision.json](results/example-decision.json) (CLM-SYN-001, covered, 12 citations, every one in the EvidenceStore or the contract); validator [vericlaim/validator.py](vericlaim/validator.py); invalid-citation rate 0.0% and citations supporting the conclusion 100% ([results/metrics.md](results/metrics.md)); traceability proofs: [docs/DEFENCE.md §2–3](docs/DEFENCE.md#2-how-do-you-prevent-the-arbiter-from-using-a-raw-file), [tests/test_blind_arbiter.py](tests/test_blind_arbiter.py), [tests/test_traceability.py](tests/test_traceability.py), [tests/test_validator.py](tests/test_validator.py)
- [x] score de fraude et explication des signaux ;
  → [vericlaim/fraud.py](vericlaim/fraud.py), weights and thresholds in [docs/TEAM_README.md](docs/TEAM_README.md#decision-rules); example [results/CLM-SYN-003/decision.json](results/CLM-SYN-003/decision.json) (score 0.85, fraud review, 3 named risk indicators with evidence IDs, no accusation)
- [x] cas d'erreur ou de revue humaine ;
  → CLM-SYN-002 (missing evidence, human review, C-03), PHO-003 (photo missing, `invalid_input`), sample claim (unknown policy period); 116/116 perturbations end in a usable, explained state ([results/metrics.md](results/metrics.md#perturbations-explains-its-failure-and-keeps-a-usable-state)); a failing or timed-out agent becomes an error state ([tests/test_parallel.py](tests/test_parallel.py)); live "Degrade this claim" tiles in the web app's Technical audit
- [x] evaluation avec protocole et chiffres ;
  → protocol [docs/eval-protocol.md](docs/eval-protocol.md), log [docs/eval-log.md](docs/eval-log.md), results [results/metrics.md](results/metrics.md) and [results/metrics.json](results/metrics.json) (hidden v2, never tuned on: 100% all fields; first honest number frozen in [results/eval_v1/metrics.md](results/eval_v1/metrics.md): 95.7%); vision [models/README.md](models/README.md) and [results/vision/](results/vision/) (3 detectors on the same test split); voice [results/audio/metrics.json](results/audio/metrics.json); tests [tests/](tests/) (597, `python -m pytest`)
- [x] limites, cout, latence et risques ;
  → [docs/TEAM_README.md](docs/TEAM_README.md#limits) (limits), [docs/TEAM_README.md](docs/TEAM_README.md#latency-and-cost) (latency, 0 EUR API cost, sequential vs parallel), [docs/ETHICS.md](docs/ETHICS.md) (risks, biases), [docs/DEFENCE.md](docs/DEFENCE.md#5-what-did-you-measure-and-which-errors-remain-unmeasured) (unmeasured errors)
- [ ] presentation de 5 a 8 minutes ;
  → given at the defence; the report (docs/VeriClaim_Report_ExitCode.pdf) is added with the final submission
- [x] aucune donnee personnelle ni secret dans le depot.
  → synthetic data only (claims, hidden splits, text-to-speech voice clips), VehiDE images never committed, plate stamp blurred in every displayed or written photo, no `.env` / `kaggle.json`: [docs/privacy.md](docs/privacy.md), [docs/ETHICS.md](docs/ETHICS.md#3-privacy); licences of every dependency, model and dataset: [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)

## Format de demonstration

The main demo is the web app: `python -m vericlaim serve`, then "Audit technique" / "Technical audit"
in the space switcher (top right). Its sections follow this order (the Streamlit app, `python -m
streamlit run app/streamlit_app.py`, stays as a fallback with the same order):

1. Presenter le dossier entrant. → "1. Incoming claim" (form fields, attachments, raw JSON)
2. Montrer les sorties des specialistes. → "2. Specialist outputs" (the 5 agents: form, document, image, policy, audio; method, status, timing, evidences) and the trace timeline in section 9 (the agents run in parallel)
3. Montrer l'EvidenceStore et les identifiants de preuves. → "3. EvidenceStore" (table of `ev-*` IDs with "Cited" tags, schema badge)
4. Afficher la decision, les citations et le score de fraude. → "4. Consistency and fraud score", "5. Decision" (clickable citations: evidence row highlight, clause text), "6. Citation validator"
5. Executer un cas degrade et expliquer le comportement attendu. → "Degrade this claim" tiles (drop an attachment, shift the date, corrupt the estimate, inflate the amount), each with its expected behaviour and the obtained result, run on a temporary copy

Also shown: "7. Blind arbiter proof" (button), "8. Explanation writer" (template and optional LLM
side by side) and "9. Draft letter and trace". The Client space (claim form, chat assistant, voice,
"Mon dossier"; FR/EN, phone-ready) and the Claims handler space show the same claims as a
policyholder and a handler would see them (no fraud wording for clients; risk indicators with "not
proof of fraud" and a reasoned, logged action for handlers).

## Questions de soutenance

All five are answered, each with the code or test that proves it, in [docs/DEFENCE.md](docs/DEFENCE.md):

- Quelle partie est deterministe et quelle partie est probabiliste ? → [DEFENCE.md §1](docs/DEFENCE.md#1-which-part-is-deterministic-and-which-is-probabilistic)
- Comment empechez-vous l'arbitre d'utiliser une piece brute ? → [DEFENCE.md §2](docs/DEFENCE.md#2-how-do-you-prevent-the-arbiter-from-using-a-raw-file)
- Comment detectez-vous une citation inventee ? → [DEFENCE.md §3](docs/DEFENCE.md#3-how-do-you-detect-an-invented-citation)
- Quels cas doivent obligatoirement etre transmis a un humain ? → [DEFENCE.md §4](docs/DEFENCE.md#4-which-cases-must-go-to-a-human)
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ? → [DEFENCE.md §5](docs/DEFENCE.md#5-what-did-you-measure-and-which-errors-remain-unmeasured)

## Niveau "Avance" (BRIEF.md) and where each item is implemented

| BRIEF.md "Avance" item | Where |
|---|---|
| Chaine multimodale | Form, document (txt/PDF estimate), image (YOLO11s on photos, SVG reader on illustrations), policy and audio (faster-whisper voice statement) agents write one EvidenceStore; cross-source checks in [vericlaim/facts.py](vericlaim/facts.py) and [vericlaim/consistency.py](vericlaim/consistency.py). Agents: [vericlaim/agents/](vericlaim/agents/) |
| Orchestration parallele | [vericlaim/orchestrator.py](vericlaim/orchestrator.py) `run_agents`: the 5 agents in a thread pool, per-agent timeout, fixed merge order; identical to a sequential run on every evaluation claim ([tests/test_parallel.py](tests/test_parallel.py)); timeline in the audit trace; latency in [docs/eval-log.md](docs/eval-log.md) |
| Arbitre aveugle aux pieces brutes | [vericlaim/arbiter.py](vericlaim/arbiter.py) `decide(store, clauses)`; [tests/test_blind_arbiter.py](tests/test_blind_arbiter.py) (import check, no file access, same decision with raw files deleted); live proof in the audit page (`POST /api/blind-proof`) |
| Portail de revue | Web app, Claims handler space: queue, claim page, Approve / Override / Request documents with a required reason, audit log ([web/src/pages/HandlerQueue.tsx](web/src/pages/HandlerQueue.tsx), [web/src/pages/HandlerClaim.tsx](web/src/pages/HandlerClaim.tsx), [api/main.py](api/main.py)); Client space for the policyholder |
| Tableau de bord d'evaluation | Web app, Technical audit, Evaluation page ([web/src/pages/Evaluation.tsx](web/src/pages/Evaluation.tsx), from `results/metrics.json`); [results/metrics.md](results/metrics.md) and [results/figures/](results/figures/) |

## Other organizer requirements

| Requirement | Where |
|---|---|
| Branch `BRANCH_<SquadName>` on the organizers' fork, never push to `main` (organizer email) | `BRANCH_ExitCode` |
| `results/example-decision.json` ([RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md)) | [results/example-decision.json](results/example-decision.json): claim id, decision, route, fraud risk and score, cited evidence, confidence |
| The 4 minimum test cases (SYN-001 covered + deductible, SYN-002 human review, SYN-003 fraud review without accusation, SYN-004 not covered citing the exclusion) | [tests/test_cases.py](tests/test_cases.py); 4/4 in [results/synthetic_results.json](results/synthetic_results.json) (SYN-004 cites C-02) |
| Metrics to report: decision and routing, fraud, extraction and evidence, operations | [results/metrics.md](results/metrics.md) |
| Code to show (schema, validator, orchestrator, fraud score, tests) | [docs/DEFENCE.md](docs/DEFENCE.md#code-to-show), with file paths and line ranges |
| Dataset licences and citations | [docs/TEAM_README.md](docs/TEAM_README.md#datasets-and-licences), [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| Models and services used | [docs/TEAM_README.md](docs/TEAM_README.md#models-and-services), [models/README.md](models/README.md) |
| Deployment | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [deploy/](deploy/) (container, Azure Container Apps script) |

## Known limits (short)

- Labels of the hidden splits come from templates written against the same contract the rules implement: 100% shows the rules match the specification, not that they generalise to real claims.
- The detector is weak on subtle damage (AP50 0.27–0.31 on cracks, dents, scratches; PHO-002's small scratch is missed) and its false-alarm rate on undamaged cars is not measured.
- Estimate zone extraction is 43.8% on hidden v2 (decisions unaffected there); French and English only; no OCR of scans.
- No claim history: fraud indicators come from within one claim.
- Voice is tested on 4 clean synthetic clips only; Whisper `small` on CPU raises a false amount difference on 2 of them (human review only, never fraud review).
- Parallel agents do not shorten these claims (one agent dominates each run).
- Full list: [docs/TEAM_README.md](docs/TEAM_README.md#limits).
