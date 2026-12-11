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
  SubmitClaimRequest,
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

export function resolveAttachmentUrl(previewUrl: string): string {
  if (/^https?:\/\//i.test(previewUrl)) {
    return previewUrl;
  }
  const normalized = previewUrl.startsWith("/") ? previewUrl : `/${previewUrl}`;
  return `${getApiBaseUrl()}${normalized}`;
}

export function getAttachmentUrl(runId: string, attachmentId: string): string {
  return `${getApiBaseUrl()}/api/runs/${encodeURIComponent(runId)}/attachments/${encodeURIComponent(attachmentId)}`;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly sourceRef: string | null;
  readonly details: Record<string, unknown>;
  readonly isNetworkError: boolean;

  constructor(options: {
    message: string;
    status: number;
    errorCode: string;
    sourceRef?: string | null;
    details?: Record<string, unknown>;
    isNetworkError?: boolean;
  }) {
    super(options.message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.errorCode = options.errorCode;
    this.sourceRef = options.sourceRef ?? null;
    this.details = options.details ?? {};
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

async function parseJsonResponse<T>(response: Response): Promise<T> {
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
        details: parsed.details ?? {},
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

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const isFormDataBody = typeof FormData !== "undefined" && init?.body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body && !isFormDataBody ? { "Content-Type": "application/json" } : {}),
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

  return parseJsonResponse<T>(response);
}

async function requestMultipart<T>(path: string, formData: FormData): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  let response: Response;
  try {
    // Do NOT set Content-Type manually: the browser generates the multipart/form-data boundary.
    response = await fetch(url, {
      method: "POST",
      headers: {
        Accept: "application/json",
      },
      body: formData,
    });
  } catch {
    throw new ApiClientError({
      message: `Unable to reach VeriClaim API at ${getApiBaseUrl()}. Verify that the FastAPI server is running.`,
      status: 0,
      errorCode: "network_unavailable",
      isNetworkError: true,
    });
  }

  return parseJsonResponse<T>(response);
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

  submitClaimRun(input: SubmitClaimRequest): Promise<ClaimRunRecord> {
    const formData = new FormData();
    formData.append("claim", JSON.stringify(input.claim));
    if (input.options) {
      formData.append("options", JSON.stringify(input.options));
    }
    for (const file of input.files) {
      formData.append("files", file, file.name);
    }
    return requestMultipart<ClaimRunRecord>("/api/runs/submit", formData);
  },

  getAttachmentUrl,
  resolveAttachmentUrl,

  async fetchAttachmentBlob(
    previewUrl: string,
  ): Promise<{ blob: Blob; contentType: string }> {
    const url = resolveAttachmentUrl(previewUrl);
    let response: Response;
    try {
      response = await fetch(url, { method: "GET" });
    } catch {
      throw new ApiClientError({
        message: `Unable to load attachment from ${getApiBaseUrl()}. Verify that the FastAPI server is running.`,
        status: 0,
        errorCode: "network_unavailable",
        isNetworkError: true,
      });
    }

    if (!response.ok) {
      await parseJsonResponse<never>(response);
    }

    const contentType = response.headers.get("content-type") ?? "application/octet-stream";
    const blob = await response.blob();
    return { blob, contentType };
  },
};
