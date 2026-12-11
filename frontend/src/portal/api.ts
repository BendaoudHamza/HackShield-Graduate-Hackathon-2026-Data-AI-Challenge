// Calls to the FastAPI backend (step 1: intake + validation).

/** Address of the FastAPI backend. Change it with NEXT_PUBLIC_API_URL. */
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type IncidentType = "collision" | "theft" | "glass" | "mechanical_failure";

/**
 * What step 1 of the backend refuses (intake.py: ClaimIn and Incident). The portal checks them before sending,
 * so a claim the backend would refuse is never sent. Keep them equal to intake.py.
 */
export const LIMITS = { policyId: 64, place: 300, description: 5000, amountEur: 10_000_000 };

/**
 * The choices of 'What kind of event?': the value sent to the backend, the label shown, and the sentence
 * shown when the policy does or does not cover it.
 */
export const EVENT_TYPES: { value: IncidentType; label: string; covered: string; notCovered: string }[] = [
  { value: "collision", label: "Collision", covered: "Collision damage is covered.", notCovered: "Collision damage is not covered by this policy." },
  { value: "theft", label: "Theft", covered: "Theft is covered.", notCovered: "Theft is not covered by this policy." },
  { value: "glass", label: "Glass", covered: "Glass damage is covered.", notCovered: "Glass damage is not covered by this policy." },
  { value: "mechanical_failure", label: "Breakdown", covered: "Breakdown is covered.", notCovered: "A breakdown without a collision is not covered by this policy." },
];

export interface PolicyCheck {
  found: boolean;
  policy_id: string;
  active_on_incident_date: boolean | null;
  type_covered: boolean | null;
  coverage: string[];
  deductible_eur: number | null;
  effective_from: string | null;
  effective_to: string | null;
}

export interface FileCheck {
  detected_type: "photo" | "svg" | "pdf" | "text" | "audio" | "unsupported";
  content_type: string | null;
  quality: "ok" | "low";
  note: string;
  doc_kind: "estimate" | "invoice" | "constat" | "other" | null;
  amount_eur: number | null;
  document_date: string | null;
}

export interface ClaimOut {
  claim_id: string;
  status: "received" | "human_review";
  error_state: string | null;
  validation_errors: { field: string; message: string }[];
  missing_documents: string[];
  attachments: { path: string; detected_type: string; quality: string; note: string | null }[];
  created_at: string;
}

/**
 * Read the JSON answer of the backend. If the backend answered with an error, throw it with the backend's
 * message.
 */
async function asJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Server error (${response.status})`);
  }
  return (await response.json()) as T;
}

/**
 * Ask the backend if the policy exists, is active on the accident date and covers this kind of event (GET
 * /policies/{id}).
 */
export async function checkPolicy(policyId: string, date: string, type: IncidentType): Promise<PolicyCheck> {
  const params = new URLSearchParams();
  if (date) params.set("incident_date", date);
  params.set("incident_type", type);
  return asJson(await fetch(`${API_URL}/policies/${encodeURIComponent(policyId)}?${params}`));
}

/** Send one file to the backend to be checked right away (POST /files/check). Nothing is saved. */
export async function checkFile(file: File): Promise<FileCheck> {
  const body = new FormData();
  body.append("file", file, file.name);
  return asJson(await fetch(`${API_URL}/files/check`, { method: "POST", body }));
}

/** Send the whole claim with its files (POST /claims). The backend runs step 1 and stores it in Postgres. */
export async function sendClaim(body: FormData): Promise<ClaimOut> {
  return asJson(await fetch(`${API_URL}/claims`, { method: "POST", body }));
}

/**
 * Show a date the way people read it: '2026-11-17' -> '17 Nov 2026' (read as a local date, so it never moves
 * by a day).
 */
export function formatDay(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
