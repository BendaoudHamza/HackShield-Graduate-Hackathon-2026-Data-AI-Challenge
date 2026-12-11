// Calls to the admin API (/admin, see backend/src/vericlaim/admin_api.py) and to the existing claim routes.

import { API_URL } from "@/portal/api";

import { sessionEnded } from "./role";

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
  waiting_for: Reviewer | null; // who has to act next; null when nobody has to
  review: Review | null; // the last review of this decision
}

/** The two roles that act on a decision: the fraud analyst first on a suspicion, then the claims handler. */
export type Reviewer = "claims_handler" | "fraud_analyst";
export type ReviewAction = "confirm" | "override" | "clear_suspicion" | "confirm_suspicion";

/** What a person did with a decision (the reviews table). */
export interface Review {
  review_id: number;
  decision_id: number;
  role: Reviewer;
  reviewer: string;
  action: ReviewAction;
  decision: "covered" | "not_covered" | null;
  eligible_amount_eur: number | null;
  reason: string;
  reviewed_at: string;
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
  attention: Flag[];
  assigned: Assignee | null;
  tags: Tag[];
  alerts: Alert[];
  created_at: string;
}

/** A tag of the claims list (worklist.py), with the rule that set it. */
export interface Tag {
  key: "new" | "large_loss" | "total_loss" | "other_driver" | "missing_docs";
  label: string;
  why: string;
}
/** A task that waits on a claim, with how long ("Waiting for the claims handler — 3 days"). */
export interface Alert {
  kind: "decision" | "document" | "photo";
  text: string;
  days: number;
}
/** Who has a claim. */
export interface Assignee {
  username: string;
  name: string;
  role: "claims_handler" | "fraud_analyst" | string;
}
/** An email sent (or queued) to the customer. */
export interface Message {
  to_address: string;
  subject: string;
  body: string;
  sent: boolean;
  created_at: string;
}

/** Something a person should look at in a claim (backend triage.py): a problem, or a point to check. */
export interface Flag {
  code: string;
  message: string;
  level: "problem" | "check";
}

