// Calls to the FastAPI backend (step 1: intake + validation).

/** Address of the FastAPI backend. Change it with NEXT_PUBLIC_API_URL. */
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type IncidentType = "collision" | "theft" | "glass" | "mechanical_failure";

/** The kinds of event the claim form offers, in the order shown. Their labels are in i18n.tsx. */
export const EVENT_ORDER: IncidentType[] = ["collision", "theft", "glass", "mechanical_failure"];

/** The guarantee each kind of event needs (same as the backend's COVERAGE_FOR_TYPE). A breakdown has none. */
export const COVERAGE_FOR_TYPE: Record<IncidentType, string | null> = {
  collision: "collision_damage", theft: "theft", glass: "glass", mechanical_failure: null,
};

/**
 * What step 1 of the backend refuses (intake.py: ClaimIn and Incident). The portal checks them before sending,
 * so a claim the backend would refuse is never sent. Keep them equal to intake.py.
 */
export const LIMITS = { policyId: 64, place: 300, description: 5000, amountEur: 10_000_000 };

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
  amount_eur: number | null; // the total read, in `currency`
  currency?: string | null;
  document_date: string | null;
  issuer?: string | null;
  /** Key fields of an estimate or invoice the check could not find: "total", "date", "issuer". */
  missing_fields?: string[];
  /** What the check found, stable: no_car, no_plate, doc_no_total... (the portal's sentences are keyed on it). */
  code?: string | null;
}

export interface ClaimOut {
  claim_id: string;
  status: "received" | "human_review";
  error_state: string | null;
  validation_errors: { field: string; message: string }[];
  missing_documents: string[];
  attachments: { path: string; detected_type: string; quality: string; note: string | null }[];
  contact_email?: string | null;
  created_at: string;
}

/** What the customer sees of a claim on the "Track my claim" page. Never a fraud score. */
export interface TrackOut {
  claim_id: string;
  created_at: string;
  stage: "received" | "reviewing" | "expert" | "decided"; // the timeline: Received -> Being reviewed -> Expert -> Decision
  by_person: boolean; // an advisor is looking at it, not only the system
  expert: string | null; // the expert's name, when one was assigned and named
  expert_assigned: boolean;
  outcome: "covered" | "not_covered" | null;
  amount_eur: number | null;
  files: { slot: string | null; name: string; readable: boolean; note: string | null }[];
  missing_documents: string[];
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
 * Ask the backend if the policy exists, is active on the incident date, and what it covers (GET /policies/{id}).
 * Which kind of event is covered is worked out here from `coverage`, so changing the kind needs no new call.
 */
export async function checkPolicy(policyId: string, date: string): Promise<PolicyCheck> {
  const params = new URLSearchParams();
  if (date) params.set("incident_date", date);
  return asJson(await fetch(`${API_URL}/policies/${encodeURIComponent(policyId)}?${params}`));
}

/** Send one file to the backend to be checked right away (POST /files/check). Nothing is saved. */
export async function checkFile(file: File, slot?: string): Promise<FileCheck> {
  const body = new FormData();
  body.append("file", file, file.name);
  if (slot) body.append("slot", slot);
  return asJson(await fetch(`${API_URL}/files/check`, { method: "POST", body }));
}

/** Send the whole claim with its files (POST /claims). The backend runs step 1 and stores it in Postgres. */
export async function sendClaim(body: FormData): Promise<ClaimOut> {
  return asJson(await fetch(`${API_URL}/claims`, { method: "POST", body }));
}

/** The claim for this reference and email (POST /claims/track). The same error for a wrong reference or email. */
export async function trackClaim(reference: string, email: string): Promise<TrackOut> {
  return asJson(await fetch(`${API_URL}/claims/track`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reference: reference.trim(), email: email.trim() }),
  }));
}

/** Send a new file for a claim already sent: a better photo, or a missing document (POST /claims/track/files). */
export async function sendLaterFile(reference: string, email: string, slot: string, file: File): Promise<TrackOut> {
  const body = new FormData();
  body.append("reference", reference.trim());
  body.append("email", email.trim());
  body.append("slot", slot);
  body.append("file", file, file.name);
  return asJson(await fetch(`${API_URL}/claims/track/files`, { method: "POST", body }));
}

/** The same rules as the backend (api.py EMAIL and PHONE), so the portal and the server agree. */
export const EMAIL_RE = /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/;
export function validPhone(value: string): boolean {
  return /^\+?[0-9 ().-]{6,20}$/.test(value.trim());
}
