export type Claim = {
  claim_id: string;
  policy_id: string;
  incident: { date: string; type: string; description: string };
  estimated_amount_eur: number;
};

type Evidence = { evidence_id: string; source_ref: string; claim: string };

export type Decision = {
  claim_id: string;
  decision: "COVERED" | "NOT_COVERED" | "HUMAN_REVIEW";
  route: "automatic" | "human_review" | "fraud_review";
  eligible_amount_eur: number | null;
  fraud_risk_score: number | null;
  issues: { code: string; description: string }[];
  fraud_signals: { code: string; description: string; evidence_ids: string[] }[];
  matched_clauses: { clause_id: string; evidence_id: string }[];
  explanation: string;
  citations: string[];
  generated_explanation?: { text: string; evidence_ids: string[] };
  evidence_store: { evidences: Evidence[] };
};

const prefix = "/api/v1";

async function request(path: string, init?: RequestInit) {
  const response = await fetch(prefix + path, init);
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : "The service could not process this request. Try again.");
  }
  return response;
}

export async function getSamples(): Promise<Claim[]> {
  return (await request("/samples")).json();
}

export async function getSampleEstimate(kind: "standard" | "windshield") {
  const response = await request(`/samples/estimates/${kind}`);
  return new File([await response.blob()], kind === "standard" ? "repair-estimate.txt" : "windshield-estimate.txt", { type: "text/plain" });
}

export async function analyzeClaim(claim: Claim, estimate: File | null): Promise<Decision> {
  const body = new FormData();
  body.append("claim", JSON.stringify(claim));
  if (estimate) body.append("files", estimate);
  return (await request("/claims/analyze", { method: "POST", body })).json();
}
