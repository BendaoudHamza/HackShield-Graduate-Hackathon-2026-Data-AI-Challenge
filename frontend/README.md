# frontend

> Status: placeholder. The app will be built from the team's mockups.

## Purpose

Web interface for the demo. It lets a user upload a claim, follow the pipeline, inspect the evidences, the fraud signals, the decision with clickable citations, the draft letter and the trace (latency, cost).

## Inputs/Outputs

- **Input**: user actions, and JSON from the backend API (`VITE_API_URL`, default `http://127.0.0.1:8000`).
- **Output**: rendered pages. No business logic lives here.

## How it works

React + Vite + TypeScript + Tailwind CSS. API types mirror the backend Pydantic schemas.

## Design choices

- The UI only displays. Every decision is computed and validated by the backend.
- The Vite dev server runs on port 5173, which is allowed by the backend default `CORS_ORIGINS`.

## Error handling

API errors and error states (`needs_human_review`, `citation_invalid`…) are shown explicitly and never hidden.

## How to run/test

Added with the frontend module (`npm install`, `npm run dev`).

## Limitations

No authentication. Desktop-first layout.
