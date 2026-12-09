// Server-side data access. Runs only on the Next.js server, never in the browser,
// so backend URLs and any future credentials stay server-side.
//
// BACKEND_URL unset  -> mock mode: reads the repository fixtures (read-only).
// BACKEND_URL set    -> live mode: calls Developer A's FastAPI backend.
// INVESTIGATOR_TOKEN -> optional bearer credential (docs/PHASE5.md). Required by the
//                       backend once INVESTIGATOR_GRANTS_JSON is configured. Server-only:
//                       it is never sent to the browser, put in links or logged.
import "server-only";

import { readFile } from "node:fs/promises";
import path from "node:path";

import { dispositionOf, type ReviewInput } from "./review";
import type { ScenarioBody } from "./simulator";
import type { ProcessingEvent } from "./timeline";
import type {
  Analytics,
  AuditEvent,
  ChatLanguage,
  ChatResponse,
  ChatTurn,
  ClaimSummary,
  CounterfactualResult,
  CustomerLetter,
  Decision,
  DecisionVersion,
  EvidenceStore,
  FraudAssessment,
  InvestigationGraph,
  QueueItem,
  ReviewState,
} from "./types";

const BACKEND_URL = process.env.BACKEND_URL?.replace(/\/+$/, "") || null;
const TOKEN = process.env.INVESTIGATOR_TOKEN?.trim() || null;
const REPO_ROOT = path.resolve(process.cwd(), "..");

// Shared fixtures maintained in the repository. Not copied, so they never drift.
interface MockClaim {
  label: string;
  evidence?: string;
  decision?: string; // fixtures/phase4/processing.json shape: { process, events, decision }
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
  "CLM-SYN-001": { label: "Phase 4 recorded decision (synthetic collision)", decision: "fixtures/phase4/processing.json" },
};
const MOCK_QUEUE = "fixtures/phase5/investigation.json";
const MOCK_ANALYTICS = "fixtures/phase6/analytics.json";

const CLAIM_ID = /^[A-Za-z0-9_-]{1,128}$/;

export type Fetched<T> =
  | { ok: true; data: T }
  | { ok: false; reason: "not_found" | "pending" | "unavailable" | "invalid" | "not_assessed" | "forbidden" };

export function dataMode(): "mock" | "live" {
  return BACKEND_URL ? "live" : "mock";
}

function headers(extra?: Record<string, string>): Record<string, string> {
  return { Accept: "application/json", ...(TOKEN ? { Authorization: `Bearer ${TOKEN}` } : {}), ...extra };
}

async function fetchJson<T>(urlPath: string): Promise<Fetched<T>> {
  try {
    const res = await fetch(`${BACKEND_URL}${urlPath}`, { cache: "no-store", headers: headers() });
    if (res.status === 404) {
      const body = await res.json().catch(() => ({}));
      return { ok: false, reason: body?.detail === "evidence_pending" ? "pending" : "not_found" };
    }
    if (res.status === 401 || res.status === 403) return { ok: false, reason: "forbidden" };
    if (!res.ok) return { ok: false, reason: "unavailable" };
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return { ok: false, reason: "unavailable" };
  }
}

export async function listClaims(): Promise<ClaimSummary[]> {
  if (BACKEND_URL) {
    const res = await fetchJson<ClaimSummary[]>("/api/v1/claims?limit=200");
    return res.ok ? res.data : [];
  }
  return Object.entries(MOCK_CLAIMS).map(([claim_id, { label }]) => ({ claim_id, label, origin: "mock" }));
}

async function readMock<T>(file: string): Promise<T> {
  return JSON.parse(await readFile(path.join(REPO_ROOT, file), "utf-8")) as T;
}

const claimPath = (claimId: string, resource: string) =>
  `/api/v1/claims/${encodeURIComponent(claimId)}/${resource}`;

async function get<T>(claimId: string, resource: "evidence" | "fraud" | "graph"): Promise<Fetched<T>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (BACKEND_URL) return fetchJson<T>(claimPath(claimId, resource));
  const mock = MOCK_CLAIMS[claimId];
  if (!mock) return { ok: false, reason: "not_found" };
  const file = mock[resource];
  if (!file) return { ok: false, reason: mock.evidence ? "not_assessed" : "not_found" };
  return { ok: true, data: await readMock<T>(file) };
}

