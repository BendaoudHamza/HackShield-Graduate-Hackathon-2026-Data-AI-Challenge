import type { components } from "./schema";

export type Schemas = components["schemas"];
export type ClaimSummary = Schemas["ClaimSummary"];
export type ClaimDetail = Schemas["ClaimDetail"];
export type ClaimState = Schemas["ClaimState"];
export type Evidence = Schemas["Evidence"];
export type EvidenceStore = Schemas["EvidenceStore"];
export type AgentResult = Schemas["AgentResult"];
export type AgentEvent = Schemas["AgentEvent"];
export type DecisionResult = Schemas["DecisionResult"];
export type ReviewQueueItem = Schemas["ReviewQueueItem"];
export type ReviewRecord = Schemas["ReviewRecord"];
export type FraudSignal = Schemas["FraudSignal"];
export type AllowedAttachment = Schemas["AllowedAttachment"];
export type EvidenceRelation = Schemas["EvidenceRelation"];
export type FraudAssessmentResponse = Schemas["FraudAssessmentResponse"];
export type ContractClause = Schemas["ContractClause"];
export type AgentEventType = Schemas["AgentEventType"];

/**
 * Why a call did not return data. The UI shows each case differently and never
 * replaces missing data with invented values.
 *  - offline:          the backend cannot be reached
 *  - core_missing:     only the multimodal dev server runs; the decision API is not started
 *  - not_implemented:  HTTP 501, the route exists in the contract but is not built yet
 *  - not_found:        404 (unknown claim, or route absent on this server)
 *  - rejected:         4xx validation/security refusal (message from the server)
 *  - server:           5xx
 */
export type ApiErrorKind = "offline" | "core_missing" | "not_implemented" | "not_found" | "rejected" | "server";

export class ApiError extends Error {
  constructor(
    public kind: ApiErrorKind,
    public status: number | null,
    message: string,
  ) {
    super(message);
  }
}

