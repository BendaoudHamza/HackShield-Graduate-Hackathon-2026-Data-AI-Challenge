// Server-side data access. Runs only on the Next.js server, never in the browser,
// so backend URLs and any future credentials stay server-side.
//
// BACKEND_URL unset  -> mock mode: reads the repository fixtures (read-only).
// BACKEND_URL set    -> live mode: calls Developer A's FastAPI backend.
import "server-only";

import { readFile } from "node:fs/promises";
import path from "node:path";

import type { ClaimSummary, EvidenceStore } from "./types";

const BACKEND_URL = process.env.BACKEND_URL?.replace(/\/+$/, "") || null;
const REPO_ROOT = path.resolve(process.cwd(), "..");

// Shared fixtures maintained in the repository. Not copied, so they never drift.
const MOCK_STORES: Record<string, { file: string; label: string }> = {
  "CS-PHASE1": { file: "fixtures/phase1-store.json", label: "Phase 1 shared fixture" },
  "CS-MOCK-01": { file: "fixtures/evidence-store.json", label: "Unreadable photo fixture" },
  "CLM-DEMO-001": {
    file: "data/sample-claim/expected-evidence-store.json",
    label: "Organizer sample store",
  },
};

const CLAIM_ID = /^[A-Za-z0-9_-]{1,128}$/;

export type Fetched<T> =
  | { ok: true; data: T }
  | { ok: false; reason: "not_found" | "pending" | "unavailable" | "invalid" };

export function dataMode(): "mock" | "live" {
  return BACKEND_URL ? "live" : "mock";
}

export async function listClaims(): Promise<ClaimSummary[]> {
  if (BACKEND_URL) return []; // GET /api/v1/claims is not available yet
  return Object.entries(MOCK_STORES).map(([claim_id, { label }]) => ({
    claim_id,
    label,
    origin: "mock",
  }));
}

export async function getEvidenceStore(claimId: string): Promise<Fetched<EvidenceStore>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };

  if (!BACKEND_URL) {
    const mock = MOCK_STORES[claimId];
    if (!mock) return { ok: false, reason: "not_found" };
    const raw = await readFile(path.join(REPO_ROOT, mock.file), "utf-8");
    return { ok: true, data: JSON.parse(raw) as EvidenceStore };
  }

  try {
    const res = await fetch(`${BACKEND_URL}/api/v1/claims/${encodeURIComponent(claimId)}/evidence`, {
      cache: "no-store",
    });
    if (res.status === 404) {
      const body = await res.json().catch(() => ({}));
      return { ok: false, reason: body?.detail === "evidence_pending" ? "pending" : "not_found" };
    }
    if (!res.ok) return { ok: false, reason: "unavailable" };
    return { ok: true, data: (await res.json()) as EvidenceStore };
  } catch {
    return { ok: false, reason: "unavailable" };
  }
}
