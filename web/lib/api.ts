// Contract with the FastAPI server. Adjust these names if the agreed contract differs.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const CLAIMS_PATH = "/claims";

// Claim IDs from the kit's synthetic data. Replace with a list from the API once one exists.
export const CLAIM_IDS = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004", "CLM-DEMO-001"] as const;

export type StageStatus = "ok" | "degraded" | "failed" | "skipped";

export type StageResult = {
  stage: string;
  status: StageStatus;
  error_state: string | null;
  message: string;
  attachment_id: string | null;
  duration_ms: number;
  retries: number;
};

export type Decision = {
  claim_id: string;
  decision: "covered" | "not_covered" | "undetermined";
  route: "automatic" | "human_review" | "fraud_review";
  fraud_score: number;
  fraud_risk: "low" | "medium" | "high" | "unknown";
  fraud_signals: string[];
  eligible_amount_eur: number | null;
  citations: string[];
  confidence: number;
  needs_human_review: boolean;
  explanation: string;
  explanation_fr: string | null;
  error_states: string[];
  status_messages: string[];
};

export type EvidenceItem = {
  evidence_id: string;
  source_type: string;
  source_ref: string;
  claim: string;
  confidence: number;
  method: string;
  produced_by: string;
};

export type SubmitResponse = {
  claim_id: string;
  status: string;
  message: string;
  decision: Decision;
  stages: StageResult[];
  evidence: EvidenceItem[];
  consistency: { status: string; issues: string[] };
  fraud: { score: number; risk_level: string; signals: string[]; assessable: boolean };
  validation: { valid: boolean; errors: string[]; checks: Record<string, number> };
  total_ms: number;
};

export type SubmitInput = {
  claimId: string;
  claimForm: File;
  images: File[];
  documents: File[];
};

export async function submitClaim(input: SubmitInput): Promise<SubmitResponse> {
  const body = new FormData();
  body.append("claim_id", input.claimId);
  body.append("claim_form", input.claimForm);
  for (const file of input.images) body.append("images", file);
  for (const file of input.documents) body.append("documents", file);

  const res = await fetch(`${API_URL}${CLAIMS_PATH}`, { method: "POST", body });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`Server returned ${res.status}${text ? `: ${text}` : ""}`);
  }
  return (await res.json()) as SubmitResponse;
}
