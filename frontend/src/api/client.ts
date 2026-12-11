/**
 * Centralized typed HTTP client for the VeriClaim FastAPI backend.
 * Zero credentials or secrets are stored or transmitted by the frontend.
 */

import type {
  APIErrorResponse,
  ClaimRunRecord,
  DashboardSummaryResponse,
  FixtureListResponse,
  PolicyListResponse,
  RunExecutionOptions,
  RunListResponse,
  SystemStatusResponse,
} from "./types";

const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  return DEFAULT_API_BASE_URL;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly sourceRef: string | null;
  readonly isNetworkError: boolean;

  constructor(options: {
    message: string;
    status: number;
    errorCode: string;
    sourceRef?: string | null;
    isNetworkError?: boolean;
  }) {
    super(options.message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.errorCode = options.errorCode;
    this.sourceRef = options.sourceRef ?? null;
    this.isNetworkError = options.isNetworkError ?? false;
  }
}

function isApiErrorBody(value: unknown): value is APIErrorResponse {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const obj = value as Record<string, unknown>;
  return typeof obj.error_code === "string" && typeof obj.message === "string";
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiClientError({
      message: `Unable to reach VeriClaim API at ${getApiBaseUrl()}. Verify that the FastAPI server is running.`,
      status: 0,
      errorCode: "network_unavailable",
      isNetworkError: true,
    });
  }

  let parsed: unknown = null;
  const text = await response.text();
  if (text.trim()) {
    try {
      parsed = JSON.parse(text) as unknown;
    } catch {
      if (!response.ok) {
        throw new ApiClientError({
          message: `Backend returned HTTP ${response.status} with non-JSON response.`,
          status: response.status,
          errorCode: "invalid_response",
        });
      }
      throw new ApiClientError({
        message: "Backend returned malformed JSON.",
        status: response.status,
        errorCode: "invalid_response",
      });
    }
  }

  if (!response.ok) {
    if (isApiErrorBody(parsed)) {
      throw new ApiClientError({
        message: parsed.message,
        status: response.status,
        errorCode: parsed.error_code,
        sourceRef: parsed.source_ref,
      });
    }
    throw new ApiClientError({
      message: `Backend request failed with HTTP ${response.status}.`,
      status: response.status,
      errorCode: "http_error",
    });
  }

  return parsed as T;
}

export const apiClient = {
  getSystemStatus(): Promise<SystemStatusResponse> {
    return requestJson<SystemStatusResponse>("/api/system/status");
  },

  getDashboardSummary(): Promise<DashboardSummaryResponse> {
    return requestJson<DashboardSummaryResponse>("/api/dashboard/summary");
  },

  getPolicies(): Promise<PolicyListResponse> {
    return requestJson<PolicyListResponse>("/api/policies");
  },

  getFixtureClaims(): Promise<FixtureListResponse> {
    return requestJson<FixtureListResponse>("/api/fixtures/claims");
  },

  getRuns(params?: { limit?: number; offset?: number }): Promise<RunListResponse> {
    const search = new URLSearchParams();
    if (params?.limit !== undefined) {
      search.set("limit", String(params.limit));
    }
    if (params?.offset !== undefined) {
      search.set("offset", String(params.offset));
    }
    const qs = search.toString();
    return requestJson<RunListResponse>(`/api/runs${qs ? `?${qs}` : ""}`);
  },

  getRun(runId: string): Promise<ClaimRunRecord> {
    return requestJson<ClaimRunRecord>(`/api/runs/${encodeURIComponent(runId)}`);
  },

  createFixtureRun(
    claimId: string,
    options?: RunExecutionOptions,
  ): Promise<ClaimRunRecord> {
    return requestJson<ClaimRunRecord>(
      `/api/runs/fixture/${encodeURIComponent(claimId)}`,
      {
        method: "POST",
        body: JSON.stringify(options ?? {}),
      },
    );
  },
};
