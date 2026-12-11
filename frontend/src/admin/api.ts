// Calls to the admin API (/admin, see backend/src/vericlaim/admin_api.py) and to the existing claim routes.

import { API_URL } from "@/portal/api";

import { savedRole } from "./role";

export interface LastRun {
  status: "ok" | "error";
  evidence_count: number;
  ran_at: string;
}

/** The latest decision of a claim, as the claims list returns it (null before the arbiter ran). */
export interface DecisionSummary {
  decision: "covered" | "not_covered" | "undetermined" | string;
  route: "automatic" | "human_review" | "fraud_review" | string;
  fraud_risk: "low" | "medium" | "high" | "unknown" | string;
  rule: number;
  decided_at: string;
}

export interface ClaimRow {
  claim_id: string;
  policy_id: string | null;
  incident_date: string | null;
  incident_type: string | null;
  estimated_amount_eur: number | null;
  status: string;
  error_state: string | null;
  missing_documents: string[];
  file_count: number;
  evidence_count: number;
  last_runs: Record<string, LastRun>;
  decision: DecisionSummary | null;
  created_at: string;
}

export interface AdminFile {
  path: string;
  stored: boolean;
  detected_type: string | null;
  content_type: string | null;
  quality: string | null;
  note: string | null;
  size_bytes: number | null;
}

export interface Policy {
  policy_id: string;
  product: string | null;
  effective_from: string;
  effective_to: string;
  coverage: string[];
  deductible_eur: number;
  contract_version: number;
  claim_count: number;
}

export interface Claim {
  claim_id: string;
  policy_id: string | null;
  incident_date: string | null;
  incident_type: string | null;
  incident_location: string | null;
  description: string | null;
  estimated_amount_eur: number | null;
  reported_by: string | null;
  status: string;
  error_state: string | null;
  validation_errors: { field: string; message: string }[];
  missing_documents: string[];
  files: AdminFile[];
  policy: Policy | null;
  created_at: string;
}

export interface Evidence {
  evidence_id: string;
  source_type: string;
  source_ref: string | null;
  claim: string;
  confidence: number;
  attributes: Record<string, unknown>;
}

export interface AgentRun {
  agent: string;
  status: "ok" | "error";
  model: string | null;
  evidence_count: number;
  errors: string[];
  seconds: number | null;
  ran_at: string;
}

export interface DocumentRead {
  path: string;
  status: string;
  error: string | null;
  declared_type: string | null;
  document_type: string | null;
  document_date: string | null;
  incident_date: string | null;
  reference: string | null;
  issuer: string | null;
  vehicle_plate: string | null;
  damage_zone: string | null;
  damaged_parts: string[];
  total_excl_tax: number | null;
  vat: number | null;
  total_incl_tax: number | null;
  currency: string | null;
  rules_agree: boolean | null;
  confidence: number;
  failed_checks: string[];
  seconds: number;
  model: string;
}

export interface ContractVersion {
  version: number;
  title: string;
  source_name: string;
  clause_count: number;
  policy_count: number;
  created_at: string;
}

export interface Clause {
  clause_id: string;
  title: string;
  text: string;
  position: number;
}

export interface AgentFigures {
  agent: string;
  runs: number;
  ok: number;
  error: number;
  mean_seconds: number | null;
  last_run: string | null;
  last_errors: string[];
}

export interface Operations {
  agents: AgentFigures[];
  claims_by_status: Record<string, number>;
}

export interface NewPolicy {
  policy_id: string;
  product: string | null;
  effective_from: string;
  effective_to: string;
  coverage: string[];
  deductible_eur: number;
  contract_version: number | null;
}

/** Send a request with the chosen role, and read the JSON answer; an error answer throws the API's message. */
async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const role = savedRole();
  if (role) headers.set("X-VeriClaim-Role", role);
  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    const message = typeof detail === "string" ? detail
      : Array.isArray(detail) ? detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ")
      : `Server error (${response.status})`;
    throw new Error(message || `Server error (${response.status})`);
  }
  return (await response.json()) as T;
}

const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: body === undefined ? undefined : { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const listClaims = (status?: string) =>
  call<ClaimRow[]>(`/admin/claims${status ? `?status=${encodeURIComponent(status)}` : ""}`);
export const getClaim = (id: string) => call<Claim>(`/admin/claims/${encodeURIComponent(id)}`);
export const getEvidences = (id: string) =>
  call<{ claim_id: string; evidences: Evidence[]; runs: AgentRun[] }>(`/claims/${encodeURIComponent(id)}/evidences`);
export const getDocuments = (id: string) => call<DocumentRead[]>(`/claims/${encodeURIComponent(id)}/documents`);
export type RerunAgent = "image" | "document" | "side";
export const rerunAgent = (id: string, agent: RerunAgent) =>
  call<{ status: string }>(`/admin/claims/${encodeURIComponent(id)}/rerun?agent=${agent}`, post());
export const listPolicies = () => call<Policy[]>("/admin/policies");
export const addPolicy = (policy: NewPolicy) => call<Policy>("/admin/policies", post(policy));
export const listContracts = () => call<ContractVersion[]>("/admin/contracts");
export const getContract = (version: number) => call<Clause[]>(`/admin/contracts/${version}`);
export const getOperations = () => call<Operations>("/admin/operations");
export const resetDemo = () => call<{ claims: string[] }>("/admin/reset-demo", post());

/** Upload a Markdown contract; it becomes the next version. */
export function uploadContract(file: File) {
  const body = new FormData();
  body.append("file", file, file.name);
  return call<ContractVersion>("/admin/contracts", { method: "POST", body });
}

/** The address of one file of a claim, for <img> and links. */
export function fileUrl(claimId: string, path: string) {
  return `${API_URL}/admin/claims/${encodeURIComponent(claimId)}/files?path=${encodeURIComponent(path)}`;
}
