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

## Portal access

Start the full stack from the repository root with `docker compose up -d --build --wait`. Open http://localhost:3000 and sign in to the customer, investigator or management workspace. See [portal setup and credentials](../docs/PORTALS.md).

The browser sends authenticated same-origin requests under `/portal-api`. Staff server components forward the same session cookie to FastAPI. Every claim operation checks the current role and assignment. For host development, BACKEND_URL defaults to http://127.0.0.1:8000. Compose connects to the internal api service. To inspect the older read-only synthetic fixtures in the staff views, explicitly set CLAIMSHIELD_FIXTURES=1 in a host development checkout. The sign-in and role-specific portals still require the backend.

## Pages

- `/` displays the signed-in user's dashboard.
- `/review-queue` displays the staff member's review queue and claim register, with reference lookup and priority indicators.
- `/analytics`: operations dashboard from the session-scoped `GET /portal-api/analytics`, optionally scoped with `?claim_id=`. Headline tiles (processed claims, runs and failures, average and p95 processing time, open reviews), bars for automated decisions, routing, risk bands and daily first completions, a table of extraction receipts per modality, and a table of every Gemini attempt by agent or route with retries, failures, open circuits, reported tokens and estimated cost. A null or fully unpriced cost reads "Unknown", never $0. The backend's `X-Trace-ID` is shown so a failure can be reported. Mock mode shows the recorded fixture and has no per-claim view.
- `/claims/[id]`: investigator workspace with three tabs (`?tab=decision` or `?tab=graph` opens one directly).
  - **Evidence:** evidence is grouped by modality. Each item shows its confidence, normalized field and value, source file and locator (field, line or page), and the extraction method. When the agent supplies `source_text`, the original line is shown with the extracted part highlighted. Damage detections show their box inside the photo frame. Transcripts are shown in their original script (`dir="auto"` for Arabic).
  - **Risk panel:** renders `GET /fraud` as docs/PHASE3.md asks. A null score reads "Unassessed", a partial status is shown, and each indicator shows its severity, contribution, recommended action, cited evidence and earlier claims. It is labelled "not proof of fraud". Without an assessment, the snapshot's own `fraud` field is not shown, because it can hold a placeholder score.
  - **Decision & review:** the effective disposition and who set it, then the automated recommendation unchanged beside it: decision, route, confidence, completeness, financials, applicable clauses, missing documents, recommended actions, risk indicators and every cited evidence item with its text. The reviewer form submits approve, decline, request evidence or escalate with a justification and citations taken from the evidence packet of the displayed version, plus the documents to request. It sends the displayed version; on a 409 the page reloads to show the intervening action. Backend rejections (for example a decline without a policy clause) are shown in plain language and the reviewer's input is kept. Mock mode is read-only. The append-only version history is listed below the form.
  - **Investigation graph:** React Flow renders `GET /graph` with the backend positions. Node colours follow kind, potential duplicates are animated red and matches are violet. Selecting a node lists its data and links; selecting a link shows its `basis`. Unrelated links are dimmed.

## Layout

```text
src/lib/types.ts          EvidenceStore types (mirror of the shared contract)
src/lib/evidence.ts       Pure presentation helpers (unit-tested)
src/lib/graph.ts          Graph to React Flow mapping and selection (unit-tested)
src/lib/review.ts         Review input checks, disposition and messages (unit-tested)
src/lib/analytics.ts      Analytics bars, usage rows and number formatting (unit-tested)
src/lib/api.ts            Server-only data access, mock or live
src/app/claims/[id]/actions.ts  Server action that submits a review
src/components/evidence/  Evidence card, source highlight, confidence, damage box, consistency
src/components/investigation/  Risk assessment panel, evidence graph
src/components/decision/  Decision summary, reviewer form, version history
src/components/analytics/ Stat tile and single-series bar list
src/components/ui/        shadcn/ui primitives
```

## Known limitations

- Damage masks require a mask supplied by the extractor. The current producer supplies bounding boxes.
- The evaluation page presents archived synthetic benchmark results. Operational analytics are calculated from PostgreSQL.
- Live mode needs a published evidence snapshot. A claim without one shows "evidence not published yet".
- `vitest` stays on v4 because v5 requires Node 22. v4.1.12 already carries the fixed `@vitest/mocker` and no longer uses `tinypool`, so `npm audit` reports no vulnerabilities.
- The npm 9.2 shipped by Debian fails to resolve Vitest 4's peer dependencies (`Cannot read properties of null (reading 'edgesOut')`). Install with npm 10 or newer, for example `npx -y npm@10 install`.