async function readDetail(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
    if (Array.isArray(body?.detail)) return body.detail.map((d: { msg?: string }) => d.msg).join(" ; ");
  } catch {
    /* body is not JSON */
  }
  return res.statusText || `HTTP ${res.status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, { ...init, cache: "no-store" });
  } catch {
    throw new ApiError("offline", null, "Le serveur VeriClaim est injoignable.");
  }
  if (res.ok) return (await res.json()) as T;
  const detail = await readDetail(res);
  // The dev proxy answers 500 with ECONNREFUSED when the backend is down.
  if (res.status === 500 && /ECONNREFUSED|socket hang up|fetch failed/i.test(detail)) {
    throw new ApiError("offline", res.status, "Le serveur VeriClaim est injoignable.");
  }
  if (res.status === 503 && res.headers.get("x-vericlaim-service") === "multimodal-dev") {
    throw new ApiError("core_missing", 503, detail);
  }
  if (res.status === 501) throw new ApiError("not_implemented", 501, detail);
  if (res.status === 404) throw new ApiError("not_found", 404, detail);
  if (res.status >= 500) throw new ApiError("server", res.status, detail);
  throw new ApiError("rejected", res.status, detail);
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => request<Schemas["HealthResponse"]>("/health"),
  listClaims: () => request<ClaimSummary[]>("/claims"),
  getClaim: (id: string) => request<ClaimDetail>(`/claims/${encodeURIComponent(id)}`),
  createClaim: (body: Schemas["CreateClaimRequest"]) =>
    request<Schemas["ClaimAcceptedResponse"]>("/claims", json(body)),
  allowedAttachments: () => request<AllowedAttachment[]>("/attachments/allowed"),
  uploadAttachment: (id: string, file: File) =>
    request<Schemas["ClaimAcceptedResponse"]>(`/claims/${encodeURIComponent(id)}/attachments`, {
      method: "POST",
      headers: { "content-type": "application/octet-stream", "x-filename": file.name },
      body: file,
    }),
  process: (id: string) =>
    request<Schemas["ProcessClaimResponse"]>(`/claims/${encodeURIComponent(id)}/process`, { method: "POST" }),
  status: (id: string) => request<Schemas["ClaimStatusResponse"]>(`/claims/${encodeURIComponent(id)}/status`),
  evidence: (id: string) => request<EvidenceStore>(`/claims/${encodeURIComponent(id)}/evidence`),
  events: (id: string) => request<AgentEvent[]>(`/claims/${encodeURIComponent(id)}/events`),
  results: (id: string) => request<AgentResult[]>(`/claims/${encodeURIComponent(id)}/results`),
  relations: (id: string) => request<EvidenceRelation[]>(`/claims/${encodeURIComponent(id)}/relations`),
  fraudAssessment: (id: string) => request<FraudAssessmentResponse>(`/claims/${encodeURIComponent(id)}/fraud-assessment`),
  clauses: (id: string) => request<ContractClause[]>(`/claims/${encodeURIComponent(id)}/clauses`),
  decision: (id: string) => request<DecisionResult>(`/claims/${encodeURIComponent(id)}/decision`),
  fraudSignals: (id: string) => request<FraudSignal[]>(`/claims/${encodeURIComponent(id)}/fraud-signals`),
  letter: (id: string) => request<Schemas["LetterDraft"]>(`/claims/${encodeURIComponent(id)}/letter`),
  evaluation: () => request<Schemas["EvaluationMetricsResponse"]>("/evaluation/metrics"),
  pendingReviews: () => request<ReviewQueueItem[]>("/reviews/pending"),
  reviewHistory: () => request<ReviewRecord[]>("/reviews/history"),
  submitDecision: (id: string, body: Schemas["HumanDecisionRequest"]) =>
    request<ReviewRecord>(`/reviews/${encodeURIComponent(id)}/decision`, json(body)),
  requestDocuments: (id: string, body: Schemas["DocumentRequest"]) =>
    request<ReviewRecord>(`/reviews/${encodeURIComponent(id)}/request-documents`, json(body)),
};

/* ---- multimodal analysis routes (backend/multimodal/router.py) ---------------- */

export type MultimodalAgentName = "vision" | "document" | "audio";

export interface MultimodalCapabilities {
  openai_vision: boolean;
  openai_document: boolean;
  vision_model: string | null;
  document_model: string | null;
  vlm_votes: number;
  rapidocr: boolean;
  openai_audio?: boolean;
  audio_model?: string | null;
  max_upload_bytes: number;
  accepted: Record<MultimodalAgentName, string[]>;
}

export interface AnalyzeResponse {
  result: AgentResult;
  artifacts: Record<string, unknown>;
  preview_png_base64: string | null;
  detected_kind: string;
  filename: string;
}

export const multimodal = {
  capabilities: () => request<MultimodalCapabilities>("/multimodal/capabilities"),
  analyze: (agent: MultimodalAgentName, file: File) =>
    request<AnalyzeResponse>(`/multimodal/analyze/${agent}`, {
      method: "POST",
      headers: { "content-type": "application/octet-stream", "x-filename": file.name },
      body: file,
    }),
};

export interface CaseMeasure {
  claim_id: string;
  run: "deterministic" | "openai";
  evidence_count: number;
  agents: Record<string, string>;
  latency_ms: number;
  llm_model: string | null;
  measured_at: string;
}

export interface OcrSummary {
  pages: number;
  cer_mean: number;
  cer_no_space_mean: number;
  wer_mean: number;
  field_accuracy: Record<"document_reference" | "estimate_date" | "total_ttc" | "vehicle", number>;
  all_fields_ok_rate: number;
  latency_ms_mean: number;
  latency_ms_p95: number;
  llm_calls: number;
  cost_usd_total: number | null;
}

export interface OcrBenchmark {
  engine: string;
  corpus: { seed: number; documents: number; pages: number; synthetic: boolean; personal_data: boolean };
  overall: OcrSummary;
  by_degradation: Record<string, { cer_no_space_mean: number; all_fields_ok_rate: number; latency_ms_mean: number }>;
}

export interface VisionFinding {
  claim_id: string;
  image: string;
  method: string | null;
  zone_raw: string | null;
  vote: string | null;
  confidence: number;
}

export interface VehideBoxScores {
  tp: number;
  precision: number;
  recall: number;
  f1: number;
  mean_iou_matched: number;
}

/** Summary of the VehiDE photo benchmark (results/multimodal/vehide_eval_test.json, aggregates only). */
export interface VehideSummary {
  benchmark: string;
  split: string;
  images: number;
  protocol: string;
  seed: number;
  model: string;
  votes: number;
  wall_time_s: number;
  workers: number;
  notes: string[];
  summary: {
    images: number;
    gt_instances: number;
    pred_boxes: number;
    image_damage_recall: number;
    iou50: VehideBoxScores;
    iou30: VehideBoxScores;
    ap50: number;
    type_accuracy_strict: number;
    type_accuracy_tolerant: number;
    type_confusion: Record<string, Record<string, number>>;
    latency_ms_mean: number;
    latency_ms_p95: number;
    llm_calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    cost_usd_total: number | null;
    errors: Record<string, number>;
  };
}

export interface Measurements {
  source: string;
  cases: CaseMeasure[];
  ocr_benchmark: Partial<Record<"tuning" | "heldout", OcrBenchmark>>;
  vision_findings: VisionFinding[];
  vehide?: VehideSummary | null;
  vlm_stability: {
    model?: string;
    single_call_runs?: Record<string, { calls: number; answered: number; damage_detected: number; mean_latency_s: number | null; mean_tokens: number | null }>;
  } | null;
}

export const measurements = () => request<Measurements>("/multimodal/measurements");

/** Identity under which the Next.js server records review actions (the token stays on the server). */
export interface ReviewIdentity {
  reviewer_id: string;
  configured: boolean;
}
export async function reviewIdentity(): Promise<ReviewIdentity> {
  const res = await fetch("/api/review/identity", { cache: "no-store" });
  if (!res.ok) throw new ApiError("server", res.status, "Identité de revue indisponible");
  return (await res.json()) as ReviewIdentity;
}
