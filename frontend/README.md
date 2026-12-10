# frontend

> Status: **implemented and tested**: 4 screens built from the Stitch mockups (`mockups/`), typed API client, 12 Vitest tests.

## Purpose

Web interface for the claim handler and the demo. It lets a user run the demo cases or submit a new claim with its files, follow the pipeline, and inspect the decision with its cited evidences, the EvidenceStore, each agent's status, the fraud signals and contradictions, the letter and the trace. A last screen shows the evaluation reports.

## Inputs/Outputs

- **Input**: user actions, and JSON from the backend API at `VITE_API_URL` (root `.env`, default `http://127.0.0.1:8000`).
- **Output**: rendered pages. The UI computes **no** decision, route or amount (D51).

| Route | Screen (mockup) | API calls |
|---|---|---|
| `/` | Dashboard: KPIs, demo cases with "Lancer l'analyse", recent claims table | `GET /claims`, `GET /cases`, `POST /cases/{id}/run` |
| `/nouveau` | New claim: form, dropzone (10 files, 10 MB each), pipeline progress, result or `invalid_input` banner | `GET /policies`, `POST /claims` |
| `/dossiers/:claimId` | Claim detail: summary card, review banner, 6 tabs (Décision, Preuves, Agents, Fraude & cohérence, Lettre, Trace) | `GET /claims/{id}` |
| `/evaluation` | Evaluation: report picker (blind run first), KPIs, route confusion matrix, fraud-score histogram, per-perturbation and per-case tables | `GET /evaluation/reports`, `GET /evaluation/reports/{name}` |

The header shows the LLM mode and the API status from `GET /health`.

## How it works

| Path | Content |
|---|---|
| `src/api/types.ts` | TypeScript mirror of the backend Pydantic models (keep in sync) |
| `src/api/client.ts` | `api.*` functions over `fetch`; `ApiError(status, message, body)`; status `0` = backend unreachable; a 422 keeps its body (the rejected `ClaimRunResponse`) |
| `src/lib/format.ts` | French formats (`1 550 EUR`, `92,5 %`, dates), labels of the backend codes, error-state tooltips, guardrail labels, the 10 agents with their evidence prefixes, trace totals |
| `src/lib/useAsync.ts` | load-on-mount hook with `data / error / loading / reload` |
| `src/components/ui.tsx` | design-system pieces: badges (decision, route, risk, error state), evidence and clause chips, card, banner, tabs, fraud gauge (0.3 / 0.6 thresholds), KPI tile |
| `src/components/Header.tsx`, `StepList.tsx` | top bar; trace steps with status, latency, fallback |
| `src/pages/*.tsx`, `src/pages/claim/*Tab.tsx` | the 4 screens and the 6 detail tabs |
| `src/index.css` | Tailwind 4 `@theme` with the AXA tokens (colors, radius, Inter / Source Code Pro) from `mockups/vericlaim_axa_design_system.md` |
| `mockups/` | the Stitch HTML mockups and design-system notes (reference only, not served) |

Stack: React 19, react-router 7, Vite 8, Tailwind CSS 4, TypeScript (strict, `noUncheckedIndexedAccess`), Vitest + Testing Library.

## Design choices

- The UI only displays the API's output, so it can never contradict the stored audit trail (D51).
- AXA palette and tokens defined once in `@theme`; no shadows or gradients, 8 px grid, tabular numbers, as in the design system (D50).
- Review routes are shown in a neutral tone with "Un signal n'est pas une preuve de fraude (clause C-04)" (D53).
- Hovering an evidence chip in a statement shows the fact it cites, so every sentence of the decision can be checked in one move.
- The progress list shown while a claim runs is indicative; the real statuses come from the returned trace (D52).
- The evaluation screen opens on the frozen blind run (D54).
- The root `.env` is shared with the backend (`envDir: ".."`); only `VITE_*` variables reach the browser, so the API key never does.

## Error handling

| Situation | Display |
|---|---|
| backend down | "API hors ligne" in the header, "API injoignable…" box with "Réessayer" on each page |
| claim rejected at intake (422) | red banner listing the intake errors; the run is still stored and can be opened |
| unknown claim (404) | message and a link back to the list |
| result not stored (`stored: false`) | warning under the result |
| error states (`low_quality`, `extraction_failed`…) | red chips with a plain-language tooltip, in the list, the summary card and the agents tab |
| file over 10 MB or more than 10 files | refused in the dropzone before upload (the backend checks again: 413) |

## How to run/test

Start the backend first (`cd backend; uvicorn vericlaim.api.main:app --reload`), then:

```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173
npm test             # Vitest: format, badges, API client errors
npm run typecheck
npm run build        # production bundle in dist/
```

Demo path: Dossiers → "Lancer l'analyse" on CLM-SYN-001 (covered, 1 550 EUR), 003 (fraud review), 002 (human review), 004 (not covered) → Évaluation.

## Limitations

- No authentication; local prototype.
- Desktop-first layout (≥ 1280 px); tables scroll horizontally on small screens.
- The pipeline runs inside the HTTP request, so the progress list is not live step-by-step.
- New claims use the synthetic format (`policy_id` looked up in `policies.json`); the sample format with an embedded policy is API-only.
- Material Symbols and fonts load from Google Fonts: offline, icons fall back to their text names.