export interface AdminFile {
  path: string;
  stored: boolean;
  slot: string | null; // the portal slot it was sent in (whole_car, repair_estimate...)
  group: "photo" | "document" | "voice" | "other"; // where the claim page shows it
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
  attention: Flag[];
  contact_email: string | null;
  contact_phone: string | null;
  assigned: Assignee | null;
  tags: Tag[];
  alerts: Alert[];
  vehicle_model: string | null; // read from a document, not from the policy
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

/** What the arbiter decided for a claim (GET /admin/claims/{id}/decision). */
export interface DecisionRecord {
  claim_id: string;
  decision: "covered" | "not_covered" | "undetermined" | string;
  route: "automatic" | "human_review" | "fraud_review" | string;
  fraud_score: number;
  fraud_risk: string;
  fraud_signals: string[];
  eligible_amount_eur: number | null;
  citations: string[];
  confidence: number;
  needs_human_review: boolean;
  explanation: string;
  error_state: string | null;
  review_threshold: number;
  rule: number;
  contract_version: number | null;
}

export interface DecisionOut {
  decision_id: number;
  record: DecisionRecord;
  decided_at: string;
  times_decided: number;
  waiting_for: Reviewer | null;
  reviews: Review[]; // oldest first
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

/** Send a request with the session cookie, and read the JSON answer; an error answer throws the API's message. */
async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { ...init, credentials: "include" });
  if (response.status === 401) sessionEnded();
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
/** The latest decision, or null when the claim was not decided yet (the API answers 404). */
export async function getDecision(id: string): Promise<DecisionOut | null> {
  try {
    return await call<DecisionOut>(`/admin/claims/${encodeURIComponent(id)}/decision`);
  } catch (e) {
    if (e instanceof Error && e.message === "no decision yet") return null;
    throw e;
  }
}
export const getDocuments = (id: string) => call<DocumentRead[]>(`/claims/${encodeURIComponent(id)}/documents`);
export type RerunAgent = "image" | "document" | "audio" | "side";
export const rerunAgent = (id: string, agent: RerunAgent) =>
  call<{ status: string }>(`/admin/claims/${encodeURIComponent(id)}/rerun?agent=${agent}`, post());
/** One line of a claim's history: a review with its reason, a file the customer sent later, a download. */
export interface HistoryEvent {
  kind: string;
  actor: string;
  role: string | null;
  detail: Record<string, unknown>;
  at: string;
}
export interface ReviewIn {
  decision_id: number; // the decision read: a claim decided again since is refused
  action: ReviewAction;
  decision?: "covered" | "not_covered";
  eligible_amount_eur?: number;
  reason: string;
}
/** Where the claim is on the customer's timeline, and whether a person can still move it. */
export interface CustomerStage {
  stage: "received" | "reviewing" | "expert" | "decided";
  by_person: boolean;
  expert: string | null;
  can_change: boolean;
}
export type SetStage = "reviewing" | "expert";
export const getStage = (id: string) => call<CustomerStage>(`/admin/claims/${encodeURIComponent(id)}/stage`);
/** Move the claim on the customer's timeline (claims handler or admin). */
export const setStage = (id: string, body: { stage: SetStage; expert: string | null }) =>
  call<CustomerStage>(`/admin/claims/${encodeURIComponent(id)}/stage`, post(body));
export const listStaff = () => call<Assignee[]>("/admin/staff");
/** Give the claim to someone (null: nobody). A handler or analyst takes it or lets go; the admin assigns anyone. */
export const assignClaim = (id: string, username: string | null) =>
  call<Assignee | null>(`/admin/claims/${encodeURIComponent(id)}/assign`, post({ username }));
export const getMessages = (id: string) => call<Message[]>(`/admin/claims/${encodeURIComponent(id)}/messages`);
export const getHistory = (id: string) => call<HistoryEvent[]>(`/admin/claims/${encodeURIComponent(id)}/history`);
/**
 * Act on the latest decision, with a reason: the claims handler confirms or overrides it, the fraud analyst clears
 * or confirms a suspicion. The role and the name come from the session.
 */
export const reviewDecision = (id: string, review: ReviewIn) =>
  call<Review>(`/admin/claims/${encodeURIComponent(id)}/reviews`, post(review));
/** A letter to the customer: a draft a claims handler reads and signs, or the letter as it was sent. */
export interface Letter {
  letter_id: number;
  decision_id: number;
  review_id: number | null;
  outcome: "covered" | "not_covered";
  amount_eur: number | null;
  locale: string;
  subject: string;
  body: string;
  citations: string[];
  contract_version: number | null;
  status: "draft" | "signed";
  signed_by: string | null; // null on a signed letter: sent by the system (an automatic acceptance)
  signed_at: string | null;
  to_address: string | null; // null: the customer gave no email address
  email_sent: boolean | null; // false: in the outbox (no mail server set up)
  current: boolean; // it tells the claim's latest outcome
  created_at: string;
}
/** The claim's letters, newest first. A settled claim without one gets its draft (nothing is sent by reading). */
export const getLetters = (id: string) => call<Letter[]>(`/admin/claims/${encodeURIComponent(id)}/letters`);
/** Sign a draft (claims handler): it is sent to the customer and shown on 'Track my claim'. */
export const signLetter = (id: string, letterId: number) =>
  call<Letter>(`/admin/claims/${encodeURIComponent(id)}/letters/${letterId}/sign`, post());
export const listPolicies = () => call<Policy[]>("/admin/policies");
export const addPolicy = (policy: NewPolicy) => call<Policy>("/admin/policies", post(policy));
export const listContracts = () => call<ContractVersion[]>("/admin/contracts");
export const getContract = (version: number) => call<Clause[]>(`/admin/contracts/${version}`);
export const getOperations = () => call<Operations>("/admin/operations");
export interface Deletion {
  claim_id: string;
  actor: string;
  role: string | null;
  reason: string;
  detail: Record<string, unknown>;
  at: string;
}
/** Delete a claim for good (Admin): the reference typed again, and a reason. */
export const deleteClaim = (id: string, body: { confirm: string; reason: string }) =>
  call<Deletion>(`/admin/claims/${encodeURIComponent(id)}/delete`, post(body));
/** The record of deleted claims, newest first (Admin). */
export const getDeletions = () => call<Deletion[]>("/admin/deletions");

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