export const getEvidenceStore = (id: string) => get<EvidenceStore>(id, "evidence");
export const getFraudAssessment = (id: string) => get<FraudAssessment>(id, "fraud");
export const getInvestigationGraph = (id: string) => get<InvestigationGraph>(id, "graph");

// Mock mode has only the recorded automated decision (version 1), so the review
// state is that decision with the disposition the backend would derive from it.
async function mockVersion(claimId: string): Promise<{ version: DecisionVersion; decision: Decision } | null> {
  const file = MOCK_CLAIMS[claimId]?.decision;
  if (!file) return null;
  const recorded = await readMock<{ process: { job_id: string }; events: { at: string }[]; decision: Decision }>(file);
  if (recorded.decision.claim_id !== claimId) return null;
  return {
    decision: recorded.decision,
    version: {
      claim_id: claimId,
      version: 1,
      evidence_version: 1,
      job_id: recorded.process.job_id,
      actor: null,
      action: "automated",
      at: recorded.events.at(-1)?.at ?? null,
      detail: null,
    },
  };
}

export async function getReview(claimId: string): Promise<Fetched<ReviewState>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (BACKEND_URL) return fetchJson<ReviewState>(claimPath(claimId, "review"));
  const mock = await mockVersion(claimId);
  if (!mock) return { ok: false, reason: MOCK_CLAIMS[claimId] ? "not_assessed" : "not_found" };
  const disposition = dispositionOf("automated", mock.decision);
  return {
    ok: true,
    data: {
      ...mock.version,
      disposition,
      automated_recommendation: mock.decision,
      eligible_amount_eur: disposition === "covered" ? mock.decision.financials.eligible_amount_eur : null,
    },
  };
}

export async function getHistory(claimId: string): Promise<Fetched<DecisionVersion[]>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (BACKEND_URL) return fetchJson<DecisionVersion[]>(claimPath(claimId, "history"));
  const mock = await mockVersion(claimId);
  return mock ? { ok: true, data: [mock.version] } : { ok: false, reason: "not_assessed" };
}

// The exact evidence packet a decision version was made from. Review citations are
// resolved against this packet, not against the latest evidence store.
export async function getVersionEvidence(claimId: string, version: number): Promise<Fetched<EvidenceStore>> {
  if (!CLAIM_ID.test(claimId) || !Number.isInteger(version) || version < 1) return { ok: false, reason: "invalid" };
  if (!BACKEND_URL) return { ok: false, reason: "not_assessed" };
  const res = await fetchJson<{ store: EvidenceStore }>(claimPath(claimId, `history/${version}/evidence`));
  return res.ok ? { ok: true, data: res.data.store } : res;
}

// Live: claims this investigator may review. Mock: the recorded Phase 5 queue example.
export async function getReviewQueue(): Promise<Fetched<QueueItem[]>> {
  if (BACKEND_URL) return fetchJson<QueueItem[]>("/api/v1/reviews/queue");
  const recorded = await readMock<{ queue: QueueItem[] }>(MOCK_QUEUE);
  return { ok: true, data: recorded.queue };
}

export function isMockClaim(claimId: string): boolean {
  return !BACKEND_URL && claimId in MOCK_CLAIMS;
}

export type ReviewResult = { ok: true; data: DecisionVersion } | { ok: false; reason: string };

export async function submitReview(claimId: string, input: ReviewInput): Promise<ReviewResult> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (!BACKEND_URL) return { ok: false, reason: "read_only" };
  try {
    const res = await fetch(`${BACKEND_URL}${claimPath(claimId, "review")}`, {
      method: "POST",
      cache: "no-store",
      headers: headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(input),
    });
    if (res.status === 201) return { ok: true, data: (await res.json()) as DecisionVersion };
    const body = await res.json().catch(() => ({}));
    // FastAPI reports our HTTPException reasons as a string and schema errors as a list.
    const reason = typeof body?.detail === "string" ? body.detail : res.status === 422 ? "schema_invalid" : "unavailable";
    return { ok: false, reason };
  } catch {
    return { ok: false, reason: "unavailable" };
  }
}

export type AnalyticsResult =
  | { ok: true; data: Analytics; traceId: string | null; scope: string | null }
  | { ok: false; reason: "invalid" | "forbidden" | "unavailable" | "not_found" | "not_assessed"; traceId: string | null };

