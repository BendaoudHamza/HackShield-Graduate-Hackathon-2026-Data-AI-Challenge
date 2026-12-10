/** Thin typed client of the VeriClaim API. The UI never computes a decision itself. */

import type {
  CaseInfo,
  ClaimResult,
  ClaimRunResponse,
  EvalReport,
  Health,
  PolicyInfo,
  ReportInfo,
  StoredRun,
} from "./types";

/** Base URL of the backend (`VITE_API_URL` in the root `.env`). */
export const API_URL: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://127.0.0.1:8000";

/** An HTTP error with the backend's message, and the body when it carries a result (422). */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly body?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function messageOf(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => (d as { msg?: string }).msg ?? "").join("; ");
  }
  if (status === 0) return "API injoignable : vérifiez que le backend tourne.";
  return `Erreur HTTP ${status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(0, messageOf(null, 0));
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, messageOf(body, response.status), body);
  return body as T;
}

export const api = {
  health: () => request<Health>("/health"),
  cases: () => request<CaseInfo[]>("/cases"),
  policies: () => request<PolicyInfo[]>("/policies"),
  runCase: (claimId: string) =>
    request<ClaimRunResponse>(`/cases/${encodeURIComponent(claimId)}/run`, { method: "POST" }),
  claims: () => request<StoredRun[]>("/claims"),
  claim: (claimId: string) => request<ClaimResult>(`/claims/${encodeURIComponent(claimId)}`),
  submitClaim: (claim: Record<string, unknown>, files: File[]) => {
    const form = new FormData();
    form.append("claim", JSON.stringify(claim));
    files.forEach((file) => form.append("files", file));
    return request<ClaimRunResponse>("/claims", { method: "POST", body: form });
  },
  reports: () => request<ReportInfo[]>("/evaluation/reports"),
  report: (name: string) => request<EvalReport>(`/evaluation/reports/${encodeURIComponent(name)}`),
};
