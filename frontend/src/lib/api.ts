// Server-side data access. Runs only on the Next.js server, never in the browser,
// so backend URLs and any future credentials stay server-side.
//
// BACKEND_URL unset  -> mock mode: reads the repository fixtures (read-only).
// BACKEND_URL set    -> live mode: calls Developer A's FastAPI backend.
import "server-only";

import { readFile } from "node:fs/promises";
import path from "node:path";

import type { ClaimSummary, EvidenceStore, FraudAssessment, InvestigationGraph } from "./types";

const BACKEND_URL = process.env.BACKEND_URL?.replace(/\/+$/, "") || null;
const REPO_ROOT = path.resolve(process.cwd(), "..");

// Shared fixtures maintained in the repository. Not copied, so they never drift.
interface MockClaim {
  label: string;
  evidence: string;
  fraud?: string;
  graph?: string;
}

const MOCK_CLAIMS: Record<string, MockClaim> = {
  "benchmark-development-second-request": {
    label: "Phase 3 investigation fixture (potential resubmission)",
    evidence: "fixtures/fraud/example-evidence.json",
    fraud: "fixtures/fraud/example-fraud.json",
    graph: "fixtures/fraud/example-graph.json",
  },
  "CS-PHASE1": { label: "Phase 1 shared fixture", evidence: "fixtures/phase1-store.json" },
  "CS-MOCK-01": { label: "Unreadable photo fixture", evidence: "fixtures/evidence-store.json" },
  "CLM-DEMO-001": { label: "Organizer sample store", evidence: "data/sample-claim/expected-evidence-store.json" },
};

const CLAIM_ID = /^[A-Za-z0-9_-]{1,128}$/;

export type Fetched<T> =
  | { ok: true; data: T }
  | { ok: false; reason: "not_found" | "pending" | "unavailable" | "invalid" | "not_assessed" };

export function dataMode(): "mock" | "live" {
  return BACKEND_URL ? "live" : "mock";
}

export async function listClaims(): Promise<ClaimSummary[]> {
  if (BACKEND_URL) return []; // GET /api/v1/claims is not available yet
  return Object.entries(MOCK_CLAIMS).map(([claim_id, { label }]) => ({ claim_id, label, origin: "mock" }));
}

async function readMock<T>(file: string): Promise<T> {
  return JSON.parse(await readFile(path.join(REPO_ROOT, file), "utf-8")) as T;
}

async function fetchLive<T>(claimId: string, resource: string): Promise<Fetched<T>> {
  try {
    const res = await fetch(`${BACKEND_URL}/api/v1/claims/${encodeURIComponent(claimId)}/${resource}`, {
      cache: "no-store",
    });
    if (res.status === 404) {
      const body = await res.json().catch(() => ({}));
      return { ok: false, reason: body?.detail === "evidence_pending" ? "pending" : "not_found" };
    }
    if (!res.ok) return { ok: false, reason: "unavailable" };
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return { ok: false, reason: "unavailable" };
  }
}

async function get<T>(claimId: string, resource: "evidence" | "fraud" | "graph"): Promise<Fetched<T>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (BACKEND_URL) return fetchLive<T>(claimId, resource);
  const mock = MOCK_CLAIMS[claimId];
  if (!mock) return { ok: false, reason: "not_found" };
  const file = mock[resource];
  if (!file) return { ok: false, reason: "not_assessed" };
  return { ok: true, data: await readMock<T>(file) };
}

export const getEvidenceStore = (id: string) => get<EvidenceStore>(id, "evidence");
export const getFraudAssessment = (id: string) => get<FraudAssessment>(id, "fraud");
export const getInvestigationGraph = (id: string) => get<InvestigationGraph>(id, "graph");
