import type {
  EvalReport,
  FixtureAttachment,
  FreellmapiStatus,
  HealthReady,
  HumanReviewRecord,
  PipelineResult,
  VehideEvalReport,
} from "./types";

export function getApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) {
    return process.env.NEXT_PUBLIC_API_URL.replace(/\/$/, "");
  }
  if (typeof window !== "undefined" && window.location.port !== "3000") {
    return "";
  }
  return "http://127.0.0.1:8000";
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const res = await fetch(url, init);
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body || res.statusText}`);
  }
  return (await res.json()) as T;
}

export async function getHealthReady(): Promise<HealthReady> {
  return fetchJson<HealthReady>("/health/ready");
}

export async function probeFreellmapi(): Promise<FreellmapiStatus> {
  return fetchJson<FreellmapiStatus>("/llm/probe");
}

export async function fetchFixtureAttachments(
  claimId: string,
): Promise<FixtureAttachment[]> {
  return fetchJson<FixtureAttachment[]>(
    `/fixtures/${encodeURIComponent(claimId)}/attachments`,
  );
}

export async function runFixtureClaim(
  claimId: string,
  perturbation = "none",
): Promise<PipelineResult> {
  const qs = new URLSearchParams({ perturbation });
  return fetchJson<PipelineResult>(
    `/claims/run-fixture/${encodeURIComponent(claimId)}?${qs.toString()}`,
    { method: "POST" },
  );
}

export async function uploadClaimBundle(
  claimPayload: Record<string, unknown>,
  files: File[],
): Promise<PipelineResult> {
  const formData = new FormData();
  formData.append("claim_json", JSON.stringify(claimPayload));
  for (const file of files) {
    formData.append("files", file);
  }
  return fetchJson<PipelineResult>("/claims/upload", {
    method: "POST",
    body: formData,
  });
}

export async function fetchReviewQueue(
  onlyPending = true,
): Promise<HumanReviewRecord[]> {
  return fetchJson<HumanReviewRecord[]>(
    `/review/queue?only_pending=${onlyPending ? "true" : "false"}`,
  );
}

export async function submitHumanReview(
  claimId: string,
  reviewerDecision: string,
  reviewerNotes: string,
): Promise<{ status: string; claim_id: string }> {
  return fetchJson<{ status: string; claim_id: string }>(
    `/review/${encodeURIComponent(claimId)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        reviewer_decision: reviewerDecision,
        reviewer_notes: reviewerNotes,
      }),
    },
  );
}

export async function fetchLatestEvalReport(): Promise<EvalReport | null> {
  return fetchJson<EvalReport | null>("/eval/latest");
}

export async function runEvaluationSuite(
  exportArtifacts = true,
): Promise<EvalReport> {
  return fetchJson<EvalReport>(
    `/eval/run?export_artifacts=${exportArtifacts ? "true" : "false"}`,
    { method: "POST" },
  );
}

export async function runVehideEvaluation(
  limit = 30,
): Promise<VehideEvalReport> {
  return fetchJson<VehideEvalReport>(`/eval/vehide?limit=${limit}`, {
    method: "POST",
  });
}

export function getEvalPdfUrl(): string {
  return `${getApiBaseUrl()}/eval/report/pdf`;
}
