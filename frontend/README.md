# ClaimShield AI frontend

Next.js 15 (App Router), TypeScript, Tailwind CSS 4 and shadcn/ui. Requires Node 20 or newer.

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
| unset | Mock | Repository fixtures: `fixtures/fraud/example-*.json` (evidence, fraud, graph), `fixtures/phase1-store.json`, `fixtures/evidence-store.json`, `data/sample-claim/expected-evidence-store.json` |
| `http://localhost:8000` | Live | `GET /api/v1/claims/{id}/evidence`, `/fraud` and `/graph` on the FastAPI backend |

The header badge shows the active mode. Mock mode reads the shared fixtures in place, so they cannot drift from the backend's copies. The risk scores in these fixtures are sample data, not model output.

## Pages

- `/`: claim list (mock mode) and an open-by-ID form. The backend has no claim list endpoint yet.
- `/claims/[id]`: investigator workspace with two tabs (`?tab=graph` opens the graph directly).
  - **Evidence:** evidence is grouped by modality. Each item shows its confidence, normalized field and value, source file and locator (field, line or page), and the extraction method. When the agent supplies `source_text`, the original line is shown with the extracted part highlighted. Damage detections show their box inside the photo frame. Transcripts are shown in their original script (`dir="auto"` for Arabic).
  - **Risk panel:** renders `GET /fraud` as docs/PHASE3.md asks. A null score reads "Unassessed", a partial status is shown, and each indicator shows its severity, contribution, recommended action, cited evidence and earlier claims. It is labelled "not proof of fraud". Without an assessment, the snapshot's own `fraud` field is not shown, because it can hold a placeholder score.
  - **Investigation graph:** React Flow renders `GET /graph` with the backend positions. Node colours follow kind, potential duplicates are animated red and matches are violet. Selecting a node lists its data and links; selecting a link shows its `basis`. Unrelated links are dimmed.

## Layout

```text
src/lib/types.ts          EvidenceStore types (mirror of the shared contract)
src/lib/evidence.ts       Pure presentation helpers (unit-tested)
src/lib/graph.ts          Graph to React Flow mapping and selection (unit-tested)
src/lib/api.ts            Server-only data access, mock or live
src/components/evidence/  Evidence card, source highlight, confidence, damage box, consistency
src/components/investigation/  Risk assessment panel, evidence graph
src/components/ui/        shadcn/ui primitives
```

## Known limitations

- Live mode needs a published evidence snapshot. A claim without one shows "evidence not published yet".
- `npm audit` reports a PostCSS advisory inside Next.js 15. The fix requires a major Next.js upgrade and is deferred.
- `vitest` is pinned to v3 because v4+ requires Node 22.
