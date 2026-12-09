# ClaimShield AI frontend

Next.js 16 (App Router, Turbopack), TypeScript, Tailwind CSS 4 and shadcn/ui. Requires Node 20 or newer.

```sh
cd frontend
npm install
npm run dev          # http://localhost:3000
npm test             # unit tests (vitest)
npm run typecheck
npm run lint
npm run build
```

## Data modes

All data access goes through `src/lib/api.ts`, which runs only on the Next.js server. The browser never calls the backend directly, and secrets never reach it.

| `BACKEND_URL` | Mode | Source |
| --- | --- | --- |
| unset | Mock | Repository fixtures: `fixtures/fraud/example-*.json` (evidence, fraud, graph), `fixtures/phase1-store.json`, `fixtures/evidence-store.json`, `data/sample-claim/expected-evidence-store.json`, `fixtures/phase4/processing.json` (decision), `fixtures/phase5/investigation.json` (review queue), `fixtures/phase6/analytics.json` (analytics) |
| `http://localhost:8000` | Live | `GET /api/v1/claims`, `/claims/{id}/evidence`, `/fraud`, `/graph`, `/review`, `/history`, `/history/{version}/evidence`, `GET /reviews/queue`, `GET /analytics` and `POST /claims/{id}/review` on the FastAPI backend |

When the backend has investigator grants (`INVESTIGATOR_GRANTS_JSON`, see docs/PHASE5.md), set `INVESTIGATOR_TOKEN` in the frontend server environment. `lib/api.ts` sends it as a bearer token from the server only; it never appears in the page, links or the browser bundle. Since Phase 6 the backend requires grants on every business route: without the token, pages show "access denied" (401/403) or "unavailable" (503 when grants are not configured).

The header badge shows the active mode. Mock mode reads the shared fixtures in place, so they cannot drift from the backend's copies. The risk scores in these fixtures are sample data, not model output.

## Pages

- `/`: review queue (high priority first), claim list (fixtures in mock mode, `GET /api/v1/claims` in live mode) and an open-by-ID form.
- `/intake`: new-claim portal (live mode). The declaration (policy number, incident date and type, description in its original language, optional location, amount and claim ID) becomes a `claim.json` in the layout the form agent reads. Photos, a repair estimate and recordings are attached, and a voice declaration can be recorded in the browser (WebM, Ogg or MP4, up to 2 minutes). A server action creates the claim, uploads every file in one request and starts processing, then opens the claim. Limits mirror the backend (8 MB per file, 32 MB per request, accepted types), which validates everything again. An existing claim ID is refused so files never join someone else's claim. If a later step fails, the message names the claim that was created.
- `/claims/[id]/report`: printable investigation report (linked as "Report" on the claim page). Disposition, automated recommendation with financials and actions, risk indicators ("not proof of fraud"), every evidence item of the decision version's packet with source, statement, confidence, location and method, the decision history and the audit trail (live mode). "Print or save as PDF" uses the browser, which renders Arabic and other scripts correctly; A4 print CSS hides the site header and buttons, keeps short sections together and lets long tables break between rows. Marked internal: it contains risk indicators and reviewer notes.
- `/analytics`: operations dashboard from `GET /api/v1/analytics`, optionally scoped with `?claim_id=`. Headline tiles (processed claims, runs and failures, average and p95 processing time, open reviews), bars for automated decisions, routing, risk bands and daily first completions, a table of extraction receipts per modality, and a table of every Gemini attempt by agent or route with retries, failures, open circuits, reported tokens and estimated cost. A null or fully unpriced cost reads "Unknown", never $0. The backend's `X-Trace-ID` is shown so a failure can be reported. Mock mode shows the recorded fixture and has no per-claim view.
- `/claims/[id]`: investigator workspace with four tabs (`?tab=timeline`, `?tab=decision` or `?tab=graph` opens one directly).
  - **Processing:** live timeline of the processing job. The browser reads `/api/claims/{id}/events`, a same-origin route handler that streams the backend's Server-Sent Events with the server-side credential. Stages are shown with their duration, every extraction receipt with its file, modality, status, attempts and errors, and the progress bar follows the worker. The client parses the stream itself (named events, CRLF, chunk boundaries), reconnects with `Last-Event-ID` after a drop, shows only the latest run after a retry or new evidence, and refreshes the other tabs when a run ends while the page is open. A claim whose evidence is still pending opens on this tab instead of an error. Mock mode shows the recorded Phase 4 run of CLM-SYN-001.
  - **Evidence:** evidence is grouped by modality. Each item shows its confidence, normalized field and value, source file and locator (field, line or page), and the extraction method. When the agent supplies `source_text`, the original line is shown with the extracted part highlighted. Damage detections show their box inside the photo frame. Transcripts are shown in their original script (`dir="auto"` for Arabic).
  - **Risk panel:** renders `GET /fraud` as docs/PHASE3.md asks. A null score reads "Unassessed", a partial status is shown, and each indicator shows its severity, contribution, recommended action, cited evidence and earlier claims. It is labelled "not proof of fraud". Without an assessment, the snapshot's own `fraud` field is not shown, because it can hold a placeholder score.
  - **Decision & review:** the effective disposition and who set it, then the automated recommendation unchanged beside it: decision, route, confidence, completeness, financials, applicable clauses, missing documents, recommended actions, risk indicators and every cited evidence item with its text. The reviewer form submits approve, decline, request evidence or escalate with a justification and citations taken from the evidence packet of the displayed version, plus the documents to request. It sends the displayed version; on a 409 the page reloads to show the intervening action. Backend rejections (for example a decline without a policy clause) are shown in plain language and the reviewer's input is kept. Mock mode is read-only. The append-only version history is listed below the form. Below the recommendation, the **coverage simulator** calls `POST /claims/{id}/counterfactuals` with only the changed inputs (incident date or type, repair amount, deductible, evidence completeness). Each change can be linked to evidence of the right source type from the version packet to mark it verified; the backend refuses a link whose evidence states another value, and unlinked changes are labelled assumptions. The result compares recorded and hypothetical coverage, route, clauses and every amount with its change, lists what still blocks automatic settlement, and states that it changes nothing and authorizes no settlement. Mock mode shows the recorded Phase 5 simulation. The side column also holds the **customer letter** (`GET /claims/{id}/letter`, rendered on request in English, French or Arabic because each rendering is audited; shown right to left for Arabic, with copy and `.txt` download; nothing is sent) and **add evidence** (`POST /claims/{id}/reprocess` with the displayed version and new files, then the Processing tab follows the new run; a stale version is refused).
  - **Ask:** investigator chat on `POST/GET /api/v1/claims/{id}/chat` through a server action. Questions in English, French or Arabic (or detected); answers are server-authored text rendered as plain text (`dir="rtl"` for Arabic), with the cited sources, clause quotations in the contract's language, the generation mode (offline router, Gemini, fallback, rejected) and the decision version. Abstentions are labelled "No supported answer". Follow-up suggestions are one click. The investigator's own history is reloaded from the backend. Mock mode shows the recorded Phase 5 exchange read-only.
  - **Investigation graph:** React Flow renders `GET /graph` with the backend positions. Node colours follow kind, potential duplicates are animated red and matches are violet. Selecting a node lists its data and links; selecting a link shows its `basis`. Unrelated links are dimmed.