// GET /api/v1/analytics, optionally scoped to one claim. The backend filters it to
// the credential's claims. X-Trace-ID is kept so a failure can be reported.
export async function getAnalytics(claimId?: string): Promise<AnalyticsResult> {
  const scope = claimId?.trim() || null;
  if (scope && !CLAIM_ID.test(scope)) return { ok: false, reason: "invalid", traceId: null };
  if (!BACKEND_URL) {
    // The recorded fixture covers all four synthetic claims; it has no per-claim view.
    if (scope) return { ok: false, reason: "not_assessed", traceId: null };
    return { ok: true, data: await readMock<Analytics>(MOCK_ANALYTICS), traceId: null, scope: null };
  }
  try {
    const query = scope ? `?claim_id=${encodeURIComponent(scope)}` : "";
    const res = await fetch(`${BACKEND_URL}/api/v1/analytics${query}`, { cache: "no-store", headers: headers() });
    const traceId = res.headers.get("x-trace-id");
    if (res.status === 401 || res.status === 403) return { ok: false, reason: "forbidden", traceId };
    if (res.status === 404) return { ok: false, reason: "not_found", traceId };
    if (!res.ok) return { ok: false, reason: "unavailable", traceId };
    return { ok: true, data: (await res.json()) as Analytics, traceId, scope };
  } catch {
    return { ok: false, reason: "unavailable", traceId: null };
  }
}

// ---- Intake (POST /claims, /claims/{id}/attachments, /claims/{id}/process) ----
// These legacy intake routes require a global reviewer grant (docs/PHASE6.md).

export type Sent<T> = { ok: true; status: number; data: T } | { ok: false; reason: string };

async function send<T>(urlPath: string, body: BodyInit, json: boolean): Promise<Sent<T>> {
  if (!BACKEND_URL) return { ok: false, reason: "read_only" };
  try {
    const res = await fetch(`${BACKEND_URL}${urlPath}`, {
      method: "POST",
      cache: "no-store",
      headers: headers(json ? { "Content-Type": "application/json" } : undefined),
      body,
    });
    if (res.ok) return { ok: true, status: res.status, data: (await res.json()) as T };
    if (res.status === 401 || res.status === 403) return { ok: false, reason: "forbidden" };
    const detail = (await res.json().catch(() => ({})))?.detail;
    if (typeof detail === "string") return { ok: false, reason: detail };
    return { ok: false, reason: res.status === 422 ? "schema_invalid" : res.status >= 500 ? "unavailable" : `http_${res.status}` };
  } catch {
    return { ok: false, reason: "unavailable" };
  }
}

// A 200 means the ID already existed. The portal never adds files to an existing claim.
export async function createClaim(claimId: string | null): Promise<Sent<{ claim_id: string }>> {
  if (claimId !== null && !CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  const res = await send<{ claim_id: string }>("/api/v1/claims", JSON.stringify(claimId ? { claim_id: claimId } : {}), true);
  if (res.ok && res.status === 200) return { ok: false, reason: "claim_exists" };
  return res;
}

export interface UploadedAttachment {
  asset_id: string;
  filename: string;
  source_type: string;
  content_type: string;
  size_bytes: number;
}

export async function uploadAttachments(claimId: string, files: File[]): Promise<Sent<UploadedAttachment[]>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  const form = new FormData();
  for (const file of files) form.append("files", file, file.name);
  return send<UploadedAttachment[]>(claimPath(claimId, "attachments"), form, false);
}

export async function startProcessing(claimId: string): Promise<Sent<{ job_id: string; status: string }>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  return send<{ job_id: string; status: string }>(claimPath(claimId, "process"), "", false);
}

// ---- Processing timeline (GET /claims/{id}/events, Server-Sent Events) ----

export type EventStream =
  | { ok: true; body: ReadableStream<Uint8Array> }
  | { ok: false; status: number; reason: string };

export async function openEventStream(claimId: string, lastEventId: number, signal: AbortSignal): Promise<EventStream> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, status: 400, reason: "invalid" };
  if (!BACKEND_URL) return { ok: false, status: 404, reason: "read_only" };
  try {
    const res = await fetch(`${BACKEND_URL}${claimPath(claimId, "events")}`, {
      cache: "no-store",
      signal,
      headers: headers({ Accept: "text/event-stream", "Last-Event-ID": String(lastEventId) }),
    });
    if (res.ok && res.body) return { ok: true, body: res.body };
    if (res.status === 401 || res.status === 403) return { ok: false, status: 403, reason: "forbidden" };
    const detail = (await res.json().catch(() => ({})))?.detail;
    return { ok: false, status: res.status === 404 ? 404 : 502, reason: typeof detail === "string" ? detail : "unavailable" };
  } catch {
    return { ok: false, status: 502, reason: "unavailable" };
  }
}