## Layout

```text
src/lib/types.ts          EvidenceStore types (mirror of the shared contract)
src/lib/evidence.ts       Pure presentation helpers (unit-tested)
src/lib/graph.ts          Graph to React Flow mapping and selection (unit-tested)
src/lib/review.ts         Review input checks, disposition and messages (unit-tested)
src/lib/analytics.ts      Analytics bars, usage rows and number formatting (unit-tested)
src/lib/intake.ts         Intake field and file checks, claim form layout (unit-tested)
src/lib/timeline.ts       SSE parser, event merge and timeline summary (unit-tested)
src/lib/chat.ts           Chat language, mode, abstention and clause helpers (unit-tested)
src/lib/simulator.ts      Scenario building, verification options, amount comparison (unit-tested)
src/lib/letter.ts         Letter languages, categories, file name and errors (unit-tested)
src/lib/report.ts         Report evidence rows and audit summaries (unit-tested)
src/app/api/claims/[id]/events/route.ts  Same-origin SSE proxy that adds the credential
src/app/intake/actions.ts Server action: create claim, upload files, start processing
src/lib/api.ts            Server-only data access, mock or live
src/app/claims/[id]/actions.ts  Server action that submits a review
src/components/evidence/  Evidence card, source highlight, confidence, damage box, consistency
src/components/investigation/  Risk assessment panel, evidence graph, chat panel
src/components/decision/  Decision summary, reviewer form, version history, coverage simulator, customer letter, add evidence
src/components/analytics/ Stat tile and single-series bar list
src/components/intake/    Intake form and browser voice recorder
src/components/timeline/  Processing timeline
src/components/report/    Print button
src/components/ui/        shadcn/ui primitives
```

## Known limitations

- One server-side investigator credential serves every user of the frontend. There is no sign-in yet, so the reviewer identity recorded by the backend is that credential's name.

- Live mode needs a published evidence snapshot. A claim without one shows "evidence not published yet".
- `vitest` stays on v4 because v5 requires Node 22. v4.1.12 already carries the fixed `@vitest/mocker` and no longer uses `tinypool`, so `npm audit` reports no vulnerabilities.
- The npm 9.2 shipped by Debian fails to resolve Vitest 4's peer dependencies (`Cannot read properties of null (reading 'edgesOut')`). Install with npm 10 or newer, for example `npx -y npm@10 install`.