// Mock mode: the recorded Phase 4 timeline, when the claim has one.
export async function getRecordedEvents(claimId: string): Promise<ProcessingEvent[] | null> {
  if (BACKEND_URL) return null;
  const file = MOCK_CLAIMS[claimId]?.decision;
  if (!file) return null;
  return (await readMock<{ events: ProcessingEvent[] }>(file)).events;
}

// ---- Investigator chat (POST/GET /claims/{id}/chat) ----

export async function getChat(claimId: string): Promise<Fetched<ChatTurn[]>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (BACKEND_URL) return fetchJson<ChatTurn[]>(claimPath(claimId, "chat"));
  // Mock mode: the recorded Phase 5 exchange, only for the claim it was recorded on.
  const recorded = await readMock<{ chat: { request: { question: string }; response: ChatResponse } }>(MOCK_QUEUE);
  if (recorded.chat.response.claim_id !== claimId || !MOCK_CLAIMS[claimId]) return { ok: false, reason: "not_assessed" };
  return { ok: true, data: [{ question: recorded.chat.request.question, response: recorded.chat.response }] };
}

export async function askChat(claimId: string, question: string, language: ChatLanguage | null): Promise<Sent<ChatResponse>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  return send<ChatResponse>(claimPath(claimId, "chat"), JSON.stringify(language ? { question, language } : { question }), true);
}

// ---- Coverage simulator (POST /claims/{id}/counterfactuals) ----

export async function simulate(claimId: string, body: ScenarioBody): Promise<Sent<CounterfactualResult>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  return send<CounterfactualResult>(claimPath(claimId, "counterfactuals"), JSON.stringify(body), true);
}

// Mock mode: the recorded Phase 5 simulation, for the claim it was recorded on.
export async function getRecordedSimulation(claimId: string): Promise<CounterfactualResult | null> {
  if (BACKEND_URL || !MOCK_CLAIMS[claimId]) return null;
  const recorded = await readMock<{ chat: { response: { claim_id: string } }; counterfactual: CounterfactualResult }>(MOCK_QUEUE);
  return recorded.chat.response.claim_id === claimId ? recorded.counterfactual : null;
}

// ---- Customer letter (GET /claims/{id}/letter) and additional evidence (POST /reprocess) ----

// Rendering a letter is audited by the backend, so it is fetched on request only.
export async function getLetter(claimId: string, language: ChatLanguage, version?: number): Promise<Fetched<CustomerLetter>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (BACKEND_URL) {
    const query = new URLSearchParams({ language, ...(version ? { version: String(version) } : {}) });
    return fetchJson<CustomerLetter>(`${claimPath(claimId, "letter")}?${query}`);
  }
  const recorded = await readMock<{ letter: CustomerLetter }>(MOCK_QUEUE);
  if (recorded.letter.claim_id !== claimId || recorded.letter.language !== language) return { ok: false, reason: "not_assessed" };
  return { ok: true, data: recorded.letter };
}

export interface ReprocessStarted {
  job_id: string;
  previous_version: number;
  status: string;
}

export async function reprocessClaim(claimId: string, expectedVersion: number, files: File[]): Promise<Sent<ReprocessStarted>> {
  if (!CLAIM_ID.test(claimId) || !Number.isInteger(expectedVersion) || expectedVersion < 1) return { ok: false, reason: "invalid" };
  const form = new FormData();
  form.append("expected_version", String(expectedVersion));
  for (const file of files) form.append("files", file, file.name);
  return send<ReprocessStarted>(claimPath(claimId, "reprocess"), form, false);
}

// ---- Audit trail (GET /claims/{id}/audit) ----

export async function getAudit(claimId: string): Promise<Fetched<AuditEvent[]>> {
  if (!CLAIM_ID.test(claimId)) return { ok: false, reason: "invalid" };
  if (!BACKEND_URL) return { ok: false, reason: "not_assessed" };
  return fetchJson<AuditEvent[]>(claimPath(claimId, "audit"));
}
